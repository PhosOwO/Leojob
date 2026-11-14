from __future__ import annotations

import json
import hashlib
import re
from dataclasses import asdict, dataclass, replace
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from jat.core.models import RawApplication
from jat.core.timestamps import normalize_timestamp
from jat.executor import DiagnosticError, record_issue, record_step
from jat.capture.diagnostics import ISSUES
from jat.core.response import classify_response
from jat.capture.title_validation import is_valid_job_title


@dataclass(frozen=True)
class CaptureRule:
    company: str
    method: str
    url_contains: str
    items_path: str
    job_title_path: str
    status_path: str
    id_path: str | None = None
    applied_at_path: str | None = None
    job_title_paths: tuple[str, ...] = ()
    status_paths: tuple[str, ...] = ()
    id_paths: tuple[str, ...] = ()
    applied_at_paths: tuple[str, ...] = ()
    status_map: dict[str, str] | None = None
    kind: str = "list"
    source: str = "builtin"


def default_builtin_rules_path() -> Path:
    return Path(__file__).with_name("rules.builtin.json")


def load_builtin_rules(path: Path | None = None) -> list[CaptureRule]:
    if path is not None:
        if not path.exists():
            return []
        return _rules_from_json_text(path.read_text(encoding="utf-8"))

    try:
        text = resources.files("jat.capture").joinpath("rules.builtin.json").read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError):
        return []
    return _rules_from_json_text(text)


def load_all_rules(*, builtin_path: Path | None = None) -> list[CaptureRule]:
    return load_builtin_rules(builtin_path)


