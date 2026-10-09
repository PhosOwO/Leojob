from __future__ import annotations

import json
import urllib.request
from urllib.parse import urljoin

from jat.progress.base import CompanyAdapter
from jat.core.models import RawApplication, SessionConfig
from jat.progress.diagnostics import raise_if_login_invalid

DEFAULT_ITEMS_PATH = "result.list"
DEFAULT_JOB_TITLE_PATH = "applyPositionName"
DEFAULT_STATUS_PATH = "applyStageCode"
DEFAULT_ID_PATH = "applyCode"


class KuaishouAdapter(CompanyAdapter):
    company = "kuaishou"
    display_name = "快手"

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
        raise_if_login_invalid(data)

        items_path = endpoint.items_path or DEFAULT_ITEMS_PATH
        job_title_path = endpoint.job_title_path or DEFAULT_JOB_TITLE_PATH
        status_path = endpoint.status_path or DEFAULT_STATUS_PATH
        id_path = endpoint.id_path or DEFAULT_ID_PATH

        items = _get_path(data, items_path)
        if not isinstance(items, list):
            raise ValueError(f"kuaishou: items_path did not resolve to a list: {items_path}")

        applications: list[RawApplication] = []
        for item in items:
            if not isinstance(item, dict):
                continue

            stage_status = _string_or_unknown(_get_path(item, status_path))
            raw_status = _kuaishou_raw_status(stage_status, item)
            applications.append(
                RawApplication(
                    company=self.company,
                    job_title=_optional_string(_get_path(item, job_title_path)),
                    raw_status=raw_status,
                    source_id=_optional_string(_get_path(item, id_path)),
                    source_url=endpoint.source_url or url,
                    extra=item,
                )
            )

        return applications

    def _not_implemented(self) -> NotImplementedError:
        from jat.progress.base import AdapterNotImplementedError

        return AdapterNotImplementedError(
            "快手个人投递进度接口尚未配置；请先完成 /campus/my-apply XHR discovery 后填写 [kuaishou.applications]"
        )


def _build_url(base_url: str | None, url: str) -> str:
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if not base_url:
        raise ValueError("kuaishou: base_url is required when applications.url is relative")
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


def _string_or_unknown(value: object) -> str:
    return _optional_string(value) or "UNKNOWN"


def _kuaishou_raw_status(stage_status: str, item: dict[str, object]) -> str:
    if item.get("ifArchive") is True:
        return f"已结束（{stage_status}）"
    return stage_status



