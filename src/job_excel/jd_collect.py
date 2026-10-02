from __future__ import annotations

import argparse
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from job_excel.capture import applications_from_capture, capture_path, load_capture
from job_excel.models import RawApplication


TARGET_COMPANIES = ["tencent", "netease", "kuaishou", "jd", "dji"]
COMPANY_ALIASES = {
    "腾讯": "tencent",
    "网易": "netease",
    "快手": "kuaishou",
    "京东": "jd",
    "大疆": "dji",
    "DJI 大疆": "dji",
}


@dataclass(frozen=True)
class AppliedJob:
    company: str
    company_label: str
    title: str
    raw_status: str | None = None
    source: str = "excel"
    source_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class JDMatch:
    company: str
    company_label: str
    applied_title: str
    status: str
    confidence: float
    matched_title: str | None = None
    job_id: str | None = None
    job_url: str | None = None
    location: str | None = None
    department: str | None = None
    project: str | None = None
    responsibilities: str | None = None
    requirements: str | None = None
    bonus: str | None = None
    description: str | None = None
    evidence: list[str] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


def run_collect_jds_from_args(args: argparse.Namespace) -> None:
    applied_jobs = _load_applied_jobs(
        excel_path=args.excel,
        sheet_name=args.sheet,
        captures_dir=args.captures_dir,
        company_column=args.company_column,
        job_column=args.job_column,
        status_column=args.status_column,
    )
    selected = [job for job in applied_jobs if job.company in TARGET_COMPANIES]
    matches = [collect_match(job, timeout=args.timeout) for job in selected]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.markdown.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps([asdict(match) for match in matches], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    args.markdown.write_text(_render_markdown(matches), encoding="utf-8")

    print(f"Wrote {args.output}")
    print(f"Wrote {args.markdown}")
    for match in matches:
        print(f"{match.company_label}: {match.status} ({match.confidence:.2f}) {match.matched_title or ''}")


def collect_match(job: AppliedJob, *, timeout: int = 30) -> JDMatch:
    try:
        if job.company == "tencent":
            return _collect_tencent(job, timeout=timeout)
        if job.company == "dji":
            return _collect_dji(job, timeout=timeout)
        if job.company == "jd":
            return _collect_jd(job, timeout=timeout)
        if job.company == "netease":
            return _collect_netease(job, timeout=timeout)
        if job.company == "kuaishou":
            return _collect_kuaishou(job, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - experiment report should keep going.
        return _error_match(job, f"{type(exc).__name__}: {exc}")
    return _error_match(job, "unsupported company")


def _collect_tencent(job: AppliedJob, *, timeout: int) -> JDMatch:
    title = job.title
    keyword = _compact_title(title)
    body = {
        "projectIdList": [1, 2, 4, 5, 12, 14, 15, 20, 21],
        "keyword": keyword[:30],
        "bgList": [],
        "workCountryType": 0,
        "workCityList": [],
        "recruitCityList": [],
        "positionFidList": [],
        "pageIndex": 1,
        "pageSize": 20,
    }
    data = _json_request(
        "https://join.qq.com/api/v1/position/searchPosition",
        method="POST",
        payload=body,
        headers=_json_headers("https://join.qq.com/post.html", origin="https://join.qq.com"),
        timeout=timeout,
        timestamp=True,
    )
    items = _get_path(data, "data.positionList") or []
    candidates = [_tencent_candidate(item) for item in items if isinstance(item, dict)]
    project_hint = _optional_string(job.extra.get("recruiProjectTxt"))
    if not project_hint:
        project_hint = _optional_string(_get_path(job.extra, "resumeProfile.recruiProjectTxt"))
    if not project_hint:
        project_hint = "应届毕业生" if "应届" in (job.raw_status or "") else None

    ranked = _rank_candidates(title, candidates, project_hint=project_hint)
    if not ranked:
        return _no_match(job, candidates, ["腾讯公开岗位搜索无候选"])
    best = ranked[0]
    best_project = str(best.get("project") or "")
    project_confirms_best = bool(project_hint and project_hint in best_project)
    if best["score"] < 0.65 or (
        not project_confirms_best and len(ranked) > 1 and ranked[1]["score"] > best["score"] - 0.05
    ):
        return _ambiguous_match(job, ranked, ["腾讯同名岗位较多，缺少足够上下文"])

    post_id = str(best["job_id"])
    detail = _json_request(
        f"https://join.qq.com/api/v1/jobDetails/getJobDetailsByPostId?postId={urllib.parse.quote(post_id)}",
        headers=_json_headers(f"https://join.qq.com/jobdesc.html?postId={post_id}"),
        timeout=timeout,
        timestamp=True,
    )
    departments = _safe_json_request(
        f"https://join.qq.com/api/v1/resume/getBGAndDepartmentListByPostId?postId={urllib.parse.quote(post_id)}",
        headers=_json_headers(f"https://join.qq.com/jobdesc.html?postId={post_id}"),
        timeout=timeout,
        timestamp=True,
    )
    payload = detail.get("data") if isinstance(detail.get("data"), dict) else {}
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=title,
        status="matched_confident",
        confidence=float(best["score"]),
        matched_title=_optional_string(payload.get("title")) or best["title"],
        job_id=post_id,
        job_url=f"https://join.qq.com/jobdesc.html?postId={post_id}",
        location=", ".join(_string_list(payload.get("workCityList"))) or best.get("location"),
        project=_optional_string(payload.get("projectName")) or best.get("project"),
        responsibilities=_optional_string(payload.get("desc")),
        requirements=_optional_string(payload.get("request")),
        bonus=_optional_string(payload.get("graduateBonus")),
        evidence=[
            f"标题匹配：{title}",
            f"招聘项目匹配：{project_hint or best.get('project') or '无'}",
            "来源：join.qq.com /position/searchPosition + /jobDetails/getJobDetailsByPostId",
        ],
        candidates=_public_candidates(ranked[:5]),
        raw={"detail": payload, "departments": departments.get("data")},
    )


def _collect_dji(job: AppliedJob, *, timeout: int) -> JDMatch:
    init = _moka_init("https://app.mokahr.com/campus-recruitment/dji/143359", timeout=timeout)
    query = {
        "orgId": "dji",
        "siteId": "143359",
        "hireMode": 2,
        "limit": 20,
        "offset": 0,
        "keyword": job.title,
        "locale": "zh-CN",
    }
    listing = _moka_post("/api/outer/ats-apply/website/jobs/v2", query, init, timeout=timeout)
    jobs = _get_path(listing, "data.jobs") or []
    candidates = [_moka_candidate(item) for item in jobs if isinstance(item, dict)]
    ranked = _rank_candidates(job.title, candidates, location_hint=_location_hint(job))
    if not ranked:
        return _no_match(job, candidates, ["Moka 岗位列表无候选"])
    best = ranked[0]
    if best["score"] < 0.7 or (len(ranked) > 1 and ranked[1]["score"] >= best["score"] - 0.05):
        return _ambiguous_match(job, ranked, ["Moka 返回多个相近候选"])

    detail = _moka_post(
        "/api/outer/ats-apply/website/job",
        {
            "orgId": "dji",
            "siteId": "143359",
            "hireMode": 2,
            "jobId": best["job_id"],
            "locale": "zh-CN",
        },
        init,
        timeout=timeout,
    )
    payload = detail.get("data") if isinstance(detail.get("data"), dict) else {}
    custom = payload.get("customFields") if isinstance(payload.get("customFields"), dict) else {}
    responsibilities = _moka_custom_field(custom, "职位职责")
    requirements = _moka_custom_field(custom, "职位要求")
    description_html = _optional_string(payload.get("jobDescription"))
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="matched_exact",
        confidence=float(best["score"]),
        matched_title=_optional_string(payload.get("title")) or best["title"],
        job_id=str(best["job_id"]),
        job_url=f"https://app.mokahr.com/campus-recruitment/dji/143359#/job/{best['job_id']}",
        location=_locations_text(payload.get("locations")) or best.get("location"),
        department=_optional_string(_get_path(payload, "department.name")),
        project=_optional_string(_get_path(payload, "projectFolder.name")),
        responsibilities=responsibilities,
        requirements=requirements,
        description=_html_to_text(description_html),
        evidence=[
            "标题完全匹配",
            f"城市匹配：{_location_hint(job) or best.get('location') or '无'}",
            "来源：Moka jobs/v2 + website/job",
        ],
        candidates=_public_candidates(ranked[:5]),
        raw=payload,
    )


