from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Callable

from jat.jd.categories import JdCategory, read_jd_categories
from jat.resume.jd_match import match_job_digests
from jat.resume.job_digest import JobDigest, digest_for_llm, find_job_digest, read_job_digests
from jat.resume.llm import complete_json, complete_json_stream, ResumeLlmStreamUnsupported
from jat.resume.parse import parse_resume_text
from jat.resume.prompts import CATEGORY_ADVICE_SYSTEM_PROMPT, CATEGORY_ADVICE_USER_PROMPT
from jat.privacy import Anonymization, anonymize_text, anonymize_user_input


AdviceLlm = Callable[[dict[str, object], list[dict[str, object]], dict[str, object]], dict[str, object]]


def generate_category_advice(
    *,
    category_id: str,
    resume_text: str,
    jd_matches_path: Path,
    categories_path: Path,
    llm_config_path: Path | None = None,
    llm: AdviceLlm | None = None,
    custom_skill: str = "",
    on_comment: Callable[[dict[str, object]], None] | None = None,
    thinking_mode: str = "non_thinking",
    privacy_purpose: str = "resume",
) -> dict[str, object]:
    categories = read_jd_categories(categories_path)
    category = next((item for item in categories if item.id == category_id), None)
    if category is None and category_id == "none" and not categories:
        category = JdCategory(id="none", label="无", summary="没有提供目标岗位或 JD；请仅根据简历内容给出通用建议。")
    if category is None:
        raise ValueError("岗位分类不存在，请先刷新岗位分类。")
    jobs = read_job_digests(jd_matches_path)
    category_jobs = _jobs_for_category(category, jobs)
    if not category_jobs and category_id != "none":
        raise ValueError("该分类下没有可分析的 JD。")
    parsed_resume = parse_resume_text(resume_text)
    category_data = category.to_dict()
    job_data = [digest_for_llm(job, max_chars=1400) for job in category_jobs]
    resume_data = parsed_resume.to_dict()
    resume_sections = build_resume_sections(resume_data)
    # Parsed identity and quasi-identifiers are gathered locally, then all resume
    # content is anonymized before prompt construction. The map lives only here.
    known_values: list[str] = []
    def collect(value: object, key: str = "") -> None:
        if isinstance(value, dict):
            for child_key, child in value.items(): collect(child, str(child_key))
        elif isinstance(value, list):
            for child in value: collect(child, key)
        elif isinstance(value, str) and key in (
            {"name", "wechat", "phone", "birth_date", "emails"}
            if privacy_purpose == "resume_agent"
            else {"name", "company", "school", "project", "project_name", "location", "wechat", "phone", "birth_date", "emails"}
        ):
            known_values.extend(part.strip() for part in re.split(r"[,，;；]", value) if len(part.strip()) >= 2)
    collect(resume_data)
    detected_identifiers = anonymize_user_input(resume_text, purpose=privacy_purpose)
    known_values.extend(original for _token, original in detected_identifiers.replacements)
    if privacy_purpose != "resume_agent":
        for job in category_jobs:
            known_values.extend(value for value in (job.company, job.job_title, job.location, job.department, job.project) if value and len(value.strip()) >= 2)
    context_data = json.dumps({"category": category_data, "jobs": job_data}, ensure_ascii=False)
    boundary = "\n<<<JAT_LOCAL_PRIVACY_BOUNDARY_7F42>>>\n"
    combined = anonymize_text(resume_text + boundary + context_data, known_values=known_values, purpose=privacy_purpose)
    safe_resume, safe_context = combined.text.split(boundary, 1)
    anonymized_resume = Anonymization(safe_resume, combined.replacements)
    safe_context_data = json.loads(safe_context)
    category_data = safe_context_data["category"]
    job_data = safe_context_data["jobs"]
    anonymized_data = _anonymize_value(resume_data, anonymized_resume)
    anonymized_sections = build_resume_sections(anonymized_data)
    streamed_count = 0
    def validated_comment(item: dict[str, object]) -> None:
        nonlocal streamed_count
        restored = _restore_value(item, anonymized_resume)
        normalized = _normalize_comments([restored], {s["anchor_id"] for s in resume_sections},
            {s["anchor_id"]: s for s in resume_sections}, resume_text)
        if on_comment and normalized:
            streamed_count += 1
            normalized[0]["id"] = f"c{streamed_count}"
            on_comment(normalized[0])

    raw_advice = llm(category_data, job_data, resume_data) if llm else _generate_with_llm(
        category_data,
        job_data,
        anonymized_sections,
        resume_markdown=anonymized_resume.text,
        llm_config_path=llm_config_path,
        custom_skill=str(_anonymize_value(custom_skill, anonymized_resume)),
        on_comment=validated_comment if on_comment else None,
        thinking_mode=thinking_mode,
        jd_keyword_evidence=keyword_evidence_for_llm(category_jobs, resume_text),
        privacy_purpose=privacy_purpose,
    )
    raw_advice = _restore_value(raw_advice, anonymized_resume)
    return {
        "parsed_resume": resume_data,
        "advice": {
            **normalize_category_advice(raw_advice, category, category_jobs, resume_sections, resume_markdown=resume_text),
            "source_markdown": resume_text,
        },
    }


