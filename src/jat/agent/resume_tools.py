"""Typed, source-bound résumé analysis adapter for the Agent runtime."""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from jat.privacy import assert_model_request_safe
from jat.resume.category_advice import generate_category_advice
from jat.resume.parse import parse_resume_text


PrivacyChecker = Callable[[str], None]
MAX_RESUME_CHARS = 20_000
MAX_SOURCE_MESSAGES = 3
MAX_RESULT_CHARS = 12_000


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class ResumeSourceError(ValueError):
    """A requested source does not identify a user message in this conversation."""


class ResumeAnalysisArgs(_StrictModel):
    category_id: Annotated[str, Field(min_length=1, max_length=100)]
    source_message_ids: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        min_length=1, max_length=MAX_SOURCE_MESSAGES,
    )


class ResumeDecision(_StrictModel):
    decision: Literal["recommend_apply", "revise_first"]
    label: Annotated[str, Field(max_length=100)]
    reason: Annotated[str, Field(max_length=300)]


class ResumeVersion(_StrictModel):
    suggested_name: Annotated[str, Field(max_length=100)]
    positioning: Annotated[str, Field(max_length=300)]
    reason: Annotated[str, Field(max_length=300)]


class ResumeComment(_StrictModel):
    type: Literal["edit", "confirm", "strategy"]
    priority: Literal["must", "should", "optional"]
    title: Annotated[str, Field(max_length=64)]
    summary: Annotated[str, Field(max_length=240)]
    reason: Annotated[str, Field(max_length=400)]
    actions: list[Annotated[str, Field(max_length=100)]] = Field(max_length=4)
    suggested: Annotated[str, Field(max_length=600)] = ""


class ResumeAnalysisResult(_StrictModel):
    review_summary: Annotated[str, Field(max_length=500)]
    delivery_decision: ResumeDecision
    resume_version: ResumeVersion
    comments: list[ResumeComment] = Field(max_length=8)


def _known_resume_values(resume_text: str) -> list[str]:
    parsed = parse_resume_text(resume_text).to_dict()
    known: list[str] = []
    identifier_keys = {
        "name", "phone", "emails", "email", "wechat", "birth_date",
    }

    def collect(value: object, key: str = "") -> None:
        if isinstance(value, dict):
            for child_key, child in value.items():
                collect(child, str(child_key))
        elif isinstance(value, list):
            for child in value:
                collect(child, key)
        elif isinstance(value, str) and key in identifier_keys:
            text = value.strip()
            if 2 <= len(text) <= 160:
                known.append(text)

    collect(parsed)
    return list(dict.fromkeys(known))


def _result_payload(raw: object) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("简历分析结果格式无效")
    advice = raw.get("advice")
    if not isinstance(advice, dict):
        raise ValueError("简历分析结果格式无效")
    decision = advice.get("delivery_decision")
    version = advice.get("resume_version")
    comments = advice.get("comments")
    if not isinstance(decision, dict) or not isinstance(version, dict) or not isinstance(comments, list):
        raise ValueError("简历分析结果格式无效")

    safe_comments: list[dict[str, Any]] = []
    for item in comments[:8]:
        if not isinstance(item, dict):
            raise ValueError("简历分析结果格式无效")
        rewrite = item.get("rewrite")
        if not isinstance(rewrite, dict):
            rewrite = {}
        safe_comments.append({
            "type": item.get("type", "edit"),
            "priority": item.get("priority", "should"),
            "title": item.get("title", ""),
            "summary": item.get("summary", ""),
            "reason": item.get("reason", ""),
            "actions": item.get("actions", []),
            # Return only the suggested rewrite; never return the source quote or original text.
            "suggested": rewrite.get("suggested", ""),
        })

    bounded = ResumeAnalysisResult(
        review_summary=advice.get("review_summary", ""),
        delivery_decision={
            "decision": decision.get("decision"),
            "label": decision.get("label", ""),
            "reason": decision.get("reason", ""),
        },
        resume_version={
            "suggested_name": version.get("suggested_name", ""),
            "positioning": version.get("positioning", ""),
            "reason": version.get("reason", ""),
        },
        comments=safe_comments,
    )
    payload = bounded.model_dump(mode="json")
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if len(serialized) > MAX_RESULT_CHARS:
        raise ValueError("简历分析结果超过安全长度上限")
    return payload


def resume_analysis(
    args: ResumeAnalysisArgs,
    *,
    sources: Mapping[str, str],
    database_path: Path,
    categories_path: Path,
    llm_config_path: Path,
    privacy_checker: PrivacyChecker,
) -> dict[str, Any]:
    """Analyze only user-message text resolved by the server for this conversation."""
    if len(set(args.source_message_ids)) != len(args.source_message_ids):
        raise ResumeSourceError("简历来源重复，请重新选择会话中的简历消息。")
    selected: list[str] = []
    for message_id in args.source_message_ids:
        content = sources.get(message_id)
        if not isinstance(content, str) or not content.strip():
            raise ResumeSourceError("简历来源无效，请选择当前会话中的用户消息。")
        selected.append(content.strip())
    resume_text = "\n\n".join(selected)
    if len(resume_text) > MAX_RESUME_CHARS:
        raise ValueError("简历内容超过 20,000 字符上限，请缩短后重试。")

    known_values = _known_resume_values(resume_text)
    raw = generate_category_advice(
        category_id=args.category_id,
        resume_text=resume_text,
        jd_matches_path=database_path,
        categories_path=categories_path,
        llm_config_path=llm_config_path,
        privacy_purpose="resume_agent",
    )
    result = _result_payload(raw)
    serialized = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    assert_model_request_safe(serialized, known_values=known_values, purpose="agent_request")
    privacy_checker(serialized)
    return result
