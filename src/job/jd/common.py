from __future__ import annotations

import html
import re
from typing import Any

from job.jd.models import AppliedJob


def _tencent_candidate(item: dict[str, Any]) -> dict[str, Any]:
    post_id = str(item.get("postId") or "")
    return {
        "job_id": post_id,
        "position_id": item.get("id"),
        "title": _optional_string(item.get("positionTitle")) or "",
        "project": _optional_string(item.get("projectName")),
        "location": _optional_string(item.get("workCities")),
        "department": _optional_string(item.get("bgs")),
        "url": f"https://join.qq.com/jobdesc.html?postId={post_id}" if post_id else None,
        "raw": item,
    }


def _moka_candidate(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "job_id": str(item.get("id") or ""),
        "title": _optional_string(item.get("title")) or "",
        "location": _locations_text(item.get("locations")),
        "department": _optional_string(item.get("departmentName")),
        "raw": item,
    }


def _jd_candidate(item: dict[str, Any], project: str) -> dict[str, Any]:
    req_id = str(item.get("reqId") or "")
    locations = []
    departments = []
    for req in item.get("requirementVoList") or []:
        if not isinstance(req, dict):
            continue
        if req.get("workCity"):
            locations.append(str(req["workCity"]))
        if req.get("positionBg"):
            departments.append(str(req["positionBg"]))
    return {
        "job_id": req_id,
        "publish_id": item.get("publishId"),
        "title": _optional_string(item.get("positionName")) or "",
        "project": project,
        "location": " / ".join(list(dict.fromkeys(locations))[:12]),
        "department": " / ".join(list(dict.fromkeys(departments))[:12]),
        "url": f"https://campus.jd.com/api/wx/position/index?type=present#/details?type=present&id={req_id}",
        "raw": item,
    }


def _get_path(value: Any, path: str) -> Any:
    current = value
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            current = current[int(part)]
        else:
            return None
    return current


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if item]
    return []


def _locations_text(value: Any) -> str | None:
    if not isinstance(value, list):
        return None
    names = []
    for item in value:
        if isinstance(item, dict):
            name = item.get("cityName") or item.get("name")
            if name:
                names.append(str(name))
    return " / ".join(list(dict.fromkeys(names))) or None


def _location_hint(job: AppliedJob) -> str | None:
    candidates = [
        _optional_string(job.extra.get("location")),
        _optional_string(job.extra.get("workCity")),
        _optional_string(job.extra.get("city")),
    ]
    for candidate in candidates:
        if candidate:
            if "深圳" in candidate:
                return "深圳"
            return candidate
    if "深圳" in job.title:
        return "深圳"
    return None


def _html_to_text(value: str | None) -> str | None:
    if not value:
        return None
    text = re.sub(r"</p\s*>", "\n", value)
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


