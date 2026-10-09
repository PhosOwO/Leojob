from __future__ import annotations

import json
import re
import urllib.request
from urllib.parse import urljoin

from jat.core.models import RawApplication, SessionConfig
from jat.progress.base import AdapterSessionError
from jat.executor import DiagnosticError, record_issue, record_step, stage
from jat.capture.diagnostics import ISSUES as CAPTURE_ISSUES
from jat.progress.diagnostics import ISSUES as PROGRESS_ISSUES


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
        data = json.dumps(endpoint.payload, ensure_ascii=False).encode("utf-8")
        headers.setdefault("content-type", "application/json")

    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    record_step("主动请求官网接口", evidence={"url": url, "method": method})
    with urllib.request.urlopen(request, timeout=30) as response:
        text = response.read().decode("utf-8")
    with stage("response_read", company=session.company):
        if not text.lstrip().startswith(("{", "[")):
            raise DiagnosticError(CAPTURE_ISSUES["RESPONSE_NOT_JSON"], {"url": url})
        try:
            response_data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DiagnosticError(CAPTURE_ISSUES["JSON_INVALID"], {"line": exc.lineno, "column": exc.colno}) from exc
        if isinstance(response_data, dict):
            message = str(response_data.get("message") or response_data.get("msg") or "")
            code = response_data.get("code")
            if re.search(r"登录.*(过期|失效)|session\s*expired", message, re.I):
                raise DiagnosticError(PROGRESS_ISSUES["SESSION_EXPIRED"], {"business_code": code})
            if str(code) == "401" or re.search(r"未登录|请先登录|not\s*login|unauthorized", message, re.I):
                raise DiagnosticError(PROGRESS_ISSUES["AUTH_REJECTED"], {"business_code": code})
            if response_data.get("success") is False:
                raise DiagnosticError(PROGRESS_ISSUES["RESPONSE_REJECTED"], {"business_code": code})

    items = _get_path(response_data, endpoint.items_path)
    if not isinstance(items, list):
        raise DiagnosticError(CAPTURE_ISSUES["ITEMS_PATH_MISMATCH"],
                              {"items_path": endpoint.items_path, "actual_type": type(items).__name__})

    applications: list[RawApplication] = []
    for item in items:
        if not isinstance(item, dict):
            continue

        extra = dict(item)
        applied_at = _first_string_at_path(item, _candidate_paths(endpoint.applied_at_path, endpoint.applied_at_paths))
        if applied_at:
            extra["applied_at"] = applied_at

        raw_status = _first_status_at_path(
            item,
            _candidate_paths(endpoint.status_path, endpoint.status_paths),
            endpoint.status_map,
        ) or "UNKNOWN"
        title = _first_string_at_path(item, _candidate_paths(endpoint.job_title_path, endpoint.job_title_paths))
        with stage("field_validation", company=session.company):
            if not title:
                record_issue(CAPTURE_ISSUES["JOB_FIELD_MISSING"], evidence={"job_title_path": endpoint.job_title_path}, action="保留原岗位名称")
            if raw_status == "UNKNOWN":
                raw_value = next((_get_path(item, path) for path in _candidate_paths(endpoint.status_path, endpoint.status_paths)
                                  if _get_path(item, path) is not None), None)
                record_issue(CAPTURE_ISSUES["STATUS_FIELD_MISSING" if raw_value is None else "STATUS_UNMAPPED"],
                             evidence={"status_path": endpoint.status_path, "raw_status": raw_value}, action="写入状态待识别")

        applications.append(
            RawApplication(
                company=session.company,
                job_title=title,
                raw_status=raw_status,
                source_id=_first_string_at_path(item, _candidate_paths(endpoint.id_path, endpoint.id_paths)),
                source_url=endpoint.source_url or url,
                extra=extra,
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