def _collect_jd(job: AppliedJob, *, timeout: int) -> JDMatch:
    project_id = 56
    plan_name = "JDS-新星计划"
    if "JDS" not in json.dumps(job.extra, ensure_ascii=False):
        evidence_hint = "投递抓包含 2027 JDS；映射到 JDS-新星计划 planId=56"
    else:
        evidence_hint = "2027 JDS -> JDS-新星计划 planId=56"
    payload = {
        "pageSize": 100,
        "pageIndex": 0,
        "parameter": {
            "positionName": "",
            "planIdList": [project_id],
            "jobDirectionCodeList": [],
            "workCityCodeList": [],
            "positionDeptList": [],
            "publishIdList": [],
        },
    }
    data = _json_request(
        "https://campus.jd.com/api/wx/position/page?type=present",
        method="POST",
        payload=payload,
        headers=_json_headers(
            "https://campus.jd.com/api/wx/position/index?type=present#/",
            origin="https://campus.jd.com",
        )
        | {"x-requested-with": "XMLHttpRequest"},
        timeout=timeout,
    )
    items = _get_path(data, "body.items") or []
    candidates = [_jd_candidate(item, plan_name) for item in items if isinstance(item, dict)]
    ranked = _rank_candidates(job.title, candidates, project_hint=plan_name)
    if not ranked:
        return _no_match(job, candidates, ["京东 JDS 岗位列表无候选"])
    best = ranked[0]
    if best["score"] < 0.7:
        return _ambiguous_match(job, ranked, ["京东候选标题匹配度不足"])
    raw = best.get("raw") if isinstance(best.get("raw"), dict) else {}
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="matched_confident",
        confidence=float(best["score"]),
        matched_title=best["title"],
        job_id=str(best["job_id"]),
        job_url=f"https://campus.jd.com/api/wx/position/index?type=present#/details?type=present&id={best['job_id']}",
        location=best.get("location"),
        department=best.get("department"),
        project=plan_name,
        responsibilities=_optional_string(raw.get("workContent")),
        requirements=_optional_string(raw.get("qualification")),
        evidence=[
            evidence_hint,
            "标题完全匹配",
            "来源：campus.jd.com /api/wx/position/page?type=present",
        ],
        candidates=_public_candidates(ranked[:5]),
        raw=_trim_requirement_list(raw),
    )


