from __future__ import annotations

from jat.resume.prompts import CATEGORY_ADVICE_USER_PROMPT, JD_CATEGORY_USER_PROMPT


def test_prompt_templates_can_be_formatted() -> None:
    category_prompt = JD_CATEGORY_USER_PROMPT.format(category_options_json="[]", jobs_json="[]")
    advice_prompt = CATEGORY_ADVICE_USER_PROMPT.format(
        category_json="{}",
        jobs_json="[]",
        jd_keyword_evidence_json='{"total_terms": 0}',
        resume_sections_json="[]",
        resume_markdown_json='"# Resume"',
        custom_skill_json='""',
    )

    assert "JD 列表" in category_prompt
    assert "简历段落" in advice_prompt
    assert "完整简历 Markdown" in advice_prompt
    assert "JD 关键词覆盖" in advice_prompt


