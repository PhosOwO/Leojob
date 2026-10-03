from __future__ import annotations

import urllib.parse
from typing import Any

from job.jd.common import (
    _location_hint,
    _optional_string,
)
from job.jd.http_client import _json_headers, _json_request, _safe_json_request
from job.jd.matching import (
    _ambiguous_match,
    _extract_generic_candidates,
    _no_match,
    _public_candidates,
    _rank_candidates,
)
from job.jd.models import AppliedJob, JDMatch
from job.core.models import RawApplication

def collect_netease(job: AppliedJob, *, timeout: int) -> JDMatch:
    exact_match = _netease_exact_match(job, timeout=timeout)
    if exact_match is not None:
        return exact_match

    capture_match = _netease_capture_match(job)
    if capture_match is not None:
        return capture_match

    errors: list[str] = []
    urls = [
        "https://campus.163.com/api/campuspc/getJobList?projectId=69",
        "https://campus.163.com/api/campuspc/getJobList?projectId=69&page=1&pageSize=50",
        "https://campus.163.com/api/campuspc/job/getJobList?projectId=69",
    ]
    for url in urls:
        data = _safe_json_request(url, headers=_json_headers("https://campus.163.com/app/job"), timeout=timeout)
        if "error" in data:
            errors.append(f"{url}: {data['error']}")
            continue
        candidates = _extract_generic_candidates(data)
        ranked = _rank_candidates(job.title, candidates)
        if ranked:
            return _ambiguous_match(job, ranked, ["网易接口返回候选，但 provider 尚未完成详情字段映射"])
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="not_found",
        confidence=0.0,
        evidence=["缺少网易最新公开岗位接口映射；当前本地也没有 netease-latest.json 抓包"],
        errors=errors or ["未找到可用网易公开岗位接口"],
    )


def _netease_exact_match(job: AppliedJob, *, timeout: int) -> JDMatch | None:
    position_id = _optional_string(job.extra.get("positionId"))
    project_id = _optional_string(job.extra.get("projectId"))
    project_name = _optional_string(job.extra.get("projectName"))
    if not project_id:
        return None

    postings = _netease_job_postings(project_id, timeout=timeout)
    candidates = [_netease_candidate(item, project_name) for item in postings]
    ranked = _rank_candidates(job.title, candidates, project_hint=project_name, location_hint=_location_hint(job))

    best = None
    if position_id:
        best = next((candidate for candidate in ranked if str(candidate.get("job_id")) == position_id), None)
    if best is None and ranked:
        best = ranked[0]
    if best is None or best["score"] < 0.7:
        return None

    raw = best.get("raw") if isinstance(best.get("raw"), dict) else {}
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="matched_exact" if position_id and str(best.get("job_id")) == position_id else "matched_confident",
        confidence=float(best["score"]),
        matched_title=best["title"],
        job_id=str(best["job_id"]),
        job_url=f"https://campus.163.com/app/job/position?id={project_id}",
        location=best.get("location"),
        department=_optional_string(job.extra.get("applyDept")),
        project=project_name or best.get("project"),
        responsibilities=_optional_string(raw.get("positionDescription")),
        requirements=_optional_string(raw.get("positionRequirement")),
        evidence=[
            f"来自个人投递抓包：positionId={position_id or '无'}",
            f"岗位池项目：projectId={project_id}",
            "来源：campus.163.com /api/campuspc/position/getJobList",
        ],
        candidates=_public_candidates(ranked[:5]),
        raw={
            "id": raw.get("id"),
            "positionName": raw.get("positionName"),
            "projectId": raw.get("projectId"),
            "positionTypeName": raw.get("positionTypeName"),
            "workPlaceName": raw.get("workPlaceName"),
            "interviewCityName": raw.get("interviewCityName"),
            "positionDescription": raw.get("positionDescription"),
            "positionRequirement": raw.get("positionRequirement"),
        },
    )