def _collect_netease(job: AppliedJob, *, timeout: int) -> JDMatch:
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


def _collect_kuaishou(job: AppliedJob, *, timeout: int) -> JDMatch:
    exact_match = _kuaishou_exact_match(job, timeout=timeout)
    if exact_match is not None:
        return exact_match

    capture_match = _kuaishou_capture_match(job)
    if capture_match is not None:
        return capture_match

    body = {"keyword": job.title, "pageNum": 1, "pageSize": 20}
    errors: list[str] = []
    for url in [
        "https://campus.kuaishou.cn/recruit/campus/e/api/v1/positions/simple",
        "https://campus.kuaishou.cn/recruit/campus/e/api/v1/positions/find",
    ]:
        data = _safe_json_request(
            url,
            method="POST",
            payload=body,
            headers=_json_headers(
                "https://campus.kuaishou.cn/recruit/campus/e/#/campus/jobs",
                origin="https://campus.kuaishou.cn",
            ),
            timeout=timeout,
        )
        if "error" in data:
            errors.append(f"{url}: {data['error']}")
            continue
        candidates = _extract_generic_candidates(data)
        ranked = _rank_candidates(job.title, candidates)
        if ranked:
            return _ambiguous_match(job, ranked, ["快手接口返回候选，但 provider 尚未完成详情字段映射"])
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="not_found",
        confidence=0.0,
        evidence=["快手公开岗位接口当前返回 401；需要快手页面抓包中的 token/header 或职位详情页 URL"],
        errors=errors or ["快手接口无候选"],
    )


