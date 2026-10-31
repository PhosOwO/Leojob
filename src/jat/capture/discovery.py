from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any
from urllib.parse import urlparse
from jat.core.response import classify_response


TITLE_WORDS = [
    "工程师",
    "开发",
    "算法",
    "实习生",
    "产品",
    "运营",
    "测试",
    "研发",
    "engineer",
    "developer",
    "intern",
    "scientist",
    "designer",
    "product manager",
]
STATUS_WORDS = [
    "面试",
    "笔试",
    "测评",
    "筛选",
    "终止",
    "offer",
    "录用",
    "投递",
    "流程",
    "applied",
    "submitted",
    "review",
    "interview",
    "rejected",
    "withdrawn",
    "offer",
    "assessment",
]
URL_POSITIVE_WORDS = ["apply", "application", "deliver", "resume", "position", "interview", "process", "recruit"]
URL_NEGATIVE_WORDS = ["apm", "log", "track", "analytics", "pmm", "beacon", "captcha"]
URL_NON_PERSONAL_WORDS = ["recommend", "recommendation", "position/list", "job/list", "search", "hotjob"]
KEY_TITLE_WORDS = ["job", "position", "title", "岗位", "职位"]
KEY_STATUS_WORDS = ["status", "stage", "process", "interview", "状态", "进度", "流程"]
KEY_ID_WORDS = ["id", "code", "apply"]
KEY_TIME_WORDS = ["time", "date", "at"]
LIST_HINT_WORDS = ["application", "apply", "delivery", "deliver", "record"]


@dataclass(frozen=True)
class CandidateEvidence:
    request_index: int
    method: str
    url: str
    url_path: str
    score: int
    array_path: str
    evidence: list[str] = field(default_factory=list)
    job_title_path: str = ""
    status_path: str = ""
    id_path: str = ""
    applied_at_path: str = ""
    job_title_paths: tuple[str, ...] = ()
    status_paths: tuple[str, ...] = ()
    id_paths: tuple[str, ...] = ()
    applied_at_paths: tuple[str, ...] = ()
    pagination_fields: list[str] = field(default_factory=list)
    field_types: dict[str, list[str]] = field(default_factory=dict)
    record_count: int = 0


def discover_candidates(capture: dict[str, object], *, limit: int = 5) -> list[CandidateEvidence]:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return []

    candidates: list[CandidateEvidence] = []
    for index, request in enumerate(requests):
        if not isinstance(request, dict):
            continue
        if classify_response(request).get("kind") != "valid":
            continue
        response_json = request.get("responseJson")
        url = str(request.get("url") or "")
        method = str(request.get("method") or "GET").upper()
        lower_url = url.lower()
        # Generic rule discovery is a fallback for personal application endpoints,
        # not a classifier for arbitrary job/recommendation lists.
        lower_path = urlparse(url).path.lower()
        if any(word in lower_path for word in ("recommend", "hotjob", "position/list", "job/list")) or re.search(
            r"(?:^|/)positions/(?:simple|list|search)(?:/|$)", lower_path
        ):
            continue
        if "search" in lower_path and not any(word in lower_path for word in ("application", "apply", "deliver", "record")):
            continue
        for array_path, items in _iter_arrays(response_json):
            samples = [item for item in items[:5] if isinstance(item, dict)]
            if not samples:
                continue
            title_path, status_path, id_path, applied_at_path = _field_paths(samples)
            if not title_path:
                continue
            page_url = str(capture.get("pageUrl") or "").lower()
            if not _personal_record_evidence(lower_url, page_url, array_path, samples, title_path, status_path, id_path):
                continue
            score, evidence = _score_request_array(url=url, array_path=array_path, samples=samples)
            # Prefer the record array itself over a parent wrapper whose fields
            # can only be reached through a nested array's first element.
            nested_array_fields = sum(
                1 for field_path in (title_path, status_path, id_path)
                if re.search(r"\.\d+(?:\.|$)", field_path)
            )
            score -= nested_array_fields * 25
            if score <= 0:
                continue
            candidates.append(
                CandidateEvidence(
                    request_index=index,
                    method=method,
                    url=url,
                    url_path=_url_path(url),
                    score=score,
                    array_path=array_path,
                    evidence=evidence,
                    job_title_path=title_path,
                    status_path=status_path,
                    id_path=id_path,
                    applied_at_path=applied_at_path or "",
                    job_title_paths=tuple(_matching_field_paths(samples, "title", title_path)),
                    status_paths=tuple(_matching_field_paths(samples, "status", status_path)),
                    id_paths=tuple(_matching_field_paths(samples, "identity", id_path)),
                    applied_at_paths=tuple(_matching_field_paths(samples, "time", applied_at_path or "")),
                    field_types={
                        role: {path: _path_types(samples, path) for path in paths}
                        for role, paths in {
                            "job_title": _matching_field_paths(samples, "title", title_path),
                            "status": _matching_field_paths(samples, "status", status_path),
                            "application_id": _matching_field_paths(samples, "identity", id_path),
                            "applied_at": _matching_field_paths(samples, "time", applied_at_path or ""),
                        }.items()
                    },
                    record_count=len(items),
                    pagination_fields=_pagination_fields(request, response_json, array_path),
                )
            )

    candidates.sort(key=lambda item: item.score, reverse=True)
    if len(candidates) > 1 and candidates[0].score == candidates[1].score:
        # Preserve the tie for the caller to inspect; equal evidence must not silently
        # promote one endpoint into a permanent rule.
        return candidates[:limit]
    return candidates[:limit]


