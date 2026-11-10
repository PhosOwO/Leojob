from __future__ import annotations

import pytest

from jat.agent.context_assembler import (
    ContextAssemblyError,
    ContextBudgetExceeded,
    assemble_context,
)


def messages() -> list[dict[str, str]]:
    return [
        {"message_id": "u1", "role": "user", "content": "目标是产品岗位"},
        {"message_id": "a1", "role": "assistant", "content": "了解目标"},
        {"message_id": "u2", "role": "user", "content": "地点上海"},
        {"message_id": "a2", "role": "assistant", "content": "收到"},
        {"message_id": "u3", "role": "user", "content": "继续"},
        {"message_id": "a3", "role": "assistant", "content": "好的"},
        {"message_id": "u4", "role": "user", "content": "再继续"},
        {"message_id": "a4", "role": "assistant", "content": "好的"},
        {"message_id": "u5", "role": "user", "content": "查询"},
    ]


def test_keeps_all_history_when_it_fits_and_selects_older_batch_only_on_overflow() -> None:
    result = assemble_context(messages(), "u5", None, 10_000)
    included = {item.source_id for item in result.items}
    assert {row["message_id"] for row in messages()} <= included
    assert result.messages_to_summarize == ()
    assert not result.needs_compaction
    assert next(item for item in result.items if item.source_id == "a3").trust == "untrusted_context"

    overflowing = assemble_context(messages(), "u5", None, 100)
    selected = {item.source_id for item in overflowing.items}
    assert {"u2", "a2", "u3", "a3", "u4", "a4", "u5"} <= selected
    assert [row["message_id"] for row in overflowing.messages_to_summarize] == ["u1", "a1"]
    assert overflowing.needs_compaction


def test_summary_sources_must_be_from_session_and_corrected_text_is_preserved() -> None:
    summary = {"summary_id": "s1", "text": "用户修正：目标仍是产品岗位。", "source_message_ids": ["u1"]}
    result = assemble_context(messages(), "u5", summary, 10_000)
    item = next(item for item in result.items if item.source_type == "summary")
    assert item.content == summary["text"]
    assert item.trust == "untrusted_context"
    assert all(row["message_id"] != "u1" for row in result.messages_to_summarize)
    with pytest.raises(ContextAssemblyError, match="当前会话"):
        assemble_context(messages(), "u5", {"text": "bad", "source_message_ids": ["other-session"]}, 10_000)


def test_current_and_protected_messages_survive_when_outside_recent_window() -> None:
    rows = messages()
    rows.append({"message_id": "u6", "role": "user", "content": "current"})
    result = assemble_context(rows, "u6", None, 10_000, keep_recent_turns=1, protected_message_ids=["u1"])
    ids = {item.source_id for item in result.items}
    assert {"u1", "u6"} <= ids
    assert "u1" not in {row["message_id"] for row in result.messages_to_summarize}


def test_required_context_over_budget_raises_without_truncating() -> None:
    rows = [{"message_id": "u1", "role": "user", "content": "long request"}]
    with pytest.raises(ContextBudgetExceeded):
        assemble_context(rows, "u1", None, 4)
    assert rows[0]["content"] == "long request"


@pytest.mark.parametrize("rows,current", [
    ([{"message_id": "u1", "role": "user", "content": "a"},
      {"message_id": "u1", "role": "user", "content": "b"}], "u1"),
    ([{"message_id": "u1", "role": "tool", "content": "a"}], "u1"),
    ([{"message_id": "u1", "role": "user", "content": "a"}], "missing"),
])
def test_rejects_malformed_or_cross_session_input(rows: list[dict[str, str]], current: str) -> None:
    with pytest.raises(ContextAssemblyError):
        assemble_context(rows, current, None, 100)


def test_rejects_protected_id_outside_session_and_bad_budget() -> None:
    with pytest.raises(ContextAssemblyError):
        assemble_context(messages(), "u5", None, 10_000, protected_message_ids=["missing"])
    with pytest.raises(ContextAssemblyError):
        assemble_context(messages(), "u5", None, 0)
