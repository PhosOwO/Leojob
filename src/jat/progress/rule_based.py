from __future__ import annotations

import json
import urllib.request
from urllib.parse import urljoin

from jat.core.models import RawApplication, SessionConfig
from jat.progress.base import AdapterSessionError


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
    with urllib.request.urlopen(request, timeout=30) as response:
        response_data = json.loads(response.read().decode("utf-8"))

    items = _get_path(response_data, endpoint.items_path)
    if not isinstance(items, list):
        raise ValueError(f"{session.company}: items_path did not resolve to a list: {endpoint.items_path}")

    applications: list[RawApplication] = []
    for item in items:
        if not isinstance(item, dict):
            continue

        extra = dict(item)
        applied_at = _optional_string(_get_path(item, endpoint.applied_at_path))
        if applied_at:
            extra["applied_at"] = applied_at

        raw_status = _optional_string(_get_path(item, endpoint.status_path)) or "UNKNOWN"
        raw_status = endpoint.status_map.get(raw_status, raw_status)

        applications.append(
            RawApplication(
                company=session.company,
                job_title=_optional_string(_get_path(item, endpoint.job_title_path)),
                raw_status=raw_status,
                source_id=_optional_string(_get_path(item, endpoint.id_path)),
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
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            current = current[int(part)]
        else:
            return None
    return current


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