def candidates_for_llm(candidates: list[CandidateEvidence]) -> list[dict[str, object]]:
    """Return structural evidence only; never expose previews or captured values."""
    return [
        {
            "request_index": item.request_index,
            "method": item.method,
            "url_path": item.url_path,
            "score": item.score,
            "confidence": "high" if item.score >= 90 else "medium" if item.score >= 60 else "low",
            "array_path": item.array_path,
            "record_count": item.record_count,
            "field_paths": {
                "job_title": list(item.job_title_paths or ((item.job_title_path,) if item.job_title_path else ())),
                "status": list(item.status_paths or ((item.status_path,) if item.status_path else ())),
                "application_id": list(item.id_paths or ((item.id_path,) if item.id_path else ())),
                "applied_at": list(item.applied_at_paths or ((item.applied_at_path,) if item.applied_at_path else ())),
            },
            "field_types": item.field_types,
            "pagination_fields": list(item.pagination_fields),
        }
        for item in candidates
    ]


def _path_types(samples: list[dict[str, object]], path: str) -> list[str]:
    if not path:
        return []
    types = {_value_type(_get_relative_path(sample, path)) for sample in samples}
    return sorted(value for value in types if value != "missing")


def _get_relative_path(value: object, path: str) -> object:
    current = value
    for part in re.findall(r"[^.\[\]]+", path):
        if isinstance(current, dict):
            if part not in current:
                return _MISSING
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return _MISSING
    return current


class _Missing:
    pass


_MISSING = _Missing()


def _value_type(value: object) -> str:
    if value is _MISSING:
        return "missing"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, str):
        return "string"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unknown"


def _pagination_fields(request: dict[str, object], response: object, items_path: str) -> list[str]:
    hints = {"page", "pageno", "pagenum", "pagesize", "size", "offset", "limit", "cursor", "nextcursor", "hasmore", "totalpages"}
    found: list[str] = []

    def visit(value: object, path: str = "") -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                key_text = str(key).lower().replace("_", "")
                child_path = f"{path}.{key}" if path else str(key)
                if child_path == items_path:
                    continue
                if key_text in hints:
                    found.append(child_path)
                if child is not None and isinstance(child, (dict, list)):
                    visit(child, child_path)
        elif isinstance(value, list):
            for index, child in enumerate(value[:2]):
                visit(child, f"{path}.{index}" if path else str(index))

    visit(request.get("requestBody"))
    # Inspect response metadata, but avoid treating fields inside records as pagination.
    visit(response)
    return list(dict.fromkeys(found))