def _netease_job_postings(project_id: str, *, timeout: int) -> list[dict[str, Any]]:
    postings: list[dict[str, Any]] = []
    page = 1
    pages = 1
    while page <= pages:
        url = (
            "https://campus.163.com/api/campuspc/position/getJobList"
            f"?pageSize=50&currentPage={page}&projectId={urllib.parse.quote(project_id)}"
        )
        data = _json_request(
            url,
            headers=_netease_headers(project_id),
            timeout=timeout,
            timestamp=True,
        )
        payload = data.get("data") if isinstance(data.get("data"), dict) else {}
        items = payload.get("list") if isinstance(payload.get("list"), list) else []
        postings.extend(item for item in items if isinstance(item, dict))
        pages = int(payload.get("pages") or page)
        page += 1
    return postings


def _netease_headers(project_id: str) -> dict[str, str]:
    return {
        "accept": "application/json, text/plain, */*",
        "referer": f"https://campus.163.com/app/job/position?id={project_id}",
        "user-agent": "Mozilla/5.0",
    }


def _netease_candidate(item: dict[str, Any], project_name: str | None) -> dict[str, Any]:
    job_id = str(item.get("id") or "")
    return {
        "job_id": job_id,
        "title": _optional_string(item.get("positionName")) or "",
        "project": project_name or _optional_string(item.get("projectName")),
        "location": _optional_string(item.get("workPlaceName")),
        "department": _optional_string(item.get("positionTypeName")),
        "url": f"https://campus.163.com/app/job/position?id={item.get('projectId')}" if item.get("projectId") else None,
        "raw": item,
    }


def _netease_capture_match(job: AppliedJob) -> JDMatch | None:
    if not job.extra:
        return None
    position_id = _optional_string(job.extra.get("positionId"))
    project_id = _optional_string(job.extra.get("projectId"))
    if not position_id:
        return None
    matched_title = _optional_string(job.extra.get("applyPosition")) or job.title
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="matched_application_only",
        confidence=0.82,
        matched_title=matched_title,
        job_id=position_id,
        location=_optional_string(job.extra.get("workPlaceName")),
        department=_optional_string(job.extra.get("applyDept")),
        project=_optional_string(job.extra.get("projectName")),
        evidence=[
            f"来自个人投递抓包：positionId={position_id}",
            f"项目 ID：{project_id or '无'}",
            "当前抓包没有包含岗位详情/JD 接口；已确认投递记录，尚未补全 JD 正文",
        ],
        candidates=[
            {
                "job_id": position_id,
                "title": matched_title,
                "project": _optional_string(job.extra.get("projectName")),
                "location": _optional_string(job.extra.get("workPlaceName")),
                "department": _optional_string(job.extra.get("applyDept")),
                "score": 0.82,
            }
        ],
        raw={
            "id": job.extra.get("id"),
            "positionId": job.extra.get("positionId"),
            "projectId": job.extra.get("projectId"),
            "projectName": job.extra.get("projectName"),
            "applyTime": job.extra.get("applyTime"),
            "applyStatusValue": job.extra.get("applyStatusValue"),
            "workPlaceName": job.extra.get("workPlaceName"),
            "applyDept": job.extra.get("applyDept"),
        },
    )



def netease_applications_from_capture(capture: dict[str, Any]) -> list[RawApplication]:
    response = _find_capture_response(capture, "/api/campuspc/apply/find")
    data = response.get("data") if isinstance(response, dict) else None
    if not isinstance(data, dict):
        return []

    applications: list[RawApplication] = []
    source_url = str(capture.get("pageUrl") or "")
    for value in data.values():
        if not isinstance(value, list):
            continue
        for item in value:
            if not isinstance(item, dict):
                continue
            title = _optional_string(item.get("applyPosition"))
            if not title:
                continue
            applications.append(
                RawApplication(
                    company="netease",
                    job_title=title,
                    raw_status=_optional_string(item.get("applyStatusValue")) or "UNKNOWN",
                    source_id=_optional_string(item.get("id")),
                    source_url=source_url,
                    extra=item,
                )
            )
    return applications


def _find_capture_response(capture: dict[str, Any], url_part: str) -> dict[str, Any] | None:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return None
    for item in requests:
        if not isinstance(item, dict):
            continue
        if url_part in str(item.get("url") or "") and isinstance(item.get("responseJson"), dict):
            return item["responseJson"]
    return None


