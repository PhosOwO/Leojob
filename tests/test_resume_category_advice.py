from __future__ import annotations

import json
from pathlib import Path

from job_excel.resume_category_advice import generate_category_advice


def test_generate_category_advice_normalizes_fake_llm_output(tmp_path: Path) -> None:
    jd_matches = tmp_path / "jd_matches.json"
    categories_path = tmp_path / "jd_categories.json"
    jd_matches.write_text(
        json.dumps(
            [
                {
                    "company_label": "腾讯",
                    "applied_title": "AI全栈工程师",
                    "requirements": "熟悉 RAG、Agent 和 Tool Calling。",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    categories_path.write_text(
        json.dumps(
            [
                {
                    "id": "ai_agent",
                    "label": "AI Agent",
                    "summary": "强调 Agent 和 AI 应用。",
                    "common_requirements": ["Agent", "RAG"],
                    "representative_job_keys": ["腾讯|AI全栈工程师"],
                    "job_keys": ["腾讯|AI全栈工程师"],
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = generate_category_advice(
        category_id="ai_agent",
        resume_text="""
# 曾兰心 - Agent/全栈开发工程师
## 实习经历
##### **腾讯音乐 | IOT**
**Java后端**
2025.08 - 2026.02
**1、运营平台 Agent｜基于 Dify 的 B 端运营助手**
- **Agent 流程：** 将自然语言需求解析为结构化参数，并将内部接口封装为 Tool。
""",
        jd_matches_path=jd_matches,
        categories_path=categories_path,
        llm=lambda category, jobs, resume: {
            "delivery_decision": {
                "decision": "recommend_apply",
                "label": "推荐投递",
                "reason": "已有 Agent 与 Tool 证据。",
            },
            "resume_version": {
                "suggested_name": "Agent / AI 应用版",
                "positioning": "Agent / AI 应用开发工程师",
                "reason": "分类强调 Agent。",
            },
            "highlight_first": [
                {
                    "resume_section": "腾讯音乐 - 运营平台 Agent",
                    "resume_evidence": "将内部接口封装为 Tool",
                    "reason": "直接对应 Tool Calling。",
                }
            ],
            "rewrite_targets": [
                {
                    "source_section": "腾讯音乐 - 运营平台 Agent",
                    "original": "将自然语言需求解析为结构化参数。",
                    "suggested": "基于 Dify 将自然语言需求转化为结构化参数，并封装内部接口为 Tool。",
                    "why": "贴合 Agent 应用落地。",
                    "risk": "",
                }
            ],
        },
    )

    assert result["parsed_resume"]["internships"][0]["company"] == "腾讯音乐"
    advice = result["advice"]
    assert advice["delivery_decision"]["decision"] == "recommend_apply"
    assert advice["resume_version"]["suggested_name"] == "Agent / AI 应用版"
    assert advice["highlight_first"][0]["resume_section"] == "腾讯音乐 - 运营平台 Agent"
    assert advice["rewrite_targets"][0]["suggested"].startswith("基于 Dify")


def test_generate_category_advice_rejects_unknown_category(tmp_path: Path) -> None:
    (tmp_path / "jd_matches.json").write_text("[]", encoding="utf-8")
    (tmp_path / "jd_categories.json").write_text("[]", encoding="utf-8")

    try:
        generate_category_advice(
            category_id="missing",
            resume_text="resume",
            jd_matches_path=tmp_path / "jd_matches.json",
            categories_path=tmp_path / "jd_categories.json",
            llm=lambda category, jobs, resume: {},
        )
    except ValueError as exc:
        assert "岗位分类不存在" in str(exc)
    else:
        raise AssertionError("expected ValueError")
