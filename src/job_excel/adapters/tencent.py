from __future__ import annotations

import json
import urllib.request
from urllib.parse import urljoin

from job_excel.adapters.base import CompanyAdapter
from job_excel.capture import tencent_application_from_process
from job_excel.models import ApplicationStatus, RawApplication, SessionConfig


class TencentAdapter(CompanyAdapter):
    company = "tencent"
    display_name = "腾讯"

    def _fetch_applications(self, session: SessionConfig) -> list[RawApplication]:
        endpoint = session.applications
        if endpoint is None:
            raise self._not_implemented()

        url = _build_url(session.base_url, endpoint.url)
        payload = None
        headers = dict(session.headers)
        method = endpoint.method.upper()

        if method == "POST":
            payload = json.dumps(endpoint.payload, ensure_ascii=False).encode("utf-8")
            headers.setdefault("content-type", "application/json")

        request = urllib.request.Request(url, data=payload, headers=headers, method=method)
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))

        process = _get_path(data, endpoint.items_path)
        if isinstance(process, dict) and _get_path(process, "positionInfo.applyPositionTxt") is not None:
            return [
                tencent_application_from_process(
                    process,
                    company=self.company,
                    source_url=endpoint.source_url or url,
                )
            ]

        items = _get_path(data, endpoint.items_path)
        if not isinstance(items, list):
            raise ValueError(f"tencent: items_path did not resolve to a list or process object: {endpoint.items_path}")

        applications: list[RawApplication] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            applications.append(
                RawApplication(
                    company=self.company,
                    job_title=_optional_string(_get_path(item, endpoint.job_title_path)),
                    normalized_status=ApplicationStatus.UNKNOWN,
                    raw_status=_optional_string(_get_path(item, endpoint.status_path)) or "UNKNOWN",
                    source_id=_optional_string(_get_path(item, endpoint.id_path)),
                    source_url=endpoint.source_url or url,
                    extra=item,
                )
            )

        return applications

    def _not_implemented(self) -> NotImplementedError:
        from job_excel.adapters.base import AdapterNotImplementedError

        return AdapterNotImplementedError(
            "腾讯个人投递进度接口尚未配置；请先导出 /api/v1/apply/getApplyProcess 的抓包结果"
        )


def _build_url(base_url: str | None, url: str) -> str:
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if not base_url:
        raise ValueError("tencent: base_url is required when applications.url is relative")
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
