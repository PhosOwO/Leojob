from __future__ import annotations

import json
from pathlib import Path

import pytest

from jat.resume.category_advice import _generate_with_llm, _normalize_comments, _quote_belongs_to_section, _resolve_source_quote, build_resume_sections, generate_category_advice
from jat.resume.parse import parse_resume_text


def test_quote_validation_accepts_markdown_formatting_differences() -> None:
    resume_markdown = """## 项目经历
::: start
- **项目说明：** 使用 `Python` 开发并交付。
::: end
"""
    parsed_section = "项目说明： 使用 Python 开发并交付。"

    assert _quote_belongs_to_section("项目说明：使用 Python 开发并交付。", resume_markdown)
    assert _quote_belongs_to_section("项目说明：使用 Python 开发并交付。", parsed_section)
    assert not _quote_belongs_to_section("项目说明：使用 Java 开发并交付。", resume_markdown)


def test_pdf_quote_is_mapped_back_to_exact_source_across_layout_spacing() -> None:
    source = "负责 PPAP 不同项目提交文件数量多，\n来源不统一、跨文件核验耗时。"

    resolved = _resolve_source_quote("负责PPAP不同项目提交文件数量多, 来源不统一", source)

    assert resolved == "负责 PPAP 不同项目提交文件数量多，\n来源不统一"
    assert _resolve_source_quote("负责 Java 平台开发", source) == ""


def test_invalid_target_quote_falls_back_to_exact_rewrite_original() -> None:
    source = "负责 PPAP 不同项目提交文件数量多，来源不统一。"
    comments = _normalize_comments(
        [{
            "anchor_id": "other:resume_body",
            "target_quote": "负责供应商资料自动核验",
            "rewrite": {"original": "负责PPAP不同项目提交文件数量多", "suggested": "负责 PPAP 多项目资料核验"},
        }],
        {"other:resume_body"},
        {"other:resume_body": {"raw_text": source}},
        source,
    )

    assert comments[0]["target_quote"] == "负责 PPAP 不同项目提交文件数量多"
    assert comments[0]["rewrite"]["original"] == "负责 PPAP 不同项目提交文件数量多"


def test_model_prompt_sends_resume_once_and_keeps_local_anchor_validation(monkeypatch) -> None:
    from jat.resume import category_advice

    resume_markdown = "## 项目经历\n- 使用 Python 构建检索服务。"
    resume_sections = build_resume_sections({"projects": [{"name": "检索服务", "raw_text": "使用 Python 构建检索服务。"}]})
    captured: dict[str, object] = {}

    def capture(**kwargs):
        captured.update(kwargs)
        return {}

    monkeypatch.setattr(category_advice, "complete_json", capture)
    _generate_with_llm({}, [], resume_sections, llm_config_path=None, resume_markdown=resume_markdown)

    user_prompt = captured["user_prompt"]
    assert json.dumps(resume_markdown, ensure_ascii=False) in user_prompt
    assert '"raw_text"' not in user_prompt
    assert '"anchor_id":"project:1"' in user_prompt
    assert _quote_belongs_to_section("使用 Python 构建检索服务。", resume_sections[0]["raw_text"])