def keyword_evidence_for_llm(jobs: list[JobDigest], resume_text: str, *, max_terms: int = 30) -> dict[str, object]:
    """Deterministic keyword coverage the model gets as verified facts, not guesses.

    Kept compact: only the terms themselves, not per-term weights — the model needs
    what is missing and what is covered, not the ranking arithmetic.
    """
    if not jobs:
        return {"total_terms": 0, "matched_count": 0, "matched_terms": [], "missing_terms": []}
    report = match_job_digests(jobs, resume_text, max_terms=max_terms)
    return {
        "total_terms": report.total_terms,
        "matched_count": report.matched_count,
        "matched_terms": report.matched_terms,
        "missing_terms": report.missing_terms,
    }


def _anonymize_value(value: object, anonymization: object) -> object:
    if isinstance(value, dict):
        return {key: _anonymize_value(child, anonymization) for key, child in value.items()}
    if isinstance(value, list):
        return [_anonymize_value(child, anonymization) for child in value]
    if isinstance(value, str):
        result = value
        for token, original in anonymization.replacements:
            result = result.replace(original, token)
        return result
    return value


def _restore_value(value: object, anonymization: object) -> object:
    if isinstance(value, dict):
        return {key: _restore_value(child, anonymization) for key, child in value.items()}
    if isinstance(value, list):
        return [_restore_value(child, anonymization) for child in value]
    if isinstance(value, str):
        return anonymization.restore(value)
    return value


