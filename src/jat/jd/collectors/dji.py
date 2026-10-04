from __future__ import annotations

from jat.jd.common import (
    _get_path,
    _html_to_text,
    _location_hint,
    _locations_text,
    _moka_candidate,
    _optional_string,
)
from jat.jd.http_client import _moka_init, _moka_post
from jat.jd.matching import (
    _ambiguous_match,
    _moka_custom_field,
    _no_match,
    _public_candidates,
    _rank_candidates,
)
from jat.jd.models import AppliedJob, JDMatch

def collect_dji(job: AppliedJob, *, timeout: int) -> JDMatch:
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