def test_unstructured_pdf_text_gets_analyzable_fallback_section() -> None:
    resume_text = "张三\nPython 后端工程师\n负责自动化平台开发并交付。"
    sections = build_resume_sections(parse_resume_text(resume_text).to_dict())

    assert sections[-1]["anchor_id"] == "other:resume_body"
    assert sections[-1]["title"] == "简历正文"
    assert sections[-1]["raw_text"] == resume_text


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

    resume_markdown = """
# 曾兰心 - Agent/全栈开发工程师
## 实习经历
##### **腾讯音乐 | IOT**
**Java后端**
2025.08 - 2026.02
**1、运营平台 Agent｜基于 Dify 的 B 端运营助手**
- **Agent 流程：** 将自然语言需求解析为结构化参数，并将内部接口封装为 Tool。
"""
    result = generate_category_advice(
        category_id="ai_agent",
        resume_text=resume_markdown,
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
            "comments": [
                {
                    "id": "c1",
                    "anchor_id": "internship:1:project:1",
                    "target_quote": "**1、运营平台 Agent｜基于 Dify 的 B 端运营助手**",
                    "type": "edit",
                    "priority": "must",
                    "title": "强化业务闭环",
                    "summary": "把 Tool 封装和业务执行链路放到同一条表达里。",
                    "actions": ["Tool Calling 放前面", "突出业务闭环"],
                    "rewrite": {
                        "original": "将自然语言需求解析为结构化参数",
                        "suggested": "基于 Dify 将自然语言需求转化为结构化参数，并封装内部接口为 Tool。",
                    },
                    "details": {
                        "jd_evidence": ["熟悉 Tool Calling"],
                        "resume_evidence": ["将内部接口封装为 Tool"],
                        "risk": "",
                    },
                }
            ],
        },
    )

    assert result["parsed_resume"]["internships"][0]["company"] == "腾讯音乐"
    advice = result["advice"]
    assert advice["delivery_decision"]["decision"] == "recommend_apply"
    assert advice["resume_version"]["suggested_name"] == "Agent / AI 应用版"
    assert advice["sections"][0]["anchor_id"] == "basic:info"
    assert advice["sections"][1]["anchor_id"] == "internship:1:project:1"
    assert advice["sections"][1]["comment_count"] == 1
    assert advice["comments"][0]["title"] == "强化业务闭环"
    assert advice["comments"][0]["target_quote"] == "**1、运营平台 Agent｜基于 Dify 的 B 端运营助手**"
    assert advice["comments"][0]["rewrite"]["suggested"].startswith("基于 Dify")
    assert advice["source_markdown"] == resume_markdown

    with pytest.raises(ValueError, match="未返回批注列表"):
        generate_category_advice(
            category_id="ai_agent",
            resume_text=resume_markdown,
            jd_matches_path=jd_matches,
            categories_path=categories_path,
            llm=lambda category, jobs, resume: {"delivery_decision": {"decision": "revise_first"}},
        )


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


def test_generate_category_advice_filters_invalid_comments_and_keeps_valid_ones(tmp_path: Path) -> None:
    jd_matches = tmp_path / "jd_matches.json"
    categories_path = tmp_path / "jd_categories.json"
    jd_matches.write_text(json.dumps([{"company_label": "腾讯", "applied_title": "工程师", "requirements": "沟通能力"}], ensure_ascii=False), encoding="utf-8")
    categories_path.write_text(json.dumps([{"id": "eng", "label": "工程师", "job_keys": ["腾讯|工程师"]}], ensure_ascii=False), encoding="utf-8")
    resume = "## 专业技能\n- Python"

    invalid = {"anchor_id": "unknown", "rewrite": {"original": "Python", "suggested": "Python"}}
    valid = {
        "anchor_id": "skills",
        "target_quote": "Python",
        "title": "补充技能证据",
        "rewrite": {"original": "Python", "suggested": "Python 自动化开发"},
    }
    result = generate_category_advice(
        category_id="eng",
        resume_text=resume,
        jd_matches_path=jd_matches,
        categories_path=categories_path,
        llm=lambda category, jobs, parsed: {"comments": [invalid, valid]},
    )

    assert len(result["advice"]["comments"]) == 1
    assert result["advice"]["comments"][0]["title"] == "补充技能证据"
    assert result["advice"]["discarded_comment_count"] == 1

    all_invalid = generate_category_advice(
        category_id="eng",
        resume_text=resume,
        jd_matches_path=jd_matches,
        categories_path=categories_path,
        llm=lambda category, jobs, parsed: {"comments": [
            invalid,
            {"anchor_id": "skills", "rewrite": {"original": "Java", "suggested": "Java 工程"}},
        ]},
    )
    assert all_invalid["advice"]["comments"] == []
    assert all_invalid["advice"]["discarded_comment_count"] == 2


