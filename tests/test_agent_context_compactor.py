from __future__ import annotations

import asyncio
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from jat.agent.context_compactor import SummaryCompactionError, compact_context
from jat.privacy import PrivacyError


def model_with_args(args: dict[str, Any], seen: list[ModelMessage] | None = None) -> FunctionModel:
    def respond(messages: list[ModelMessage], info: Any) -> ModelResponse:
        if seen is not None:
            seen.extend(messages)
        assert not info.function_tools
        assert len(info.output_tools) == 1
        output_tool = info.output_tools[0]
        return ModelResponse(parts=[ToolCallPart(
            tool_name=output_tool.name,
            args=args,
            tool_call_id="summary-result",
        )])

    return FunctionModel(function=respond)


def batch() -> list[dict[str, str]]:
    return [
        {"message_id": "u1", "role": "user", "content": "目标是产品岗位。"},
        {"message_id": "a1", "role": "assistant", "content": "收到。"},
    ]


def valid_args(**overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {"claims": [{
        "category": "goal", "text": "目标是产品岗位。", "source_indexes": [0],
    }]}
    value.update(overrides)
    return value


def test_compactor_assigns_source_ids_locally_and_preserves_user_correction() -> None:
    seen: list[ModelMessage] = []
    corrected = {
        "entry_id": "fixed-entry", "category": "decision", "text": "用户更正后的目标。",
        "source_message_ids": ["u1"], "origin": "user_corrected",
    }
    result = asyncio.run(compact_context(
        model_with_args(valid_args(), seen), batch(), existing_entries=[corrected],
    ))
    assert result[0] == corrected
    assert result[1]["source_message_ids"] == ["u1"]
    assert result[1]["origin"] == "generated"
    assert not any(getattr(part, "tool_name", None) == "applications_search" for msg in seen for part in msg.parts)


def test_compactor_uses_resume_as_session_context_and_returns_short_structured_points() -> None:
    resume = (
        "## 工作经历\n2022.01 - 2025.04 某科技公司 产品经理\n"
        + "负责产品规划、跨团队协作与用户调研；通过数据分析优化新用户激活流程。\n" * 8
    )
    seen: list[ModelMessage] = []
    output = valid_args()
    output["claims"][0]["text"] = "产品经历集中在规划、协作、调研和激活优化。"
    result = asyncio.run(compact_context(
        model_with_args(output, seen),
        [{"message_id": "resume-source", "role": "user", "content": resume}],
    ))
    prompt_text = "\n".join(
        str(part.content) for message in seen for part in message.parts
        if getattr(part, "part_kind", None) == "user-prompt"
    )
    assert "某科技公司 产品经理" in prompt_text
    assert result[0]["text"] != resume
    assert result[0]["source_message_ids"] == ["resume-source"]
    assert len(result[0]["text"]) <= 500


def test_compactor_rejects_long_verbatim_copy_of_source_message() -> None:
    source = "用户的完整简历正文包含很多经历和项目细节。" * 8
    args = valid_args()
    args["claims"][0]["text"] = source
    with pytest.raises(SummaryCompactionError, match="原文"):
        asyncio.run(compact_context(model_with_args(args), [{
            "message_id": "resume-source", "role": "user", "content": source,
        }]))


@pytest.mark.parametrize("args", [
    {"claims": [{"category": "unknown", "text": "bad", "source_indexes": [0]}]},
    {"claims": [{"category": "goal", "text": "bad", "source_indexes": [999]}]},
    {"claims": [{"category": "goal", "text": "x" * 501, "source_indexes": [0]}]},
    {"claims": [{"category": "goal", "text": "bad", "source_indexes": [True]}]},
])
def test_compactor_rejects_invalid_or_unbounded_model_claims(args: dict[str, Any]) -> None:
    with pytest.raises(SummaryCompactionError):
        asyncio.run(compact_context(model_with_args(args), batch()))


def test_compactor_rejects_model_supplied_message_ids() -> None:
    args = {"claims": [{
        "category": "goal", "text": "目标", "source_indexes": [0],
        "source_message_ids": ["attacker-controlled"],
    }]}
    with pytest.raises(SummaryCompactionError):
        asyncio.run(compact_context(model_with_args(args), batch()))


def test_compactor_blocks_sensitive_prompt_and_sensitive_result() -> None:
    def reject(_payload: str) -> None:
        raise PrivacyError(["phone"])

    with pytest.raises(SummaryCompactionError, match="隐私检查"):
        asyncio.run(compact_context(model_with_args(valid_args()), batch(), privacy_checker=reject))

    checks = 0

    def reject_result(payload: str) -> None:
        nonlocal checks
        checks += 1
        if checks == 3:
            raise PrivacyError(["phone"])

    with pytest.raises(SummaryCompactionError, match="隐私检查"):
        asyncio.run(compact_context(model_with_args(valid_args()), batch(), privacy_checker=reject_result))


def test_compactor_rejects_invalid_batch_and_too_large_input_before_model() -> None:
    called = False

    def model(_messages: list[ModelMessage], _info: Any) -> ModelResponse:
        nonlocal called
        called = True
        raise AssertionError("must not call model")

    with pytest.raises(SummaryCompactionError):
        asyncio.run(compact_context(FunctionModel(function=model), [{
            "message_id": "u1", "role": "user", "content": "x" * 24_001,
        }]))
    assert not called
