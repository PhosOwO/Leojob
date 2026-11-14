from __future__ import annotations

import json
import re
import urllib.request
from urllib.error import HTTPError
from urllib.parse import urljoin

from jat.core.models import RawApplication, SessionConfig
from jat.core.timestamps import normalize_timestamp
from jat.progress.base import AdapterSessionError
from jat.executor import DiagnosticError, record_issue, record_step, stage
from jat.capture.diagnostics import ISSUES as CAPTURE_ISSUES
from jat.capture.title_validation import is_valid_job_title
from jat.progress.diagnostics import ISSUES as PROGRESS_ISSUES
from jat.core.response import classify_response


def fetch_rule_based_applications(session: SessionConfig) -> list[RawApplication]:
    _require_usable_session(session)
    endpoint = session.applications
    if endpoint is None:
        return []

    url = _build_url(session.base_url, endpoint.url)
    method = endpoint.method.upper()
    headers = dict(session.headers)
    data = None
    if method == "POST":
        payload = endpoint.payload
        if (not payload and session.company.lower() == "bilibili"
                and "/api/campus/deliverRecord/getDeliverRecordList" in endpoint.url):
            payload = {"pageNum": 1, "pageSize": 10}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers.setdefault("content-type", "application/json")

    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    record_step("主动请求官网接口", evidence={"url": url, "method": method})
    http_status = None
    content_type = ""
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            http_status = getattr(response, "status", None)
            if http_status is None and callable(getattr(response, "getcode", None)):
                http_status = response.getcode()
            if http_status is None:
                http_status = 200
            response_headers = getattr(response, "headers", None)
            content_type = response_headers.get("Content-Type", "") if response_headers else ""
            text = response.read().decode("utf-8")
    except HTTPError as exc:
        # Keep only structural evidence from error bodies; never persist their text.
        body = exc.read(65536)
        error_evidence = _response_evidence(body.decode("utf-8", errors="replace"), exc.code,
                                            exc.headers.get("Content-Type", "") if exc.headers else "")
        exc.jat_response_evidence = error_evidence
        raise
    with stage("response_read", company=session.company):
        base_evidence = _response_evidence(text, http_status, content_type)
        if not text.lstrip().startswith(("{", "[")):
            raise DiagnosticError(CAPTURE_ISSUES["RESPONSE_NOT_JSON"], {"url": url, **base_evidence})
        try:
            response_data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DiagnosticError(CAPTURE_ISSUES["JSON_INVALID"], {
                "line": exc.lineno, "column": exc.colno, **base_evidence,
            }) from exc
        parsed_evidence = _response_evidence(response_data, http_status, content_type)
        classification = classify_response({"responseStatus": http_status, "responseJson": response_data,
                                            "responseBodyCaptured": True, "responseParseStatus": "json"})
        if classification.get("kind") != "valid":
            kind = classification.get("kind")
            if kind == "login_invalid":
                issue = PROGRESS_ISSUES["AUTH_REJECTED"]
            elif kind == "permission_denied":
                issue = PROGRESS_ISSUES["ACCESS_DENIED"]
            elif kind == "required_field_missing":
                issue = PROGRESS_ISSUES["REQUEST_FIELD_MISSING"]
            elif kind in {"business_rejected", "http_error"}:
                issue = PROGRESS_ISSUES["RESPONSE_REJECTED"]
            else:
                issue = CAPTURE_ISSUES["RESPONSE_UNDETERMINED"]
            raise DiagnosticError(issue, {**parsed_evidence,
                "response_classification": kind,
                **{key: value for key, value in classification.items() if key not in {"kind", "response_type"}}})
        if isinstance(response_data, dict):
            record_step("官网接口响应结构", evidence=parsed_evidence)
    items = _get_path(response_data, endpoint.items_path)
    if not isinstance(items, list):
        shape_evidence = parsed_evidence
        raise DiagnosticError(CAPTURE_ISSUES["ITEMS_PATH_MISMATCH"],
                              {"items_path": endpoint.items_path, "actual_type": type(items).__name__, **shape_evidence})

    applications: list[RawApplication] = []
    for item in items:
        if not isinstance(item, dict):
            continue

        extra: dict[str, object] = dict(item)
        applied_at = normalize_timestamp(_first_value_at_path(item, _candidate_paths(endpoint.applied_at_path, endpoint.applied_at_paths)))
        if applied_at:
            extra["applied_at"] = applied_at

        raw_status = _first_status_at_path(
            item,
            _candidate_paths(endpoint.status_path, endpoint.status_paths),
            endpoint.status_map,
        ) or "官网查看"
        title_path = ""
        title = None
        for candidate_path in _candidate_paths(endpoint.job_title_path, endpoint.job_title_paths):
            candidate_title = _optional_string(_get_path(item, candidate_path))
            if is_valid_job_title(candidate_title, field_path=candidate_path, raw_status=raw_status):
                title = candidate_title
                title_path = candidate_path
                break
        with stage("field_validation", company=session.company):
            if not title:
                record_issue(CAPTURE_ISSUES["JOB_FIELD_MISSING"], evidence={"job_title_path": endpoint.job_title_path}, action="保留原岗位名称和进度")
            if raw_status == "UNKNOWN":
                raw_value = next((_get_path(item, path) for path in _candidate_paths(endpoint.status_path, endpoint.status_paths)
                                  if _get_path(item, path) is not None), None)
                record_issue(CAPTURE_ISSUES["STATUS_FIELD_MISSING" if raw_value is None else "STATUS_UNMAPPED"],
                             evidence={"status_path": endpoint.status_path, "raw_status": raw_value}, action="写入状态待识别")

        if not title:
            continue
        source_id = _first_string_at_path(item, _candidate_paths(endpoint.id_path, endpoint.id_paths))
        applications.append(
            RawApplication(
                company=session.company,
                job_title=title,
                raw_status=raw_status,
                source_id=source_id,
                source_url=endpoint.source_url or url,
                extra={
                    **extra,
                    "_capture_evidence": {
                        "job_title_path": title_path,
                        "status_path": endpoint.status_path,
                        "id_path": endpoint.id_path or "",
                    },
                },
            )
        )

    return applications


