"""Server-side gate for sending current-session résumé content to its analyzer."""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence


_DIRECT_REQUEST = re.compile(
    r"^\s*(?:(?:请(?:你)?(?:帮我)?|帮我|麻烦(?:你)?|我想(?:请你)?|能否(?:帮我)?|可以(?:帮我)?)\s*)?"
    r"(?:分析|评估|优化|点评|审阅|检查|看看|看一下|修改建议)(?:一下|下)?"
    r"(?:这份|我的|当前|下面的|以下)?简历(?:\s|[：:，,。！？!]|$)"
)
_NOUN_REQUEST = re.compile(
    r"^\s*(?:(?:请(?:你)?(?:帮我)?|帮我|麻烦(?:你)?|我想(?:请你)?|能否(?:帮我)?|可以(?:帮我)?)\s*)?"
    r"(?:做|给我|提供)简历(?:分析|评估|优化建议|修改建议)(?:\s|[：:，,。！？!]|$)"
)


def explicitly_requests_resume_analysis(message: str) -> bool:
    """Check only the user's instruction prefix, never the résumé body below it."""
    if not isinstance(message, str):
        return False
    first_line = message.splitlines()[0][:256] if message else ""
    normalized = first_line.strip()
    if normalized == "简历分析":
        return message.strip() == "简历分析"
    if normalized.startswith("简历分析"):
        return False
    return bool(_DIRECT_REQUEST.search(first_line) or _NOUN_REQUEST.search(first_line))


def resume_analysis_requested_for_task(current_message: str, original_task_message: str | None = None) -> bool:
    """Carry an explicit request through a server-validated clarification continuation."""
    return explicitly_requests_resume_analysis(current_message) or (
        isinstance(original_task_message, str)
        and explicitly_requests_resume_analysis(original_task_message)
    )


def user_message_sources(messages: Sequence[Mapping[str, object]], *, allowed: bool) -> dict[str, str]:
    """Build a bounded source map from this conversation's user messages only."""
    if not allowed:
        return {}
    sources: dict[str, str] = {}
    for message in messages:
        message_id = message.get("message_id")
        content = message.get("content")
        if (message.get("role") == "user" and isinstance(message_id, str) and 1 <= len(message_id) <= 100
                and not message_id.casefold().startswith(("summary-", "generated-", "assistant-"))
                and isinstance(content, str) and content.strip()):
            sources[message_id] = content
    return dict(list(sources.items())[-50:])
