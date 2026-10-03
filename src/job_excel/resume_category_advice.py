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
    resume_sections = build_resume_sections(resume_data)
    raw_advice = llm(category_data, job_data, resume_data) if llm else _generate_with_llm(
        category_data,
        job_data,
        resume_sections,
        llm_config_path=llm_config_path,
    )
    return {
        "parsed_resume": resume_data,
        "advice": normalize_category_advice(raw_advice, category, category_jobs, resume_sections),
    }


def normalize_category_advice(
    data: dict[str, object],
    category: JdCategory,
    jobs: list[JobDigest],
    resume_sections: list[dict[str, str]],
) -> dict[str, object]:
    decision = _dict(data.get("delivery_decision"))
    decision_code = _text(decision.get("decision"))
    if decision_code not in {"recommend_apply", "revise_first"}:
        decision_code = "revise_first"
    label = _text(decision.get("label")) or ("推荐投递" if decision_code == "recommend_apply" else "建议修改")

    version = _dict(data.get("resume_version"))
    known_anchor_ids = {section["anchor_id"] for section in resume_sections}
    resume_sections_by_id = {section["anchor_id"]: section for section in resume_sections}
    comments = _normalize_comments(data.get("comments"), known_anchor_ids, resume_sections_by_id)
    comment_counts = _comment_counts(comments)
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
        "sections": [
            {
                **section,
                "comment_count": comment_counts.get(section["anchor_id"], 0),
            }
            for section in resume_sections
        ],
        "comments": comments,
    }


def build_resume_sections(resume_data: dict[str, object]) -> list[dict[str, str]]:
    sections: list[dict[str, str]] = []
    basic = _dict(resume_data.get("basic_info"))
    if basic:
        sections.append(
            {
                "anchor_id": "basic:info",
                "kind": "basic",
                "title": _text(basic.get("target_role")) or "基本信息",
                "subtitle": _text(basic.get("name")),
                "raw_text": _text(basic.get("raw_text")),
            }
        )

    for exp_index, exp in enumerate(_list(resume_data.get("internships")), start=1):
        if not isinstance(exp, dict):
            continue
        company = _text(exp.get("company")) or f"经历 {exp_index}"
        role = _text(exp.get("role"))
        for project_index, project in enumerate(_list(exp.get("projects")), start=1):
            if not isinstance(project, dict):
                continue
            project_name = _text(project.get("name")) or f"项目 {project_index}"
            sections.append(
                {
                    "anchor_id": f"internship:{exp_index}:project:{project_index}",
                    "kind": "internship_project",
                    "title": f"{company} - {project_name}",
                    "subtitle": role,
                    "raw_text": _text(project.get("raw_text")),
                }
            )
        if not _list(exp.get("projects")):
            sections.append(
                {
                    "anchor_id": f"internship:{exp_index}",
                    "kind": "internship",
                    "title": f"{company}{' - ' + role if role else ''}",
                    "subtitle": _text(exp.get("time_range")),
                    "raw_text": _text(exp.get("raw_text")),
                }
            )

    for project_index, project in enumerate(_list(resume_data.get("projects")), start=1):
        if not isinstance(project, dict):
            continue
        sections.append(
            {
                "anchor_id": f"project:{project_index}",
                "kind": "project",
                "title": _text(project.get("name")) or f"项目 {project_index}",
                "subtitle": "项目经历",
                "raw_text": _text(project.get("raw_text")),
            }
        )

    for edu_index, education in enumerate(_list(resume_data.get("education")), start=1):
        if not isinstance(education, dict):
            continue
        sections.append(
            {
                "anchor_id": f"education:{edu_index}",
                "kind": "education",
                "title": _text(education.get("school")) or f"教育经历 {edu_index}",
                "subtitle": " - ".join(
                    part
                    for part in [_text(education.get("major")), _text(education.get("degree"))]
                    if part
                ),
                "raw_text": _text(education.get("raw_text")),
            }
        )

    skills = _list(resume_data.get("skills"))
    if skills:
        sections.append(
            {
                "anchor_id": "skills",
                "kind": "skills",
                "title": "专业技能",
                "subtitle": "",
                "raw_text": "\n".join(
                    f"{_text(item.get('category'))}：{_text(item.get('text'))}"
                    for item in skills
                    if isinstance(item, dict)
                ),
            }
        )
    return sections


def _generate_with_llm(
    category_data: dict[str, object],
    job_data: list[dict[str, object]],
    resume_sections: list[dict[str, str]],
    *,
    llm_config_path: Path | None,
) -> dict[str, object]:
    return complete_json(
        system_prompt=CATEGORY_ADVICE_SYSTEM_PROMPT,
        user_prompt=CATEGORY_ADVICE_USER_PROMPT.format(
            category_json=json.dumps(category_data, ensure_ascii=False, indent=2),
            jobs_json=json.dumps(job_data, ensure_ascii=False, indent=2),
            resume_sections_json=json.dumps(resume_sections, ensure_ascii=False, indent=2),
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


def _normalize_comments(
    value: object,
    known_anchor_ids: set[str],
    resume_sections_by_id: dict[str, dict[str, str]],
) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    comments: list[dict[str, object]] = []
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            continue
        anchor_id = _text(item.get("anchor_id"))
        if anchor_id not in known_anchor_ids:
            continue
        comment_type = _text(item.get("type"))
        if comment_type not in {"edit", "confirm", "strategy"}:
            comment_type = "edit"
        priority = _text(item.get("priority"))
        if priority not in {"must", "should", "optional"}:
            priority = "should"
        rewrite = _dict(item.get("rewrite"))
        details = _dict(item.get("details"))
        comments.append(
            {
                "id": _text(item.get("id")) or f"c{index}",
                "anchor_id": anchor_id,
                "target_quote": _valid_quote(_text(item.get("target_quote")), anchor_id, resume_sections_by_id),
                "type": comment_type,
                "priority": priority,
                "title": _limit(_text(item.get("title")), 16),
                "summary": _limit(_text(item.get("summary")), 60),
                "actions": [_limit(text, 30) for text in _string_list(item.get("actions"))[:4]],
                "rewrite": {
                    "original": _text(rewrite.get("original")),
                    "suggested": _text(rewrite.get("suggested")),
                },
                "details": {
                    "jd_evidence": _string_list(details.get("jd_evidence"))[:2],
                    "resume_evidence": _string_list(details.get("resume_evidence"))[:2],
                    "risk": _limit(_text(details.get("risk")), 60),
                },
            }
        )
    return comments


def _comment_counts(comments: list[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for comment in comments:
        anchor_id = str(comment.get("anchor_id") or "")
        counts[anchor_id] = counts.get(anchor_id, 0) + 1
    return counts


def _valid_quote(quote: str, anchor_id: str, resume_sections_by_id: dict[str, dict[str, str]]) -> str:
    if not quote:
        return ""
    raw_text = resume_sections_by_id.get(anchor_id, {}).get("raw_text", "")
    return quote if quote in raw_text else ""


def _dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _string_list(value: object) -> list[str]:
    return [_text(item) for item in _list(value) if _text(item)]


def _limit(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "..."


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()