def _require_usable_session(session: SessionConfig) -> None:
    if not session.enabled:
        raise AdapterSessionError("未登录或 Session 未启用")
    if not session.headers:
        raise AdapterSessionError("未配置 Cookie/Header")
    if any(value.strip().upper() == "TODO" for value in session.headers.values()):
        raise AdapterSessionError("Cookie/Header 仍是 TODO，请替换为登录后的真实值")


def _build_url(base_url: str | None, url: str) -> str:
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if not base_url:
        raise ValueError("base_url is required when applications.url is relative")
    return urljoin(base_url.rstrip("/") + "/", url.lstrip("/"))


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


def _safe_top_level_keys(value: dict[object, object]) -> str:
    """Return bounded schema names only; never persist arbitrary response keys."""
    keys = sorted(str(key) for key in value.keys())
    safe = [key[:40] for key in keys[:20] if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", key)]
    return ",".join(safe)


def _response_evidence(value: object, http_status: object, content_type: str) -> dict[str, object]:
    """Summarize response shape without retaining arbitrary response content."""
    if isinstance(value, (str, bytes)):
        text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            parsed = None
            stripped = text.lstrip()
            response_type = ("empty" if not stripped else "invalid_json"
                             if stripped.startswith(("{", "[")) else "non_json_text")
        else:
            response_type = "json_object" if isinstance(parsed, dict) else "json_array" if isinstance(parsed, list) else "json_scalar"
        if parsed is not None:
            value = parsed
        else:
            value = None
    else:
        response_type = "json_object" if isinstance(value, dict) else "json_array" if isinstance(value, list) else "json_scalar"

    evidence: dict[str, object] = {
        "http_status": http_status,
        "content_type": content_type,
        "response_type": response_type,
    }
    if isinstance(value, dict):
        evidence.update(
            response_keys=_safe_top_level_keys(value),
            business_code=value.get("code"),
            data_type=type(value.get("data")).__name__,
        )
    return evidence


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


def _candidate_paths(primary: str | None, fallback: tuple[str, ...]) -> tuple[str, ...]:
    paths: list[str] = []
    if primary:
        paths.append(primary)
    paths.extend(fallback)
    return tuple(_dedupe(paths))


def _first_string_at_path(value: object, paths: tuple[str, ...]) -> str | None:
    for path in paths:
        text = _optional_string(_get_path(value, path))
        if text:
            return text
    return None


def _first_value_at_path(value: object, paths: tuple[str, ...]) -> object:
    for path in paths:
        result = _get_path(value, path)
        if result is not None and result != "":
            return result
    return None


def _first_status_at_path(
    value: object,
    paths: tuple[str, ...],
    status_map: dict[str, str],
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


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _mapped_status(value: object, status_map: dict[str, str], path: str | None = None) -> str | None:
    status = _optional_string(value)
    if not status:
        return None
    mapped = status_map.get(status)
    if mapped:
        return mapped
    if status.isdigit() and (path or "").lower().split(".")[-1] in {"stage_id", "stageid"}:
        return "官网查看"
    numeric_fallback = status_map.get("__numeric__")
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
