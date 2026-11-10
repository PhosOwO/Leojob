from pathlib import Path

import pytest

from jat.agent import resume_tools


def _provider_result():
    return {
        "parsed_resume": {"basic_info": {"name": "张三", "phone": "13800000000"}},
        "advice": {
            "review_summary": "突出与岗位相关的成果。",
            "delivery_decision": {"decision": "recommend_apply", "label": "推荐投递", "reason": "经历匹配。"},
            "resume_version": {"suggested_name": "产品经理简历", "positioning": "聚焦增长产品。", "reason": "岗位要求相关。"},
            "sections": [{"raw_text": "张三的原始简历内容"}],
            "source_markdown": "张三的原始简历内容",
            "comments": [{
                "id": "c1", "anchor_id": "project:1", "target_quote": "原始简历内容",
                "type": "edit", "priority": "must", "title": "量化结果",
                "summary": "补充业务数据。", "reason": "需要说明实际影响。",
                "actions": ["补充转化率"], "rewrite": {"original": "原文", "suggested": "将转化率提升了 12%。"},
                "details": {"resume_evidence": ["来源简历内容"]},
            }],
        },
    }


def _checker():
    payloads = []

    def check(payload: str) -> None:
        payloads.append(payload)

    return payloads, check


def test_resume_adapter_resolves_only_server_supplied_user_message_ids(monkeypatch, tmp_path: Path):
    calls = []

    def fake_generate(**kwargs):
        calls.append(kwargs)
        return _provider_result()

    monkeypatch.setattr(resume_tools, "generate_category_advice", fake_generate)
    payloads, checker = _checker()
    source = "张三\n13800000000\n产品经理，负责增长项目。"
    args = resume_tools.ResumeAnalysisArgs(category_id="product", source_message_ids=["user-msg-1"])

    result = resume_tools.resume_analysis(
        args,
        sources={"user-msg-1": source},
        database_path=tmp_path / "business.sqlite3",
        categories_path=tmp_path / "categories.json",
        llm_config_path=tmp_path / "model.toml",
        privacy_checker=checker,
    )

    assert calls[0]["resume_text"] == source
    assert calls[0]["category_id"] == "product"
    assert result["comments"][0]["suggested"] == "将转化率提升了 12%。"
    assert "parsed_resume" not in result and "source_markdown" not in result
    assert "target_quote" not in result["comments"][0]
    assert "original" not in result["comments"][0]
    assert source not in payloads[0]


def test_resume_adapter_rejects_forged_source_and_free_text_arg(monkeypatch, tmp_path: Path):
    called = False

    def fake_generate(**_kwargs):
        nonlocal called
        called = True
        return _provider_result()

    monkeypatch.setattr(resume_tools, "generate_category_advice", fake_generate)
    payloads, checker = _checker()
    args = resume_tools.ResumeAnalysisArgs(category_id="product", source_message_ids=["other-session-id"])

    with pytest.raises(ValueError, match="来源无效"):
        resume_tools.resume_analysis(
            args,
            sources={"user-msg-1": "用户简历"},
            database_path=tmp_path / "business.sqlite3",
            categories_path=tmp_path / "categories.json",
            llm_config_path=tmp_path / "model.toml",
            privacy_checker=checker,
        )
    with pytest.raises(Exception):
        resume_tools.ResumeAnalysisArgs.model_validate({
            "category_id": "product", "source_message_ids": ["user-msg-1"], "resume_text": "伪造简历",
        })
    assert not called
    assert not payloads


def test_resume_adapter_rejects_combined_source_over_limit_without_provider(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(resume_tools, "generate_category_advice", lambda **_kwargs: pytest.fail("provider called"))
    _payloads, checker = _checker()
    args = resume_tools.ResumeAnalysisArgs(category_id="product", source_message_ids=["u1", "u2"])

    with pytest.raises(ValueError, match="20,000"):
        resume_tools.resume_analysis(
            args,
            sources={"u1": "A" * 12_000, "u2": "B" * 8_001},
            database_path=tmp_path / "business.sqlite3",
            categories_path=tmp_path / "categories.json",
            llm_config_path=tmp_path / "model.toml",
            privacy_checker=checker,
        )


def test_resume_result_privacy_check_rejects_known_identity_leak(monkeypatch, tmp_path: Path):
    raw = _provider_result()
    raw["advice"]["review_summary"] = "张三适合该岗位。"
    monkeypatch.setattr(resume_tools, "generate_category_advice", lambda **_kwargs: raw)
    _payloads, checker = _checker()

    with pytest.raises(Exception):
        resume_tools.resume_analysis(
            resume_tools.ResumeAnalysisArgs(category_id="product", source_message_ids=["u1"]),
            sources={"u1": "张三\n13800000000\n产品经理工作经历"},
            database_path=tmp_path / "business.sqlite3",
            categories_path=tmp_path / "categories.json",
            llm_config_path=tmp_path / "model.toml",
            privacy_checker=checker,
        )
