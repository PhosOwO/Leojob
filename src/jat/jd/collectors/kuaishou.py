from __future__ import annotations

import json
from typing import Any

from jat.jd.common import (
    _location_hint,
    _optional_string,
)
from jat.jd.http_client import _json_headers, _json_request, _safe_json_request
from jat.jd.matching import (
    _ambiguous_match,
    _extract_generic_candidates,
    _no_match,
    _public_candidates,
    _rank_candidates,
)
from jat.jd.models import AppliedJob, JDMatch

def collect_kuaishou(job: AppliedJob, *, timeout: int) -> JDMatch:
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