def _kuaishou_exact_match(job: AppliedJob, *, timeout: int) -> JDMatch | None:
    project_code = _optional_string(job.extra.get("recruitSubProjectCode"))
    apply_position_id = _optional_string(job.extra.get("applyPositionId"))
    virtual_position_id = _optional_string(job.extra.get("virtualPositionId"))
    if not project_code:
        return None

    postings = _kuaishou_job_postings(project_code, timeout=timeout)
    candidates = [_kuaishou_candidate(item, project_code) for item in postings]
    ranked = _rank_candidates(job.title, candidates, project_hint=project_code, location_hint=_location_hint(job))

    best = None
    if virtual_position_id:
        best = next((candidate for candidate in ranked if str(candidate.get("job_id")) == virtual_position_id), None)
    if best is None and ranked:
        best = ranked[0]
    if best is None or best["score"] < 0.7:
        return None

    raw = best.get("raw") if isinstance(best.get("raw"), dict) else {}
    nature = _optional_string(raw.get("positionNatureCode")) or _optional_string(job.extra.get("positionNatureCode"))
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="matched_exact" if virtual_position_id and str(best.get("job_id")) == virtual_position_id else "matched_confident",
        confidence=float(best["score"]),
        matched_title=best["title"],
        job_id=str(best["job_id"]),
        job_url=f"https://campus.kuaishou.cn/recruit/campus/e/#/campus/jobs?recruitSubProjectCodes={project_code}",
        location=best.get("location"),
        project=_kuaishou_project_text(nature, project_code),
        responsibilities=_optional_string(raw.get("description")),
        requirements=_optional_string(raw.get("positionDemand")),
        evidence=[
            f"来自个人投递抓包：applyPositionId={apply_position_id or '无'}",
            f"公开岗位池匹配：virtualPositionId={virtual_position_id or best.get('job_id') or '无'}",
            "来源：campus.kuaishou.cn /api/v1/open/positions/simple",
        ],
        candidates=_public_candidates(ranked[:5]),
        raw={
            "id": raw.get("id"),
            "name": raw.get("name"),
            "recruitSubProjectCode": raw.get("recruitSubProjectCode"),
            "positionNatureCode": raw.get("positionNatureCode"),
            "positionCategoryCode": raw.get("positionCategoryCode"),
            "description": raw.get("description"),
            "positionDemand": raw.get("positionDemand"),
            "workLocationDicts": raw.get("workLocationDicts"),
        },
    )


def _kuaishou_job_postings(project_code: str, *, timeout: int) -> list[dict[str, Any]]:
    postings: list[dict[str, Any]] = []
    page = 1
    page_size = 100
    total = page_size
    while len(postings) < total:
        data = _json_request(
            "https://campus.kuaishou.cn/recruit/campus/e/api/v1/open/positions/simple",
            method="POST",
            payload={
                "recruitSubProjectCodes": [project_code],
                "pageSize": page_size,
                "pageNum": page,
            },
            headers=_kuaishou_open_headers(),
            timeout=timeout,
        )
        result = data.get("result") if isinstance(data.get("result"), dict) else {}
        items = result.get("list") if isinstance(result.get("list"), list) else []
        postings.extend(item for item in items if isinstance(item, dict))
        total = int(result.get("total") or len(postings))
        if not items:
            break
        page += 1
    return postings


def _kuaishou_open_headers() -> dict[str, str]:
    return {
        "accept": "application/json, text/plain, */*",
        "content-type": "application/json",
        "referer": "https://campus.kuaishou.cn/recruit/campus/e/",
        "user-agent": "Mozilla/5.0",
    }


