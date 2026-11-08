"""Pure error classification and bounded retry policy for Agent runs.

This module intentionally accepts only error codes and tool risk labels. It never
accepts prompts, tool arguments, results, or user identifiers, so retry decisions
cannot accidentally persist sensitive payloads.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pydantic_ai.exceptions import ModelAPIError, ModelConnectionError, ToolFailedError


ERROR_CATEGORIES = frozenset({
    "model", "network", "parameter", "tool", "privacy", "approval",
    "result_validation", "cancelled", "outcome_unknown", "connection_lost",
    "agent_run_failed",
})

# Only failures known to be transient and safe for a read-only operation are
# eligible. Unknown SDK/provider errors deliberately remain non-retryable.
_TRANSIENT_NETWORK_CODES = frozenset({
    "network", "network_timeout", "request_timeout", "timeout", "temporary_network", "tool_busy",
})
_ERROR_MAP = {
    "model": "model", "model_error": "model", "model_service": "model",
    "network": "network", "network_timeout": "network", "request_timeout": "network",
    "timeout": "network", "temporary_network": "network",
    "tool_busy": "tool",
    "connection_lost": "connection_lost",
    "parameter": "parameter", "parameter_invalid": "parameter", "input_invalid": "parameter",
    "tool": "tool", "tool_error": "tool", "tool_execution": "tool", "tool_unavailable": "tool",
    "tool_failed": "tool", "unsupported_tool": "tool", "unsupported_deferred_call": "tool",
    "multiple_queries_not_supported": "tool", "multiple_tool_calls_not_supported": "tool",
    "privacy": "privacy", "privacy_blocked": "privacy",
    "approval": "approval", "approval_required": "approval", "approval_rejected": "approval",
    "approval_expired": "approval", "approval_unavailable": "approval", "user_denied": "approval",
    "clarification_required": "parameter", "input_invalid": "parameter",
    "result_validation": "result_validation", "result_invalid": "result_validation",
    "cancelled": "cancelled", "outcome_unknown": "outcome_unknown",
    "agent_run_failed": "agent_run_failed",
    "privacy_check_failed": "privacy", "result_without_tool_evidence": "result_validation",
}


def classify_error(error_code: str | None) -> str:
    """Map a safe runtime code to the stable persisted error category."""
    if not isinstance(error_code, str):
        return "agent_run_failed"
    return _ERROR_MAP.get(error_code, "agent_run_failed")


def classify_exception(exc: BaseException) -> str:
    """Classify known SDK exception types without inspecting potentially sensitive text."""
    if isinstance(exc, ModelConnectionError):
        return "network"
    if isinstance(exc, ModelAPIError):
        return "model"
    if isinstance(exc, ToolFailedError):
        return "tool"
    return "agent_run_failed"


@dataclass
class RetryBudget:
    """Mutable per-run counter; callers create one instance per run."""

    max_total_retries: int = 3
    max_same_failure_retries: int = 3
    retries_used: int = 0
    _retries_by_code: dict[str, int] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if (type(self.max_total_retries) is not int or self.max_total_retries < 0
                or type(self.max_same_failure_retries) is not int or self.max_same_failure_retries < 0
                or type(self.retries_used) is not int or self.retries_used < 0
                or self.retries_used > self.max_total_retries):
            raise ValueError("重试预算必须是非负整数，且已用量不能超过总预算。")

    def try_consume(self, error_code: str | None, tool_risk: str) -> bool:
        """Consume one retry only for an explicitly transient read-only failure."""
        code = error_code if isinstance(error_code, str) else ""
        if (code not in _TRANSIENT_NETWORK_CODES or tool_risk != "read_only"
                or self.retries_used >= self.max_total_retries
                or self._retries_by_code.get(code, 0) >= self.max_same_failure_retries):
            return False
        self.retries_used += 1
        self._retries_by_code[code] = self._retries_by_code.get(code, 0) + 1
        return True
