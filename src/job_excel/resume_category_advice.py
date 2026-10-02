from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from job_excel.jd_categories import JdCategory, read_jd_categories
from job_excel.resume_jd import JobDigest, digest_for_llm, find_job_digest, read_job_digests
from job_excel.resume_llm import complete_json
from job_excel.resume_parse import parse_resume_text
from job_excel.resume_prompts import CATEGORY_ADVICE_SYSTEM_PROMPT, CATEGORY_ADVICE_USER_PROMPT


AdviceLlm = Callable[[dict[str, object], list[dict[str, object]], dict[str, object]], dict[str, object]]


def generate_category_advice(
    *,
    category_id: str,
    resume_text: str,
    jd_matches_path: Path,
    categories_path: Path,
    llm_config_path: Path | None = None,
    llm: AdviceLlm | None = None,
) -> dict[str, object]:
    categories = read_jd_categories(categories_path)
    category = next((item for item in categories if item.id == category_id), None)
    if category is None:
        raise ValueError("岗位分类不存在，请先刷新岗位分类。")
    jobs = read_job_digests(jd_matches_path)
    category_jobs = _jobs_for_category(category, jobs)
    if not category_jobs:
        raise ValueError("该分类下没有可分析的 JD。")
    parsed_resume = parse_resume_text(resume_text)
    category_data = category.to_dict()
    job_data = [digest_for_llm(job, max_chars=1400) for job in category_jobs]
    resume_data = parsed_resume.to_dict()
    raw_advice = llm(category_data, job_data, resume_data) if llm else _generate_with_llm(
        category_data,
        job_data,
        resume_data,
        llm_config_path=llm_config_path,
    )
    return {
        "parsed_resume": resume_data,
        "advice": normalize_category_advice(raw_advice, category, category_jobs),
    }


def normalize_category_advice(
    data: dict[str, object],
    category: JdCategory,
    jobs: list[JobDigest],
) -> dict[str, object]:
    decision = _dict(data.get("delivery_decision"))
    decision_code = _text(decision.get("decision"))
    if decision_code not in {"recommend_apply", "revise_first"}:
        decision_code = "revise_first"
    label = _text(decision.get("label")) or ("推荐投递" if decision_code == "recommend_apply" else "建议修改")

    version = _dict(data.get("resume_version"))
    known_job_keys = {job.job_key for job in jobs}
    return {
        "delivery_decision": {
            "decision": decision_code,
            "label": label,
            "reason": _text(decision.get("reason")),
        },
        "resume_version": {
            "suggested_name": _text(version.get("suggested_name")) or f"{category.label}简历",
            "positioning": _text(version.get("positioning")),
            "reason": _text(version.get("reason")),
        },
        "category_focus": _list_of_dicts(data.get("category_focus"), ["focus", "evidence_from_jds"]),
        "highlight_first": _list_of_dicts(data.get("highlight_first"), ["resume_section", "resume_evidence", "reason"]),
        "deemphasize": _list_of_dicts(data.get("deemphasize"), ["resume_section", "reason"]),
        "rewrite_targets": _list_of_dicts(data.get("rewrite_targets"), ["source_section", "original", "suggested", "why", "risk"]),
        "jd_specific_notes": [
            item
            for item in _list_of_dicts(data.get("jd_specific_notes"), ["job_key", "note"])
            if not item["job_key"] or item["job_key"] in known_job_keys
        ],
    }


def _generate_with_llm(
    category_data: dict[str, object],
    job_data: list[dict[str, object]],
    resume_data: dict[str, object],
    *,
    llm_config_path: Path | None,
) -> dict[str, object]:
    return complete_json(
        system_prompt=CATEGORY_ADVICE_SYSTEM_PROMPT,
        user_prompt=CATEGORY_ADVICE_USER_PROMPT.format(
            category_json=json.dumps(category_data, ensure_ascii=False, indent=2),
            jobs_json=json.dumps(job_data, ensure_ascii=False, indent=2),
            resume_json=json.dumps(resume_data, ensure_ascii=False, indent=2),
        ),
        config_path=llm_config_path,
    )


def _jobs_for_category(category: JdCategory, jobs: list[JobDigest]) -> list[JobDigest]:
    result: list[JobDigest] = []
    for key in category.job_keys:
        job = find_job_digest(jobs, key)
        if job:
            result.append(job)
    return result


def _list_of_dicts(value: object, fields: list[str]) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    result: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        result.append({field: _text(item.get(field)) for field in fields})
    return result


def _dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()