def _kuaishou_candidate(item: dict[str, Any], project_code: str) -> dict[str, Any]:
    job_id = str(item.get("id") or "")
    return {
        "job_id": job_id,
        "title": _optional_string(item.get("name")) or "",
        "project": project_code,
        "location": _kuaishou_locations_text(item.get("workLocationDicts")),
        "department": _optional_string(item.get("positionCategoryCode")),
        "url": f"https://campus.kuaishou.cn/recruit/campus/e/#/campus/jobs?recruitSubProjectCodes={project_code}",
        "raw": item,
    }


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


def _kuaishou_capture_match(job: AppliedJob) -> JDMatch | None:
    if not job.extra:
        return None
    apply_position_id = _optional_string(job.extra.get("applyPositionId"))
    virtual_position_id = _optional_string(job.extra.get("virtualPositionId"))
    if not apply_position_id and not virtual_position_id:
        return None
    matched_title = _optional_string(job.extra.get("applyPositionName")) or job.title
    nature = _optional_string(job.extra.get("positionNatureCode"))
    project_code = _optional_string(job.extra.get("recruitSubProjectCode"))
    location = _kuaishou_intention_location(job.extra.get("intentionLocation"))
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="matched_application_only",
        confidence=0.82,
        matched_title=matched_title,
        job_id=apply_position_id or virtual_position_id,
        location=location,
        project=_kuaishou_project_text(nature, project_code),
        evidence=[
            f"来自个人投递抓包：applyPositionId={apply_position_id or '无'}",
            f"virtualPositionId={virtual_position_id or '无'}",
            "当前抓包没有包含岗位详情/JD 接口；已确认投递记录，尚未补全 JD 正文",
        ],
        candidates=[
            {
                "job_id": apply_position_id or virtual_position_id,
                "position_id": virtual_position_id,
                "title": matched_title,
                "project": _kuaishou_project_text(nature, project_code),
                "location": location,
                "score": 0.82,
            }
        ],
        raw={
            "applyCode": job.extra.get("applyCode"),
            "applyPositionId": job.extra.get("applyPositionId"),
            "virtualPositionId": job.extra.get("virtualPositionId"),
            "positionNatureCode": job.extra.get("positionNatureCode"),
            "recruitSubProjectCode": job.extra.get("recruitSubProjectCode"),
            "createTime": job.extra.get("createTime"),
            "applyStageCode": job.extra.get("applyStageCode"),
            "ifArchive": job.extra.get("ifArchive"),
            "intentionLocation": job.extra.get("intentionLocation"),
        },
    )


def _load_applied_jobs(
    *,
    excel_path: Path,
    sheet_name: str | None,
    captures_dir: Path,
    company_column: str,
    job_column: str,
    status_column: str,
) -> list[AppliedJob]:
    jobs = _load_excel_jobs(excel_path, sheet_name, company_column, job_column, status_column)
    by_company = {job.company: job for job in jobs}
    for company in TARGET_COMPANIES:
        path = capture_path(captures_dir, company)
        if not path.exists():
            continue
        capture = load_capture(path)
        applications = applications_from_capture(
            capture,
            company=company,
            provider=str(capture.get("provider") or "") or None,
        )
        if company == "netease":
            applications = _netease_applications_from_capture(capture) or applications
        if not applications:
            continue
        existing = by_company.get(company)
        app = _best_application_for_existing(applications, existing)
        extra = dict(app.extra)
        if company == "tencent":
            profile = _find_capture_response(capture, "/resume/getResumeProfile")
            if isinstance(profile, dict):
                extra["resumeProfile"] = profile.get("data")
                if isinstance(profile.get("data"), dict):
                    extra["recruiProjectTxt"] = profile["data"].get("recruiProjectTxt")
        by_company[company] = AppliedJob(
            company=company,
            company_label=existing.company_label if existing else company,
            title=app.job_title or (existing.title if existing else ""),
            raw_status=app.raw_status or (existing.raw_status if existing else None),
            source="capture",
            source_id=app.source_id,
            extra=extra,
        )
    return list(by_company.values())