def _iter_arrays(value: object, path: str = "") -> list[tuple[str, list[object]]]:
    found: list[tuple[str, list[object]]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            if isinstance(child, list):
                found.append((child_path, child))
            found.extend(_iter_arrays(child, child_path))
    elif isinstance(value, list):
        # Some APIs return the personal application rows as the JSON root value.
        # Nested lists are already registered by their parent dictionary/list.
        if not path:
            found.append(("", value))
        for index, child in enumerate(value[:10]):
            child_path = f"{path}.{index}" if path else str(index)
            found.extend(_iter_arrays(child, child_path))
    return found


def _score_request_array(*, url: str, array_path: str, samples: list[dict[str, object]]) -> tuple[int, list[str]]:
    score = 0
    evidence: list[tuple[int, str]] = [(1000, f"array path: {array_path}")]
    lower_url = url.lower()
    lower_array_path = array_path.lower()
    if any(word in lower_url for word in URL_NEGATIVE_WORDS):
        score -= 50
    if any(word in lower_url for word in URL_POSITIVE_WORDS):
        score += 15
        evidence.append((900, f"url looks relevant: {_url_path(url)}"))
    if any(word in lower_array_path for word in LIST_HINT_WORDS):
        score += 12
        evidence.append((850, f"array path looks relevant: {array_path}"))

    for sample in samples:
        for path, value in _iter_leaf_values(sample):
            path_lower = path.lower()
            text = str(value).strip()
            if not text:
                continue
            if any(word in path_lower for word in KEY_TITLE_WORDS) and _looks_like_title_value(text, path):
                score += 30
                evidence.append((800, f"title-like path: {array_path}[].{path} = {_preview(text)}"))
            elif _looks_like_title(text):
                score += 12
                evidence.append((700, f"title-like value: {array_path}[].{path} = {_preview(text)}"))

            if any(word in path_lower for word in KEY_STATUS_WORDS) and (text.strip() or _looks_like_status(text)):
                score += 30
                evidence.append((790, f"status-like path: {array_path}[].{path} = {_preview(text)}"))
            elif any(word in path_lower for word in KEY_STATUS_WORDS) and _looks_like_status_code(text):
                score += 18
                evidence.append((780, f"status-code path: {array_path}[].{path} = {_preview(text)}"))
            elif _looks_like_status(text):
                score += 10
                evidence.append((690, f"status-like value: {array_path}[].{path} = {_preview(text)}"))

            if any(word in path_lower for word in KEY_TIME_WORDS) and _looks_like_time(text):
                score += 10
                evidence.append((600, f"time-like path: {array_path}[].{path} = {_preview(text)}"))
            if any(word in path_lower for word in KEY_ID_WORDS) and len(text) >= 6:
                score += 8
                evidence.append((500, f"id-like path: {array_path}[].{path}"))

    return score, _dedupe_ranked(evidence)


def _has_identity_and_fields(samples: list[dict[str, object]]) -> bool:
    has_title = has_status = has_id = False
    for sample in samples:
        for path, value in _iter_leaf_values(sample):
            key = path.rsplit(".", 1)[-1].lower()
            text = str(value).strip()
            if not text:
                continue
            has_title |= any(word in key for word in KEY_TITLE_WORDS) and _looks_like_title(text)
            has_status |= any(word in key for word in KEY_STATUS_WORDS) and (_looks_like_status(text) or _looks_like_status_code(text))
            has_id |= key in {"id", "application_id", "applicationid", "applyid", "applycode", "recordid", "deliverrecordid"} and len(text) >= 3
    return has_title and has_status and has_id


def _field_paths(samples: list[dict[str, object]]) -> tuple[str, str, str, str | None]:
    """Find concrete field paths from response values, without assuming an API schema."""
    rows = [_iter_leaf_values(sample) for sample in samples]
    all_paths = list(dict.fromkeys(path for row in rows for path, _ in row))
    title_values = lambda p: any(isinstance(v, str) and _looks_like_title_value(v, p) for row in rows for q, v in row if q == p)
    status_values = lambda p: any(
        (_is_status_field(p) and isinstance(v, str) and bool(v.strip()))
        or _looks_like_status(str(v))
        or (_is_status_field(p) and _looks_like_status_code(str(v)))
        for row in rows for q, v in row if q == p
    )
    title = next((p for p in all_paths if _is_title_field(p) and title_values(p)), None)
    if title is None:
        title = next((p for p in all_paths if title_values(p)), None)
    status_priority = (
        "applicationstatus", "applicationstate", "applystatus", "processstatus", "flowstatus", "flowtext",
        "stagename", "statusname", "interviewstatus", "progressstage", "status", "stageid", "stage",
    )
    status = next((
        path for name in status_priority
        if (path := next((candidate for candidate in all_paths
                          if candidate.rsplit(".", 1)[-1].lower() == name
                          and _has_scalar_path_value(rows, candidate)), None)) is not None
    ), None)
    if status is None:
        status = next((p for p in all_paths if _is_status_field(p) and status_values(p)), None)
    if status is None:
        status = next((p for p in all_paths if status_values(p)), None)
    identity = next((p for p in all_paths if _is_identity_field(p) and any(_looks_like_identity(v) for row in rows for q, v in row if q == p)), None)
    applied_at = next((p for p in all_paths if _is_time_field(p) and any(_looks_like_time(str(v)) for row in rows for q, v in row if q == p)), None)
    return title or "", status or "", identity or "", applied_at


def _is_title_field(path: str) -> bool:
    key = path.rsplit(".", 1)[-1].lower()
    parent = path.rsplit(".", 1)[0].lower() if "." in path else ""
    if any(word in path.lower() for word in (
        "city", "address", "location", "region", "province", "country", "description",
        "responsibility", "requirement", "job_function", "recruitment_type", "recruit_type", "category",
    )):
        return False
    if any(word in parent for word in ("process", "step", "interview", "stage")) and not any(
        word in parent for word in ("job", "position", "岗位", "职位")
    ):
        return False
    # Identifiers often contain "job" (JobAdID, job_id); they are never titles.
    if (_is_identity_field(path) or key.endswith(("id", "uuid", "guid", "code"))
            or key in {"jobid", "jobadid", "positionid", "jobcode", "positioncode"}):
        return False
    return any(word in key or word in path.lower() for word in ("title", "position", "job", "role", "post", "岗位", "职位"))


def _is_status_field(path: str) -> bool:
    key = path.rsplit(".", 1)[-1].lower()
    if _is_identity_field(path) or _is_time_field(path) or key.endswith(("type", "flag")):
        return False
    return any(word in key for word in ("status", "stage", "progress", "process", "flow", "流程", "状态", "进度")) or (
        key.endswith("state") and any(word in key for word in ("application", "apply", "delivery", "recruit", "workflow", "interview"))
    )


def _has_scalar_path_value(rows: list[list[tuple[str, object]]], path: str) -> bool:
    return any(
        candidate == path and value is not _MISSING and not isinstance(value, (dict, list, bool))
        for row in rows for candidate, value in row
    )


def _is_identity_field(path: str) -> bool:
    key = path.rsplit(".", 1)[-1].lower()
    if any(word in path.lower() for word in ("job", "position", "posting", "jobad")):
        return False
    if "record" in path.lower() and key in {"id", "uuid", "guid", "volunteerid"}:
        return True
    return (
        key in {"id", "uuid", "guid"}
        or (any(word in key for word in ("application", "apply", "delivery", "record", "投递", "申请"))
            and any(word in key for word in ("id", "no", "code", "key", "number", "ref", "reference")))
        or ("submission" in key and any(word in key for word in ("id", "no", "number", "ref", "key")))
    )


def _is_time_field(path: str) -> bool:
    key = path.rsplit(".", 1)[-1].lower()
    if _is_identity_field(path):
        return False
    return (key in {"ctime", "mtime", "timestamp", "created", "updated", "submitted", "delivered",
                    "appliedat", "submittedat", "createdat", "deliveredat", "appliedon", "submittedon",
                    "createdon", "submissiondate", "applicationdate", "applydate", "submitdate", "deliverdate"}
            or any(key.endswith(suffix) for suffix in ("time", "date", "datetime", "timestamp", "时间")))


def _matching_field_paths(samples: list[dict[str, object]], kind: str, fallback: str) -> list[str]:
    paths = list(dict.fromkeys(path for sample in samples for path, _ in _iter_leaf_values(sample)))
    def matches(path: str, value: object) -> bool:
        text = str(value).strip()
        if kind == "title":
            return isinstance(value, str) and _looks_like_title_value(value, path)
        if kind == "status":
            return path == fallback or _is_status_field(path) and _has_scalar_path_value(
                [_iter_leaf_values(sample) for sample in samples], path
            )
        if kind == "identity":
            return _is_identity_field(path) and _looks_like_identity(value)
        if kind == "time":
            return _is_time_field(path) and _looks_like_time(text)
        return False
    selected = [path for path in paths if any(path == leaf and matches(path, value)
                                               for sample in samples for leaf, value in _iter_leaf_values(sample))]
    if fallback in selected:
        selected.remove(fallback)
        selected.insert(0, fallback)
    return selected


def _looks_like_identity(value: object) -> bool:
    text = str(value).strip()
    return 3 <= len(text) <= 128 and not text.startswith(("http://", "https://"))


def _personal_record_evidence(url: str, page_url: str, array_path: str, samples: list[dict[str, object]], title: str, status: str, identity: str) -> bool:
    route = urlparse(url).path.lower()
    if (any(word in route for word in ("recommend", "job/list", "position/list", "hotjob", "advert"))
            or "search" in route and not any(word in route for word in ("application", "apply", "deliver", "record"))):
        return False
    # Require a personal application context and title/status fields. An ID adds
    # confidence but is not required to preserve an otherwise reliable record.
    has_id = _is_identity_field(identity)
    context = " ".join((route, page_url, array_path.lower(), identity.lower()))
    personal_marker = any(word in context for word in (
        "apply", "application", "submission", "submitted", "delivery", "deliver", "record", "history",
        "my-", "/my", "personal", "candidate", "投递", "申请", "应聘", "个人中心",
    ))
    explicit_application_route = any(
        marker in context for marker in ("application", "apply", "delivery", "deliver", "投递", "申请")
    )
    return personal_marker and bool(title) and (has_id or bool(status) and explicit_application_route)


def _iter_leaf_values(value: Any, path: str = "") -> list[tuple[str, object]]:
    leaves: list[tuple[str, object]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            leaves.extend(_iter_leaf_values(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value[:3]):
            child_path = f"{path}.{index}" if path else str(index)
            leaves.extend(_iter_leaf_values(child, child_path))
    else:
        leaves.append((path, value))
    return leaves


def _looks_like_title(text: str) -> bool:
    return 2 <= len(text) <= 100 and any(word.lower() in text.lower() for word in TITLE_WORDS)


def _looks_like_title_value(text: str, path: str) -> bool:
    compact = text.strip()
    if not _is_title_field(path):
        return False
    if _looks_like_title(compact):
        return True
    # Many sites use local titles that do not contain a known occupation word.
    # Trust a semantically named field only when its value looks like a short label,
    # rather than arbitrary prose, a URL, or an empty placeholder.
    if not 2 <= len(compact) <= 100:
        return False
    if compact.startswith(("http://", "https://", "{")):
        return False
    return not any(token in compact.lower() for token in ("click here", "learn more", "暂无", "无数据"))


def _looks_like_status(text: str) -> bool:
    return 1 <= len(text) <= 64 and any(word.lower() in text.lower() for word in STATUS_WORDS)


def _looks_like_status_code(text: str) -> bool:
    return text.isdigit() and len(text) <= 8


def _looks_like_time(text: str) -> bool:
    return bool(re.fullmatch(r"\d{10,13}", text.strip())) or (
        any(char.isdigit() for char in text) and ("-" in text or "/" in text or ":" in text)
    )


def _url_path(url: str) -> str:
    parsed = urlparse(url)
    return parsed.path


def _preview(text: str) -> str:
    compact = " ".join(text.split())
    return compact if len(compact) <= 60 else f"{compact[:57]}..."


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        result.append(value)
        seen.add(value)
    return result


def _dedupe_ranked(values: list[tuple[int, str]]) -> list[str]:
    ranked = sorted(enumerate(values), key=lambda item: (-item[1][0], item[0]))
    result: list[str] = []
    seen: set[str] = set()
    for _, (_, value) in ranked:
        if value in seen:
            continue
        result.append(value)
        seen.add(value)
    return result