def normalize_category_advice(
    data: dict[str, object],
    category: JdCategory,
    jobs: list[JobDigest],
    resume_sections: list[dict[str, str]],
    *,
    resume_markdown: str = "",
) -> dict[str, object]:
    decision = _dict(data.get("delivery_decision"))
    decision_code = _text(decision.get("decision"))
    if decision_code not in {"recommend_apply", "revise_first"}:
        decision_code = "revise_first"
    label = _text(decision.get("label")) or ("推荐投递" if decision_code == "recommend_apply" else "建议修改")

    version = _dict(data.get("resume_version"))
    known_anchor_ids = {section["anchor_id"] for section in resume_sections}
    resume_sections_by_id = {section["anchor_id"]: section for section in resume_sections}
    if "comments" not in data:
        raise ValueError("大模型未返回批注列表，无法显示定位和高亮；请重新分析。")
    raw_comments = data.get("comments")
    if not isinstance(raw_comments, list):
        raise ValueError("大模型返回的提案格式无效，请重新分析。")
    comments = _normalize_comments(raw_comments, known_anchor_ids, resume_sections_by_id, resume_markdown)
    discarded_comment_count = len(raw_comments) - len(comments)
    comment_counts = _comment_counts(comments)
    return {
        "review_summary": _limit(_text(data.get("review_summary")), 240),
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
        "discarded_comment_count": discarded_comment_count,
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

    for other_index, other in enumerate(_list(resume_data.get("other_sections")), start=1):
        if isinstance(other, dict) and _text(other.get("raw_text")):
            sections.append({
                "anchor_id": f"other:{other_index}", "kind": "other",
                "title": _text(other.get("title")) or f"其他经历 {other_index}",
                "subtitle": "", "raw_text": _text(other.get("raw_text")),
            })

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
    if not any(section["kind"] != "basic" for section in sections):
        full_text = _text(resume_data.get("full_text"))
        if full_text:
            sections.append(
                {
                    "anchor_id": "other:resume_body",
                    "kind": "other",
                    "title": "简历正文",
                    "subtitle": "未识别到明确章节，按完整正文分析",
                    "raw_text": full_text,
                }
            )
    return sections


def _generate_with_llm(
    category_data: dict[str, object],
    job_data: list[dict[str, object]],
    resume_sections: list[dict[str, str]],
    *,
    llm_config_path: Path | None,
    resume_markdown: str = "",
    custom_skill: str = "",
    on_comment: Callable[[dict[str, object]], None] | None = None,
    thinking_mode: str = "non_thinking",
    jd_keyword_evidence: dict[str, object] | None = None,
    privacy_purpose: str = "resume",
) -> dict[str, object]:
    user_prompt = CATEGORY_ADVICE_USER_PROMPT.format(
            category_json=json.dumps(category_data, ensure_ascii=False, indent=2),
            jobs_json=json.dumps(job_data, ensure_ascii=False, indent=2),
            jd_keyword_evidence_json=json.dumps(
                jd_keyword_evidence or {"total_terms": 0, "matched_count": 0,
                                        "matched_terms": [], "missing_terms": []},
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            # Keep the complete source once. The local section text remains available
            # to validate returned quotes but need not be repeated in the request.
            resume_sections_json=json.dumps(
                [{key: value for key, value in section.items() if key != "raw_text"} for section in resume_sections],
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            resume_markdown_json=json.dumps(resume_markdown, ensure_ascii=False),
            custom_skill_json=json.dumps(custom_skill[:20000], ensure_ascii=False),
        )
    if on_comment:
        try:
            result, _first_ms, _elapsed_ms = complete_json_stream(
                system_prompt=CATEGORY_ADVICE_SYSTEM_PROMPT, user_prompt=user_prompt,
                on_comment=on_comment, config_path=llm_config_path, thinking_mode=thinking_mode,
                privacy_purpose=privacy_purpose)
            return result
        except ResumeLlmStreamUnsupported:
            return complete_json(system_prompt=CATEGORY_ADVICE_SYSTEM_PROMPT, user_prompt=user_prompt,
                config_path=llm_config_path, diagnostic_operation="category_advice", thinking_mode=thinking_mode,
                privacy_purpose=privacy_purpose)
    return complete_json(
        system_prompt=CATEGORY_ADVICE_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        config_path=llm_config_path,
        diagnostic_operation="category_advice",
        thinking_mode=thinking_mode,
        privacy_purpose=privacy_purpose,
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
    resume_markdown: str,
) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    comments: list[dict[str, object]] = []
    for index, item in enumerate(value, start=1):
        try:
            normalized = _normalize_comment(
                item, index, known_anchor_ids, resume_sections_by_id, resume_markdown,
            )
        except (KeyError, ValueError):
            continue
        comments.append(normalized)
    return comments


def _normalize_comment(
    item: object,
    index: int,
    known_anchor_ids: set[str],
    resume_sections_by_id: dict[str, dict[str, str]],
    resume_markdown: str,
) -> dict[str, object]:
        if not isinstance(item, dict):
            raise ValueError("大模型返回的提案格式无效，请重新分析。")
        anchor_id = _text(item.get("anchor_id"))
        if anchor_id not in known_anchor_ids:
            raise ValueError("大模型提案引用了当前简历中不存在的段落，请重新分析。")
        for key in ("target_quote", "type", "priority", "title", "summary", "reason"):
            if key in item and not isinstance(item[key], str):
                raise ValueError("大模型返回的提案字段格式无效，请重新分析。")
        if "rewrite" in item and not isinstance(item["rewrite"], dict):
            raise ValueError("大模型返回的改写字段格式无效，请重新分析。")
        if "details" in item and not isinstance(item["details"], dict):
            raise ValueError("大模型返回的依据字段格式无效，请重新分析。")
        for key in ("actions", "missing_evidence", "interview_questions"):
            if key in item and (not isinstance(item[key], list) or any(not isinstance(value, str) for value in item[key])):
                raise ValueError("大模型返回的提案列表格式无效，请重新分析。")
        details = _dict(item.get("details"))
        for key in ("jd_evidence", "resume_evidence"):
            if key in details and (not isinstance(details[key], list) or any(not isinstance(value, str) for value in details[key])):
                raise ValueError("大模型返回的依据列表格式无效，请重新分析。")
        comment_type = _text(item.get("type"))
        if comment_type and comment_type not in {"edit", "confirm", "strategy"}:
            raise ValueError("大模型返回的提案类型无效，请重新分析。")
        comment_type = comment_type or "edit"
        priority = _text(item.get("priority"))
        if priority and priority not in {"must", "should", "optional"}:
            raise ValueError("大模型返回的提案优先级无效，请重新分析。")
        priority = priority or "should"
        rewrite = _dict(item.get("rewrite"))
        for key in ("original", "suggested"):
            if key in rewrite and not isinstance(rewrite[key], str):
                raise ValueError("大模型返回的改写文本格式无效，请重新分析。")
        target_quote = _text(item.get("target_quote"))
        section_text = resume_sections_by_id[anchor_id]["raw_text"]
        original = _text(rewrite.get("original"))
        suggested = _text(rewrite.get("suggested"))
        section_original = _resolve_source_quote(original, section_text) if original else ""
        resume_original = _resolve_source_quote(section_original or original, resume_markdown) if resume_markdown else section_original
        if target_quote:
            section_quote = _resolve_source_quote(target_quote, section_text)
            resume_quote = _resolve_source_quote(section_quote or target_quote, resume_markdown) if resume_markdown else section_quote
            if not section_quote or not resume_quote:
                resume_quote = resume_original
            if not resume_quote:
                raise ValueError("大模型提案中的定位原文与当前简历不符，请重新分析。")
            target_quote = resume_quote
        if suggested:
            if not original or not section_original or not resume_original:
                raise ValueError("大模型改写提案中的原文与当前简历不符，请重新分析。")
            original = resume_original
        if not target_quote and original:
            target_quote = original
        if not target_quote:
            raise ValueError("大模型提案缺少可定位的简历原文，请重新分析。")
        return {
            "id": f"c{index}",
            "anchor_id": anchor_id,
            "target_quote": target_quote,
            "type": comment_type,
            "priority": priority,
            "title": _limit(_strip_leading_number(_text(item.get("title"))), 16),
            "summary": _limit(_text(item.get("summary")), 60),
            "reason": _limit(_text(item.get("reason")) or _text(item.get("summary")), 160),
            "actions": [_limit(text, 30) for text in _string_list(item.get("actions"))[:4]],
            "rewrite": {
                "original": original,
                "suggested": _text(rewrite.get("suggested")),
            },
            "details": {
                "jd_evidence": [_limit(text, 60) for text in _string_list(details.get("jd_evidence"))[:2]],
                "resume_evidence": [_limit(text, 60) for text in _string_list(details.get("resume_evidence"))[:2]],
                "risk": _limit(_text(details.get("risk")), 60),
            },
            "missing_evidence": [_limit(text, 60) for text in _string_list(item.get("missing_evidence"))[:4]],
            "interview_questions": [_limit(text, 60) for text in _string_list(item.get("interview_questions"))[:4]],
            "status": "pending",
        }


def _comment_counts(comments: list[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for comment in comments:
        anchor_id = str(comment.get("anchor_id") or "")
        counts[anchor_id] = counts.get(anchor_id, 0) + 1
    return counts


def _strip_leading_number(value: str) -> str:
    return re.sub(r"^\s*(?:\d+[、)]\s*|\d+[.．]\s+|[一二三四五六七八九十]+[、.．]\s*)", "", value)


def _valid_quote(quote: str, anchor_id: str, resume_sections_by_id: dict[str, dict[str, str]]) -> str:
    if not quote:
        return ""
    raw_text = resume_sections_by_id.get(anchor_id, {}).get("raw_text", "")
    return quote if quote in raw_text else ""


def _quote_belongs_to_section(quote: str, section_text: str) -> bool:
    """Match a literal source quote to a parsed section without requiring parser formatting."""
    normalized_quote = _normalize_quote_for_section(quote)
    normalized_section = _normalize_quote_for_section(section_text)
    return bool(normalized_quote and normalized_quote in normalized_section)


def _resolve_source_quote(quote: str, source: str) -> str:
    """Map a model quote back to exact source text without accepting paraphrases."""
    if not quote or not source:
        return ""
    if quote in source:
        return quote

    normalized_quote, _ = _layout_search_text(quote)
    normalized_source, offsets = _layout_search_text(source)
    if normalized_quote:
        start = normalized_source.find(normalized_quote)
        if start >= 0:
            end = start + len(normalized_quote) - 1
            return source[offsets[start] : offsets[end] + 1].strip()

    # Existing Markdown resumes may omit formatting markers in a model quote.
    return quote if _quote_belongs_to_section(quote, source) else ""


def _layout_search_text(text: str) -> tuple[str, list[int]]:
    punctuation = {
        "：": ":", "，": ",", "。": ".", "；": ";", "！": "!", "？": "?",
        "（": "(", "）": ")", "【": "[", "】": "]", "“": '"', "”": '"',
        "‘": "'", "’": "'", "—": "-", "–": "-", "－": "-", "～": "~",
    }
    normalized: list[str] = []
    offsets: list[int] = []
    for index, character in enumerate(text):
        if character == "\ufeff" or character.isspace() or character == "\u00a0":
            continue
        value = punctuation.get(character, unicodedata.normalize("NFKC", character)).casefold()
        for output_character in value:
            normalized.append(output_character)
            offsets.append(index)
    return "".join(normalized), offsets


def _normalize_quote_for_section(text: str) -> str:
    text = text.replace("\ufeff", "").replace("\u00a0", " ")
    text = re.sub(r"icon:[\w-]+", "", text)
    text = re.sub(r"(?m)^\s*:::\s*(?:start|end)?\s*$", "", text)
    text = re.sub(r"\\([\\`*_{}\[\]()#+.!>|~-])", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"__(.*?)__", r"\1", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", text)
    text = re.sub(r"(?m)^\s*(?:[-•]|\d+[、.]|#+)\s*", "", text)
    text = re.sub(r"[ \t\r\n]+", " ", text)
    text = re.sub(r"\s*[:：]\s*", ":", text)
    return text.replace("：", ":").strip()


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