def _load_excel_jobs(
    excel_path: Path,
    sheet_name: str | None,
    company_column: str,
    job_column: str,
    status_column: str,
) -> list[AppliedJob]:
    workbook = load_workbook(excel_path)
    sheet = workbook[sheet_name] if sheet_name else workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return []
    header = {str(value): index for index, value in enumerate(rows[0]) if value}
    jobs: list[AppliedJob] = []
    for row in rows[1:]:
        company_label = _cell(row, header.get(company_column))
        title = _cell(row, header.get(job_column))
        if not company_label or not title:
            continue
        company = COMPANY_ALIASES.get(company_label, company_label.lower())
        jobs.append(
            AppliedJob(
                company=company,
                company_label=company_label,
                title=title,
                raw_status=_cell(row, header.get(status_column)),
            )
        )
    return jobs


def _netease_applications_from_capture(capture: dict[str, Any]) -> list[RawApplication]:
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


def _best_application_for_existing(applications: list[Any], existing: AppliedJob | None) -> Any:
    if not applications:
        raise ValueError("applications must not be empty")
    if existing is None or not existing.title:
        return applications[0]

    ranked = []
    for application in applications:
        title = _optional_string(getattr(application, "job_title", None)) or ""
        ranked.append((_title_score(_normalize_title(existing.title), _normalize_title(title)), application))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked[0][1]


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


def _json_request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int,
    timestamp: bool = False,
) -> dict[str, Any]:
    if timestamp:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}timestamp={int(time.time() * 1000)}"
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method.upper())
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError:
            raise
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(1 + attempt)
                continue
            raise
    raise RuntimeError(last_error)


def _safe_json_request(*args: Any, **kwargs: Any) -> dict[str, Any]:
    try:
        return _json_request(*args, **kwargs)
    except urllib.error.HTTPError as exc:
        return {"error": f"HTTP {exc.code}: {exc.reason}"}
    except urllib.error.URLError as exc:
        return {"error": f"URL error: {exc.reason}"}
    except Exception as exc:  # noqa: BLE001 - probe result.
        return {"error": f"{type(exc).__name__}: {exc}"}


def _json_headers(referer: str, *, origin: str | None = None) -> dict[str, str]:
    headers = {
        "accept": "application/json, text/plain, */*",
        "content-type": "application/json;charset=UTF-8",
        "referer": referer,
        "user-agent": "Mozilla/5.0",
    }
    if origin:
        headers["origin"] = origin
    return headers


def _moka_init(url: str, *, timeout: int) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"user-agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if "dji/143359" in url and "redirect" in str(exc).lower():
            return _dji_moka_fallback_init(url)
        raise
    match = re.search(r'id="init-data"[^>]*value="([\s\S]*?)"', text)
    if not match:
        if "dji/143359" in url:
            return _dji_moka_fallback_init(url)
        raise ValueError("Moka init-data not found")
    data = json.loads(html.unescape(match.group(1)))
    return {"base_url": "https://app.mokahr.com", "init_url": url, "data": data, "aes_iv": data["aesIv"]}


def _dji_moka_fallback_init(url: str) -> dict[str, Any]:
    return {
        "base_url": "https://app.mokahr.com",
        "init_url": url,
        "data": {
            "org": {"id": "dji"},
            "siteId": "143359",
            "mode": "campus",
            "aesIv": "de7c21ed8d6f50fe",
        },
        "aes_iv": "de7c21ed8d6f50fe",
    }


def _moka_post(path: str, payload: dict[str, Any], init: dict[str, Any], *, timeout: int) -> dict[str, Any]:
    response = _json_request(
        init["base_url"] + path,
        method="POST",
        payload=payload,
        headers=_json_headers(init["init_url"], origin=init["base_url"]),
        timeout=timeout,
    )
    if "necromancer" not in response:
        return response
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.padding import PKCS7

    key = str(response["necromancer"]).encode("utf-8")
    iv = str(init["aes_iv"]).encode("utf-8")
    encrypted = response["data"]
    import base64

    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    decryptor = cipher.decryptor()
    padded = decryptor.update(base64.b64decode(encrypted)) + decryptor.finalize()
    unpadder = PKCS7(128).unpadder()
    plaintext = unpadder.update(padded) + unpadder.finalize()
    return json.loads(plaintext.decode("utf-8"))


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


