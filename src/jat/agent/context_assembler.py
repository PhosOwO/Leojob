"""Pure assembly of same-session conversation context.

Summaries and historical assistant messages are untrusted context. They may
help interpret a request, but never establish facts, completion, or authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Mapping, Sequence


class ContextAssemblyError(ValueError):
    """Conversation context is malformed or refers outside this session."""


class ContextBudgetExceeded(ContextAssemblyError):
    """Required context alone exceeds the configured character budget."""


Trust = Literal["user_input", "untrusted_context"]


@dataclass(frozen=True)
class ContextItem:
    source_type: Literal["current_message", "conversation_message", "summary"]
    source_id: str
    purpose: str
    trust: Trust
    role: str
    content: str
    estimated_chars: int
    source_message_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ContextAssembly:
    items: tuple[ContextItem, ...]
    messages_to_summarize: tuple[dict[str, str], ...]
    estimated_chars: int
    max_context_chars: int
    needs_compaction: bool


def _message(row: Mapping[str, Any]) -> dict[str, str]:
    message_id, role, content = row.get("message_id"), row.get("role"), row.get("content")
    if not isinstance(message_id, str) or not message_id.strip():
        raise ContextAssemblyError("每条对话消息都必须有稳定 message_id。")
    if role not in {"user", "assistant"} or not isinstance(content, str):
        raise ContextAssemblyError("对话消息角色或内容无效。")
    return {"message_id": message_id, "role": role, "content": content}


def _cost(role: str, content: str) -> int:
    # Deterministic character estimate; callers can enforce a smaller token budget.
    return len(role) + len(content) + 4


def _turns(messages: Sequence[dict[str, str]]) -> list[list[dict[str, str]]]:
    turns: list[list[dict[str, str]]] = []
    for message in messages:
        if message["role"] == "user":
            turns.append([message])
        elif turns:
            turns[-1].append(message)
        else:
            # Orphan assistant output remains a distinct historical turn.
            turns.append([message])
    return turns


def assemble_context(
    messages: Sequence[Mapping[str, Any]],
    current_message_id: str,
    summary: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
    max_context_chars: int,
    keep_recent_turns: int = 4,
    protected_message_ids: Sequence[str] = (),
) -> ContextAssembly:
    """Select current input, valid session summaries, and recent raw turns.

    Older uncovered, unprotected messages are returned intact for a separate
    compaction workflow. This function never truncates or persists content.
    """
    if not isinstance(max_context_chars, int) or max_context_chars <= 0:
        raise ContextAssemblyError("max_context_chars 必须为正整数。")
    if not isinstance(keep_recent_turns, int) or keep_recent_turns < 0:
        raise ContextAssemblyError("keep_recent_turns 不能为负数。")
    normalized = [_message(row) for row in messages]
    ids = [row["message_id"] for row in normalized]
    if len(ids) != len(set(ids)):
        raise ContextAssemblyError("同一会话中 message_id 必须唯一。")
    by_id = dict(zip(ids, normalized))
    if current_message_id not in by_id:
        raise ContextAssemblyError("当前消息不属于此会话。")
    protected = set(protected_message_ids)
    if not protected.issubset(by_id):
        raise ContextAssemblyError("受保护消息必须属于当前会话。")

    if summary is None:
        entries: list[Mapping[str, Any]] = []
    elif isinstance(summary, Mapping):
        entries = [summary]
    else:
        entries = list(summary)
    covered: set[str] = set()
    summary_items: list[ContextItem] = []
    for index, entry in enumerate(entries):
        text = entry.get("text", entry.get("content"))
        sources = entry.get("source_message_ids")
        if not isinstance(text, str) or not text.strip() or not isinstance(sources, (list, tuple)) or not sources:
            raise ContextAssemblyError("摘要必须包含文本和 source_message_ids。")
        source_ids = set(sources)
        if any(not isinstance(source_id, str) for source_id in sources) or not source_ids.issubset(by_id):
            raise ContextAssemblyError("摘要来源必须全部属于当前会话。")
        if current_message_id in source_ids:
            raise ContextAssemblyError("摘要不能覆盖当前消息。")
        covered.update(source_ids)
        summary_id = str(entry.get("summary_id") or f"summary-{index}")
        summary_items.append(ContextItem(
            "summary", summary_id, "辅助理解较早对话", "untrusted_context", "summary",
            text, _cost("summary", text), tuple(sources),
        ))

    turns = _turns(normalized)
    recent = turns[-keep_recent_turns:] if keep_recent_turns else []
    recent_ids = {row["message_id"] for turn in recent for row in turn}
    selected_ids = recent_ids | protected | {current_message_id}
    # Current is emitted separately; protected/current messages are preserved
    # even when outside the recent-turn window.
    items = list(summary_items)
    for row in normalized:
        message_id = row["message_id"]
        if message_id not in selected_ids or message_id == current_message_id:
            continue
        items.append(ContextItem(
            "conversation_message", message_id,
            "受保护的会话上下文" if message_id in protected else "最近会话历史",
            "user_input" if row["role"] == "user" else "untrusted_context",
            row["role"], row["content"], _cost(row["role"], row["content"]),
        ))
    current = by_id[current_message_id]
    items.append(ContextItem("current_message", current_message_id, "当前用户请求", "user_input", "user", current["content"], _cost("user", current["content"])))

    candidates = tuple(
        row for row in normalized
        if row["message_id"] not in selected_ids
        and row["message_id"] not in covered
    )
    total = sum(item.estimated_chars for item in items)
    if total > max_context_chars:
        raise ContextBudgetExceeded(
            f"必需上下文约 {total} 字符，超过预算 {max_context_chars}；未截断或丢弃消息。"
        )
    full_total = total + sum(_cost(row["role"], row["content"]) for row in candidates)
    if full_total <= max_context_chars:
        by_message_id = {row["message_id"]: row for row in normalized}
        full_items = list(summary_items)
        for row in normalized:
            message_id = row["message_id"]
            if message_id == current_message_id or message_id in covered:
                continue
            full_items.append(ContextItem(
                "conversation_message", message_id,
                "受保护的会话上下文" if message_id in protected else "当前会话历史",
                "user_input" if row["role"] == "user" else "untrusted_context",
                row["role"], row["content"], _cost(row["role"], row["content"]),
            ))
        current = by_message_id[current_message_id]
        full_items.append(ContextItem(
            "current_message", current_message_id, "当前用户请求", "user_input", "user",
            current["content"], _cost("user", current["content"]),
        ))
        return ContextAssembly(tuple(full_items), (), full_total, max_context_chars, False)
    return ContextAssembly(tuple(items), candidates, total, max_context_chars, True)
