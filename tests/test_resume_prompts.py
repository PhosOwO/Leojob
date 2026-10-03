from __future__ import annotations

from job_excel.resume_prompts import CATEGORY_ADVICE_USER_PROMPT, JD_CATEGORY_USER_PROMPT


def test_prompt_templates_can_be_formatted() -> None:
    category_prompt = JD_CATEGORY_USER_PROMPT.format(category_options_json="[]", jobs_json="[]")
    advice_prompt = CATEGORY_ADVICE_USER_PROMPT.format(
        category_json="{}",
        jobs_json="[]",
        resume_sections_json="[]",
    )

    assert "JD 列表" in category_prompt
    assert "简历段落" in advice_prompt
