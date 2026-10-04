from __future__ import annotations

import re
from typing import Any

from jat.jd.models import AppliedJob, JDMatch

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


