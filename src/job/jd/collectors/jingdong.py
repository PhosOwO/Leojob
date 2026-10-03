from __future__ import annotations

import json

from job.jd.common import (
    _get_path,
    _jd_candidate,
    _optional_string,
)
from job.jd.http_client import _json_headers, _json_request
from job.jd.matching import (
    _ambiguous_match,
    _no_match,
    _public_candidates,
    _rank_candidates,
    _trim_requirement_list,
)
from job.jd.models import AppliedJob, JDMatch

def collect_jingdong(job: AppliedJob, *, timeout: int) -> JDMatch:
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



