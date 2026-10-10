from __future__ import annotations

import json
import urllib.request
from urllib.parse import urljoin

from jat.progress.base import CompanyAdapter
from jat.core.models import RawApplication, SessionConfig
from jat.progress.diagnostics import raise_if_login_invalid


class NetEaseAdapter(CompanyAdapter):
    company = "netease"
    display_name = "网易"

    def _fetch_applications(self, session: SessionConfig) -> list[RawApplication]:
        endpoint = session.applications
        if endpoint is None:
            raise self._not_implemented()

        url = _build_url(session.base_url, endpoint.url)
        headers = dict(session.headers)
        headers.setdefault("accept", "application/json, text/plain, */*")
        _copy_csrf_cookie_to_header(headers)

        request = urllib.request.Request(url, headers=headers, method=endpoint.method.upper())
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
        raise_if_login_invalid(data)

        items = _collect_application_items(data)
        applications: list[RawApplication] = []
        for item in items:
            raw_status = _optional_string(item.get("applyStatusValue")) or "UNKNOWN"
            applications.append(
                RawApplication(
                    company=self.company,
                    job_title=_optional_string(item.get("applyPosition")),
                    raw_status=raw_status,
                    source_id=_optional_string(item.get("id")),
                    source_url=endpoint.source_url or url,
                    extra=item,
                )
            )

        return applications

    def _not_implemented(self) -> NotImplementedError:
        from jat.progress.base import AdapterNotImplementedError

        return AdapterNotImplementedError(
            "网易个人投递进度接口尚未配置；请先导出 /api/campuspc/apply/find 的登录态"
        )


def _build_url(base_url: str | None, url: str) -> str:
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if not base_url:
        raise ValueError("netease: base_url is required when applications.url is relative")
    return urljoin(base_url.rstrip("/") + "/", url.lstrip("/"))


def _copy_csrf_cookie_to_header(headers: dict[str, str]) -> None:
    if "csrftoken" in {key.lower() for key in headers}:
        return

    cookie = headers.get("cookie", "")
    for part in cookie.split(";"):
        name, separator, value = part.strip().partition("=")
        if separator and name == "csrfToken" and value:
            headers["csrftoken"] = value
            return


def _collect_application_items(data: object) -> list[dict[str, object]]:
    if not isinstance(data, dict):
        return []

    payload = data.get("data")
    if not isinstance(payload, dict):
        return []

    items: list[dict[str, object]] = []
    for key, value in payload.items():
        if not key.endswith("List") or not isinstance(value, list):
            continue
        for item in value:
            if isinstance(item, dict):
                items.append(item)
    return items


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None