def _rank_candidates(
    title: str,
    candidates: list[dict[str, Any]],
    *,
    project_hint: str | None = None,
    location_hint: str | None = None,
) -> list[dict[str, Any]]:
    ranked: list[dict[str, Any]] = []
    normalized_title = _normalize_title(title)
    for candidate in candidates:
        candidate_title = str(candidate.get("title") or "")
        score = _title_score(normalized_title, _normalize_title(candidate_title))
        if project_hint and project_hint in str(candidate.get("project") or ""):
            score += 0.18
        if location_hint and location_hint in str(candidate.get("location") or ""):
            score += 0.12
        if _normalize_title(candidate_title) == normalized_title:
            score += 0.15
        item = dict(candidate)
        item["score"] = min(1.0, round(score, 4))
        ranked.append(item)
    return sorted(ranked, key=lambda item: item["score"], reverse=True)


def _title_score(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    if left == right:
        return 0.8
    if left in right or right in left:
        return 0.65
    left_terms = set(_title_terms(left))
    right_terms = set(_title_terms(right))
    if not left_terms or not right_terms:
        return 0.0
    return 0.55 * len(left_terms & right_terms) / len(left_terms | right_terms)


def _title_terms(value: str) -> list[str]:
    terms = re.findall(r"[A-Za-z0-9+#]+|[\u4e00-\u9fff]{2,}", value)
    out: list[str] = []
    for term in terms:
        if len(term) > 4 and re.search(r"[\u4e00-\u9fff]", term):
            out.extend([term[index : index + 2] for index in range(len(term) - 1)])
        out.append(term.lower())
    return out


def _normalize_title(value: str) -> str:
    value = value.lower()
    value = re.sub(r"[（(].*?[）)]", "", value)
    value = re.sub(r"\s+", "", value)
    return value.strip()


def _compact_title(value: str) -> str:
    text = re.sub(r"[（(].*?[）)]", "", value)
    text = re.sub(r"[-_｜|].*$", "", text)
    return text.strip() or value


def _extract_generic_candidates(data: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            title = None
            for key in ["title", "name", "positionName", "positionTitle", "jobTitle", "reqName"]:
                if isinstance(value.get(key), str):
                    title = value[key]
                    break
            if title:
                found.append(
                    {
                        "job_id": str(value.get("id") or value.get("reqId") or value.get("postId") or ""),
                        "title": title,
                        "raw": value,
                    }
                )
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(data)
    return found


def _moka_custom_field(fields: dict[str, Any], name: str) -> str | None:
    for value in fields.values():
        if isinstance(value, dict) and value.get("name") == name:
            return _optional_string(value.get("value"))
    return None


def _trim_requirement_list(raw: dict[str, Any]) -> dict[str, Any]:
    trimmed = dict(raw)
    requirements = raw.get("requirementVoList")
    if isinstance(requirements, list):
        trimmed["requirementVoList"] = requirements[:20]
        trimmed["requirementVoList_truncated"] = max(0, len(requirements) - 20)
    return trimmed


def _public_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = [
        "job_id",
        "publish_id",
        "position_id",
        "title",
        "project",
        "location",
        "department",
        "url",
        "score",
    ]
    return [{key: candidate[key] for key in keys if key in candidate and candidate[key] not in (None, "")} for candidate in candidates]


def _no_match(job: AppliedJob, candidates: list[dict[str, Any]], evidence: list[str]) -> JDMatch:
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="not_found",
        confidence=0.0,
        evidence=evidence,
        candidates=_public_candidates(candidates[:10]),
    )


def _ambiguous_match(job: AppliedJob, ranked: list[dict[str, Any]], evidence: list[str]) -> JDMatch:
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="ambiguous",
        confidence=float(ranked[0]["score"]) if ranked else 0.0,
        matched_title=ranked[0].get("title") if ranked else None,
        job_id=str(ranked[0].get("job_id")) if ranked else None,
        evidence=evidence,
        candidates=_public_candidates(ranked[:10]),
    )


