from __future__ import annotations

import urllib.parse

from jat.jd.common import (
    _get_path,
    _optional_string,
    _string_list,
    _tencent_candidate,
)
from jat.jd.http_client import _json_headers, _json_request, _safe_json_request
from jat.jd.matching import _ambiguous_match, _compact_title, _no_match, _public_candidates, _rank_candidates
from jat.jd.models import AppliedJob, JDMatch

def collect_tencent(job: AppliedJob, *, timeout: int) -> JDMatch:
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



