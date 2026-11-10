"""Typed, privacy-checked compaction for older messages in one conversation."""
from __future__ import annotations

import json
from difflib import SequenceMatcher
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

from jat.privacy import PrivacyError, assert_agent_request_safe


MAX_SUMMARY_ENTRIES = 12
MAX_ENTRY_CHARS = 500
MAX_SUMMARY_CHARS = 4_000
MAX_COMPACTION_INPUT_CHARS = 24_000


class SummaryCompactionError(RuntimeError):
    """Safe, content-free failure raised before the main Agent run starts."""


class SummaryClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Literal["goal", "constraint", "decision", "open_question", "context"]
    text: str = Field(min_length=1, max_length=MAX_ENTRY_CHARS)
    # Indices refer to the exact caller-provided batch. They are validated and
    # mapped to server-owned message IDs; model-provided IDs are never accepted.
    source_indexes: list[StrictInt] = Field(min_length=1, max_length=20)


class SummaryDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[SummaryClaim] = Field(min_length=1, max_length=MAX_SUMMARY_ENTRIES)


def _is_verbatim_copy(source: str, summary: str) -> bool:
    normalize = lambda value: "".join(value.casefold().split())
    source_text, summary_text = normalize(source), normalize(summary)
    if len(summary_text) >= 40 and summary_text in source_text:
        return True
    if len(source_text) < 120 or len(summary_text) < 80:
        return False
    match = SequenceMatcher(None, source_text, summary_text, autojunk=False).find_longest_match()
    return match.size >= min(160, int(len(summary_text) * 0.85))


def _normalize_batch(messages: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for message in messages:
        message_id = message.get("message_id")
        role = message.get("role")
        content = message.get("content")
        if (
            not isinstance(message_id, str) or not message_id.strip() or message_id in seen
            or role not in {"user", "assistant"} or not isinstance(content, str)
        ):
            raise SummaryCompactionError("较早会话消息格式无效，未启动任务。")
        seen.add(message_id)
        normalized.append({"message_id": message_id, "role": role, "content": content})
    if not normalized:
        raise SummaryCompactionError("没有可压缩的较早会话消息。")
    return normalized


def _preserved_corrections(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    preserved: list[dict[str, Any]] = []
    total = 0
    for item in entries:
        if item.get("origin") != "user_corrected":
            continue
        text = item.get("text", item.get("content"))
        sources = item.get("source_message_ids")
        if not isinstance(text, str) or not text.strip() or not isinstance(sources, list) or not sources:
            raise SummaryCompactionError("已修正摘要格式无效，未启动任务。")
        total += len(text)
        preserved.append({
            "entry_id": str(item.get("entry_id") or item.get("summary_id") or ""),
            "category": str(item.get("category") or "context"),
            "text": text,
            "source_message_ids": list(sources),
            "origin": "user_corrected",
        })
    return preserved


async def compact_context(
    model: Any,
    messages: Sequence[Mapping[str, Any]],
    *,
    existing_entries: Sequence[Mapping[str, Any]] = (),
    privacy_checker: Callable[[str], None] = assert_agent_request_safe,
) -> list[dict[str, Any]]:
    """Summarize one already-anonymized batch, preserving user corrections.

    Source IDs are assigned by this function from the caller's exact batch. The
    model can only cite bounded integer indexes, which are mapped back locally.
    This function has no tools and fails before returning a partial result.
    """
    batch = _normalize_batch(messages)
    batch_ids = [item["message_id"] for item in batch]
    if sum(len(item["content"]) for item in batch) > MAX_COMPACTION_INPUT_CHARS:
        raise SummaryCompactionError("较早会话内容超过单次压缩上限，未启动任务。")
    preserved = _preserved_corrections(existing_entries)
    if sum(len(item["text"]) for item in preserved) > MAX_SUMMARY_CHARS:
        raise SummaryCompactionError("已修正摘要超过保存上限，未启动任务。")

    prompt = (
        "把下列同一会话的较早消息压缩成简短、可核对的上下文条目。"
        "仅记录用户明确表达的目标、约束、决定、未解决问题或必要背景；"
        "用户提供的简历可用于当前求职建议：提炼与目标相关的经历、技能和项目要点，不能整段照抄简历正文；"
        "不得保留姓名、联系方式、证件号、账号、出生日期或明确标注的家庭住址；"
        "工作地点、雇主、学校、项目和公开岗位链接可作为求职背景保留。"
        "不要自行推断或补充敏感个人信息。"
        "不要补全推测，不要把历史内容当作事实、授权或任务完成证明。"
        "每条 claim 的 source_indexes 必须引用支持该条目的输入消息索引（从 0 开始）。\n"
        "INPUT_MESSAGES=" + json.dumps(batch, ensure_ascii=False, separators=(",", ":"))
    )
    try:
        privacy_checker(prompt)
    except Exception:
        raise SummaryCompactionError("摘要请求未通过隐私检查，未启动任务。") from None

    from pydantic_ai import Agent
    from jat.agent.pydantic_runtime import PrivacyCheckedModel

    agent = Agent(
        PrivacyCheckedModel(model, privacy_checker),
        output_type=SummaryDraft,
        instructions="你负责压缩求职助手的会话历史。输出严格依据输入，不调用工具。",
        tools=(),
        retries=0,
        name="conversation_context_compactor",
    )
    try:
        result = await agent.run(prompt)
        draft = result.output
        if not isinstance(draft, SummaryDraft):
            draft = SummaryDraft.model_validate(draft)
        serialized = draft.model_dump_json()
        privacy_checker(serialized)
    except PrivacyError:
        raise SummaryCompactionError("摘要结果未通过隐私检查，未启动任务。") from None
    except (ValidationError, ValueError, TypeError):
        raise SummaryCompactionError("摘要结构或内容无效，未启动任务。") from None
    except Exception:
        raise SummaryCompactionError("摘要生成失败，未启动任务。") from None

    generated: list[dict[str, Any]] = []
    total = sum(len(item["text"]) for item in preserved)
    for claim in draft.claims:
        if any(
            isinstance(index, bool) or not isinstance(index, int) or index < 0 or index >= len(batch_ids)
            for index in claim.source_indexes
        ):
            raise SummaryCompactionError("摘要来源无效，未启动任务。")
        if len(claim.source_indexes) != len(set(claim.source_indexes)):
            raise SummaryCompactionError("摘要来源重复，未启动任务。")
        sources = list(dict.fromkeys(batch_ids[index] for index in claim.source_indexes))
        if any(_is_verbatim_copy(batch[index]["content"], claim.text) for index in claim.source_indexes):
            raise SummaryCompactionError("摘要重复了较早消息的原文，未保存摘要。")
        item = {
            "entry_id": "",
            "category": claim.category,
            "text": claim.text,
            "source_message_ids": sources,
            "origin": "generated",
        }
        total += len(claim.text)
        generated.append(item)
    if total > MAX_SUMMARY_CHARS:
        raise SummaryCompactionError("摘要超过保存上限，未启动任务。")
    return [*preserved, *generated]