def _error_match(job: AppliedJob, error: str) -> JDMatch:
    return JDMatch(
        company=job.company,
        company_label=job.company_label,
        applied_title=job.title,
        status="error",
        confidence=0.0,
        errors=[error],
    )


def _render_markdown(matches: list[JDMatch]) -> str:
    lines = ["# JD 抓取对比", ""]
    lines.append("| 公司 | 投递岗位 | 匹配状态 | 置信度 | 匹配岗位 | 链接 |")
    lines.append("| --- | --- | --- | ---: | --- | --- |")
    for match in matches:
        link = f"[打开]({match.job_url})" if match.job_url else ""
        lines.append(
            f"| {match.company_label} | {match.applied_title} | {match.status} | {match.confidence:.2f} | {match.matched_title or ''} | {link} |"
        )
    for match in matches:
        lines.extend(["", f"## {match.company_label} - {match.applied_title}", ""])
        lines.append(f"- 状态：{match.status}")
        lines.append(f"- 置信度：{match.confidence:.2f}")
        if match.matched_title:
            lines.append(f"- 匹配岗位：{match.matched_title}")
        if match.job_id:
            lines.append(f"- 岗位 ID：{match.job_id}")
        if match.job_url:
            lines.append(f"- 链接：{match.job_url}")
        if match.location:
            lines.append(f"- 地点：{match.location}")
        if match.department:
            lines.append(f"- 部门/BG：{match.department}")
        if match.project:
            lines.append(f"- 项目：{match.project}")
        if match.evidence:
            lines.append("- 证据：")
            lines.extend(f"  - {item}" for item in match.evidence)
        if match.errors:
            lines.append("- 错误/缺口：")
            lines.extend(f"  - {item}" for item in match.errors)
        if match.responsibilities:
            lines.extend(["", "### 职责", "", match.responsibilities])
        if match.requirements:
            lines.extend(["", "### 要求", "", match.requirements])
        if match.bonus:
            lines.extend(["", "### 加分项", "", match.bonus])
        if match.description and not (match.responsibilities or match.requirements):
            lines.extend(["", "### JD 原文", "", match.description])
        if match.candidates:
            lines.extend(["", "### 候选", ""])
            for candidate in match.candidates[:5]:
                lines.append(
                    f"- {candidate.get('title', '')} | score={candidate.get('score', '')} | id={candidate.get('job_id', '')} | {candidate.get('location', '')}"
                )
    lines.append("")
    return "\n".join(lines)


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


def _kuaishou_intention_location(value: Any) -> str | None:
    text = _optional_string(value)
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = text
    mapping = {
        "beijing": "北京",
        "Beijing": "北京",
        "Hangzhou": "杭州",
        "Shanghai": "上海",
        "Shenzhen": "深圳",
        "Guangzhou": "广州",
    }
    if isinstance(parsed, list):
        names = [mapping.get(str(item), str(item)) for item in parsed if item]
        return " / ".join(names) or None
    return mapping.get(str(parsed), str(parsed))


def _kuaishou_locations_text(value: Any) -> str | None:
    if not isinstance(value, list):
        return None
    names = []
    for item in value:
        if isinstance(item, dict) and item.get("name"):
            names.append(str(item["name"]))
    return " / ".join(list(dict.fromkeys(names))) or None


def _kuaishou_project_text(nature: str | None, project_code: str | None) -> str | None:
    if not nature and not project_code:
        return None
    nature_text = {"fulltime": "全职/校招", "intern": "实习"}.get(nature or "", nature or "")
    if project_code:
        return f"{nature_text}（{project_code}）" if nature_text else project_code
    return nature_text or None


def _html_to_text(value: str | None) -> str | None:
    if not value:
        return None
    text = re.sub(r"</p\s*>", "\n", value)
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _cell(row: tuple[Any, ...], index: int | None) -> str | None:
    if index is None or index >= len(row):
        return None
    return _optional_string(row[index])