def _rules_from_json_text(text: str) -> list[CaptureRule]:
    raw = json.loads(text)
    items = raw.get("rules") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return []

    rules: list[CaptureRule] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            job_title_paths = _required_paths(item, "job_title_path", "job_title_paths")
            status_paths = _required_paths(item, "status_path", "status_paths")
            id_paths = _optional_paths(item, "id_path", "id_paths")
            applied_at_paths = _optional_paths(item, "applied_at_path", "applied_at_paths")
            rules.append(
                CaptureRule(
                    company=str(item["company"]).strip().lower(),
                    method=str(item.get("method") or "GET").upper(),
                    url_contains=str(item["url_contains"]).strip(),
                    items_path=str(item["items_path"]).strip(),
                    job_title_path=job_title_paths[0],
                    status_path=status_paths[0],
                    id_path=id_paths[0] if id_paths else None,
                    applied_at_path=applied_at_paths[0] if applied_at_paths else None,
                    job_title_paths=tuple(job_title_paths),
                    status_paths=tuple(status_paths),
                    id_paths=tuple(id_paths),
                    applied_at_paths=tuple(applied_at_paths),
                    status_map=_string_map(item.get("status_map")),
                    kind=_optional_string(item.get("kind")) or "list",
                    source=_optional_string(item.get("source")) or "builtin",
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return rules


def save_builtin_rule(rule: CaptureRule, path: Path | None = None) -> CaptureRule:
    rules_path = path or default_builtin_rules_path()
    builtin_rule = replace(rule, source="builtin")
    rules = [existing for existing in load_builtin_rules(rules_path) if not _same_rule(existing, builtin_rule)]
    _write_rules(rules_path, [*rules, builtin_rule])
    return builtin_rule


def _write_rules(path: Path, rules: list[CaptureRule]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"rules": [asdict(item) for item in rules]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def applications_from_rules(
    capture: dict[str, object],
    *,
    company: str,
    rules: list[CaptureRule],
    diagnostics: bool = True,
) -> tuple[list[RawApplication], CaptureRule | None]:
    matches: list[tuple[list[RawApplication], CaptureRule]] = []
    requests = capture.get("requests")
    for rule in rules:
        if rule.company != company:
            continue
        applications: list[RawApplication] = []
        if isinstance(requests, list):
            for index, request in enumerate(requests):
                if not isinstance(request, dict):
                    continue
                if (str(request.get("method") or "GET").upper() != rule.method
                        or rule.url_contains not in str(request.get("url") or "")
                        or classify_response(request).get("kind") != "valid"):
                    continue
                applications.extend(applications_from_rule(capture, rule, diagnostics=diagnostics, request_index=index))
        else:
            applications = applications_from_rule(capture, rule, diagnostics=diagnostics)
        if applications:
            matches.append((applications, rule))
    if not matches:
        return [], None
    if len(matches) > 1:
        by_id: dict[str, tuple[str, str]] = {}
        for applications, rule in matches:
            for application in applications:
                if not application.source_id:
                    continue
                previous = by_id.get(application.source_id)
                current = (str(application.job_title or ""), application.raw_status)
                if previous is not None and previous != current:
                    raise DiagnosticError(ISSUES["ENDPOINT_CONFLICT"], {"candidate_count": len(matches),
                                          "items_path": rule.items_path, "status_path": rule.status_path})
                by_id[application.source_id] = current
    # A locally validated repair rule outranks a stale builtin rule when both
    # identify the same number of records.
    return max(matches, key=lambda match: (
        sum(bool(item.source_id) for item in match[0]),
        match[1].source == "user",
    ))


def applications_from_rule(
    capture: dict[str, object], rule: CaptureRule, *, diagnostics: bool = True,
    request_index: int | None = None,
) -> list[RawApplication]:
    request = _find_request(capture, rule, request_index=request_index)
    if request is None:
        return []

    classification = classify_response(request)
    if classification.get("kind") != "valid":
        issue_name = "REQUEST_FIELD_MISSING" if classification.get("kind") == "required_field_missing" else "RESPONSE_REJECTED"
        raise DiagnosticError(ISSUES[issue_name], {
            "url": request.get("url"), "method": rule.method, "request_id": request.get("requestId"),
            **{key: value for key, value in classification.items() if key not in {"kind", "response_type"}},
        })

    if rule.kind == "tencent_apply_process":
        return _tencent_applications_from_rule(capture, request, rule)

    items = _get_path(request.get("responseJson"), rule.items_path)
    if not isinstance(items, list):
        if diagnostics:
            record_issue(ISSUES["ITEMS_PATH_MISMATCH"], company=rule.company,
                         evidence={"items_path": rule.items_path, "actual_type": type(items).__name__,
                                   "url": request.get("url"), "method": rule.method})
        return []

    applications: list[RawApplication] = []
    skipped = 0
    capture_uuid = str(capture.get("capture_uuid") or capture.get("captureUuid") or "").strip()
    seen_ids: dict[str, tuple[str, str]] = {}
    for item_index, item in enumerate(items):
        if not isinstance(item, dict):
            skipped += 1
            continue
        title_paths = _candidate_paths(rule.job_title_path, rule.job_title_paths)
        status = _first_status_at_path(item, _candidate_paths(rule.status_path, rule.status_paths), rule.status_map)
        title_candidate = next((
            (path, value) for path in title_paths
            if (value := _first_string_at_path(item, (path,)))
            and is_valid_job_title(value, field_path=path, raw_status=status)
        ), (None, None))
        title_path, title = title_candidate
        identity = _first_string_at_path(item, _candidate_paths(rule.id_path, rule.id_paths))
        title_valid = bool(title)
        if not title_valid or (rule.id_path and not identity):
            skipped += 1
            issue = "JOB_FIELD_MISSING" if not title_valid else "APPLICATION_ID_MISSING"
            if diagnostics:
                record_issue(ISSUES.get(issue, ISSUES["RECORDS_PARTIALLY_PARSED"]), company=rule.company,
                             evidence={"job_title_path": rule.job_title_path, "status_path": rule.status_path,
                                       "items_path": rule.items_path})
            continue
        # A missing or opaque progress value does not invalidate an otherwise
        # identifiable application record. Keep the record and link users to its
        # personal application page instead of dropping it or inventing a stage.
        status = status or "官网查看"
        request_index = next((index for index, value in enumerate(capture.get("requests", [])) if value is request), -1)
        current = (title, status)
        previous = seen_ids.get(identity) if identity else None
        if previous is not None:
            if previous != current:
                raise DiagnosticError(ISSUES["ENDPOINT_CONFLICT"], {
                    "items_path": rule.items_path, "job_title_path": title_path,
                    "status_path": rule.status_path,
                })
            continue
        if identity:
            seen_ids[identity] = current
        extra = dict(item)
        extra["_capture_evidence"] = {"request_index": request_index,
            "item_index": item_index,
            "request_id": request.get("requestId") or request.get("captureId") or "",
            "items_path": rule.items_path, "job_title_path": title_path,
            "status_path": rule.status_path, "id_path": rule.id_path or "",
            "applied_at_path": rule.applied_at_path or "", "rule_source": rule.source}
        applied_at = normalize_timestamp(_first_value_at_path(item, _candidate_paths(rule.applied_at_path, rule.applied_at_paths)))
        if applied_at:
            extra["applied_at"] = applied_at
        if capture_uuid:
            extra["capture_observation_id"] = hashlib.sha256(
                f"{capture_uuid}:{request_index}:{rule.items_path}:{item_index}".encode("utf-8")
            ).hexdigest()
        applications.append(
            RawApplication(
                company=rule.company,
                job_title=title,
                raw_status=status,
                source_id=identity,
                source_url=str(capture.get("pageUrl") or request.get("url") or ""),
                extra=extra,
            )
        )
    if skipped and diagnostics:
        record_issue(ISSUES["RECORDS_PARTIALLY_PARSED"], company=rule.company,
                     evidence={"skipped": skipped, "applications_found": len(applications),
                               "items_path": rule.items_path, "job_title_path": rule.job_title_path,
                               "status_path": rule.status_path})
    if diagnostics:
        record_step("规则记录解析完成", evidence={"items_path": rule.items_path, "applications_found": len(applications),
                    "skipped": skipped, "status_mapped": sum(1 for item in applications if item.raw_status != "UNKNOWN")})
    return applications


def _tencent_applications_from_rule(
    capture: dict[str, object],
    request: dict[str, object],
    rule: CaptureRule,
) -> list[RawApplication]:
    process = _get_path(request.get("responseJson"), rule.items_path)
    if not isinstance(process, dict):
        return []

    title = _optional_string(_get_path(process, rule.job_title_path))
    if not title:
        return []
    identity = _optional_string(_get_path(process, rule.id_path))
    if not identity:
        if diagnostics:
            record_issue(ISSUES["APPLICATION_ID_MISSING"], company=rule.company,
                         evidence={"items_path": rule.items_path, "id_path": rule.id_path})
        return []

    return [
        RawApplication(
            company=rule.company,
            job_title=title,
            raw_status=_tencent_raw_status(process),
            source_id=identity,
            source_url=str(capture.get("pageUrl") or request.get("url") or ""),
            extra=process,
        )
    ]


def validate_rule(capture: dict[str, object], rule: CaptureRule) -> list[RawApplication]:
    applications = applications_from_rule(capture, rule)
    if not applications:
        raise ValueError("rule did not extract applications")
    return applications


def empty_rule(capture: dict[str, object], company: str, rules: list[CaptureRule]) -> CaptureRule | None:
    """Only an already-known personal endpoint can establish a valid empty list."""
    for rule in rules:
        if rule.company != company or rule.kind != "list":
            continue
        request = _find_request(capture, rule)
        if request is None or classify_response(request).get("kind") != "valid":
            continue
        data = request.get("responseJson")
        # A known URL alone is not enough: the rule must match this response shape and
        # the endpoint must have an application-list identity in its URL.
        parsed_url = urlparse(str(request.get("url") or ""))
        route = f"{parsed_url.path}?{parsed_url.query}".lower()
        if not any(token in route for token in ("apply", "application", "deliver", "delivery", "record")):
            continue
        if _get_path(data, rule.items_path) == []:
            record_step("builtin 规则确认个人投递接口返回空列表", evidence={"items_path": rule.items_path,
                        "url": request.get("url"), "method": rule.method})
            return rule
    return None


def _find_request(capture: dict[str, object], rule: CaptureRule, *, request_index: int | None = None) -> dict[str, object] | None:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return None
    if request_index is not None:
        if not 0 <= request_index < len(requests):
            return None
        request = requests[request_index]
        if (not isinstance(request, dict)
                or str(request.get("method") or "GET").upper() != rule.method
                or rule.url_contains not in str(request.get("url") or "")
                or classify_response(request).get("kind") != "valid"):
            return None
        return request
    for request in requests:
        if not isinstance(request, dict):
            continue
        method = str(request.get("method") or "GET").upper()
        url = str(request.get("url") or "")
        if method != rule.method or rule.url_contains not in url:
            continue
        classification = classify_response(request)
        if classification.get("kind") == "valid":
            return request
        issue_name = {"required_field_missing": "REQUEST_FIELD_MISSING", "login_invalid": "LOGIN_INVALID",
                      "permission_denied": "PERMISSION_DENIED", "http_error": "HTTP_ERROR",
                      "business_rejected": "RESPONSE_REJECTED", "undetermined": "RESPONSE_UNDETERMINED",
                      "invalid_json": "JSON_INVALID", "non_json": "RESPONSE_NOT_JSON"}.get(str(classification.get("kind")))
        if issue_name:
            record_issue(ISSUES[issue_name], company=rule.company,
                         evidence={"request_id": request.get("requestId") or request.get("captureId"),
                                   "http_status": classification.get("http_status"),
                                   "business_code": classification.get("business_code"),
                                   "required_field": classification.get("required_field"),
                                   "response_classification": classification.get("kind")})
    return None


def _response_looks_failed(response: object) -> bool:
    if not isinstance(response, dict):
        return False
    if response.get("success") is False:
        return True
    code = _optional_string(response.get("code"))
    if not code:
        return False
    normalized = code.upper()
    return normalized in {"401", "403", "500", "ERROR", "FAIL", "FAILED", "UNAUTHORIZED", "FORBIDDEN"}


def _response_confirms_success(response: object) -> bool:
    if not isinstance(response, dict):
        return True
    if response.get("success") is True:
        return True
    code = _optional_string(response.get("code"))
    return code is None or code.upper() in {"0", "1", "0000", "00000", "000000", "200", "10000", "OK", "SUCCESS"}


def _same_rule(left: CaptureRule, right: CaptureRule) -> bool:
    return (
        left.company == right.company
        and left.method == right.method
        and left.url_contains == right.url_contains
        and left.items_path == right.items_path
    )


def _get_path(value: object, path: str | None) -> object:
    if not path:
        return value
    current = value
    for part in _path_parts(path):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and _is_int(part):
            index = int(part)
            if not -len(current) <= index < len(current):
                return None
            current = current[index]
        else:
            return None
    return current


def _path_parts(path: str) -> list[str]:
    parts: list[str] = []
    for raw_part in path.split("."):
        part = raw_part
        while "[" in part and "]" in part:
            before, rest = part.split("[", 1)
            index, after = rest.split("]", 1)
            if before:
                parts.append(before)
            if index:
                parts.append(index)
            part = after
        if part:
            parts.append(part)
    return parts


def _is_int(value: str) -> bool:
    return value.isdigit() or (value.startswith("-") and value[1:].isdigit())


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _required_paths(item: dict[str, object], singular_key: str, plural_key: str) -> list[str]:
    paths = _optional_paths(item, singular_key, plural_key)
    if not paths:
        raise KeyError(singular_key)
    return paths


def _optional_paths(item: dict[str, object], singular_key: str, plural_key: str) -> list[str]:
    paths: list[str] = []
    singular = _optional_string(item.get(singular_key))
    if singular:
        paths.append(singular)
    plural = item.get(plural_key)
    if isinstance(plural, list):
        paths.extend(text for value in plural if (text := _optional_string(value)))
    return _dedupe(paths)


def _candidate_paths(primary: str | None, fallback: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(_dedupe([path for path in [primary, *fallback] if path]))


def _first_value_at_path(value: object, paths: tuple[str, ...]) -> object:
    for path in paths:
        result = _get_path(value, path)
        if _optional_string(result):
            return result
    return None


def _first_string_at_path(value: object, paths: tuple[str, ...]) -> str | None:
    return _optional_string(_first_value_at_path(value, paths))


def _first_status_at_path(
    value: object,
    paths: tuple[str, ...],
    status_map: dict[str, str] | None,
) -> str | None:
    for path in paths:
        status = _mapped_status(_get_path(value, path), status_map, path)
        if status:
            return status
    return None


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        result.append(value)
        seen.add(value)
    return result


def _string_map(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(item) for key, item in value.items()}


def _mapped_status(value: object, status_map: dict[str, str] | None, path: str | None = None) -> str | None:
    status = _optional_string(value)
    if not status:
        return None
    mapped = (status_map or {}).get(status)
    if mapped:
        return mapped
    if status.isdigit() and (path or "").lower().split(".")[-1] in {"stage_id", "stageid"}:
        return "官网查看"
    numeric_fallback = (status_map or {}).get("__numeric__")
    if status.isdigit() and numeric_fallback:
        return numeric_fallback
    if status.isdigit():
        return "官网查看"
    if _looks_like_unmapped_identifier(status, path):
        return None
    return status


def _looks_like_unmapped_identifier(status: str, path: str | None) -> bool:
    lowered_path = (path or "").lower()
    if lowered_path.endswith("_id") or lowered_path.endswith(".id") or lowered_path == "id":
        return True
    if re.fullmatch(r"\d+", status):
        return True
    if re.fullmatch(r"[0-9a-fA-F]{16,}", status):
        return True
    if re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", status):
        return True
    return False


def _tencent_raw_status(process: dict[str, object]) -> str:
    assessment = _get_path(process, "assessmentInfo")
    if isinstance(assessment, dict) and _optional_string(assessment.get("testAddress")):
        return "测评"

    assessment_status = _optional_string(_get_path(process, "assessmentInfo.status"))
    if assessment_status and assessment_status != "0":
        return "测评"

    current_written_test = _get_path(process, "currentWrittenTest")
    if isinstance(current_written_test, dict) and any(_optional_string(value) for value in current_written_test.values()):
        return "笔试"

    written_test_status = _optional_string(_get_path(process, "writtenTestInfo.status"))
    if written_test_status and written_test_status != "0":
        return "笔试"

    current_status = _optional_string(_get_path(process, "currentStatus.status"))
    apply_process_type = _optional_string(_get_path(process, "currentStatus.applyProcessType"))
    if current_status or apply_process_type:
        parts = []
        if current_status:
            parts.append(f"currentStatus={current_status}")
        if apply_process_type:
            parts.append(f"applyProcessType={apply_process_type}")
        return " / ".join(parts)

    return "UNKNOWN"


def url_path_contains(url: str) -> str:
    parsed = urlparse(url)
    return parsed.path or url
