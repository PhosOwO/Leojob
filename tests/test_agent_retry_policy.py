import pytest

from pydantic_ai.exceptions import ModelAPIError, ModelConnectionError, ToolFailedError
from pydantic_ai.messages import ToolReturnPart

from jat.agent.retry_policy import ERROR_CATEGORIES, RetryBudget, classify_error, classify_exception


@pytest.mark.parametrize(("raw", "expected"), [
    ("model_service", "model"),
    ("network_timeout", "network"),
    ("input_invalid", "parameter"),
    ("multiple_queries_not_supported", "tool"),
    ("privacy_check_failed", "privacy"),
    ("approval_expired", "approval"),
    ("result_without_tool_evidence", "result_validation"),
    ("cancelled", "cancelled"),
    ("outcome_unknown", "outcome_unknown"),
    ("connection_lost", "connection_lost"),
    ("unexpected_sdk_error", "agent_run_failed"),
    (None, "agent_run_failed"),
])
def test_error_codes_map_to_stable_allowlisted_categories(raw, expected):
    assert classify_error(raw) == expected
    assert classify_error(raw) in ERROR_CATEGORIES


def test_sdk_exceptions_are_classified_by_type_without_exposing_error_text():
    assert classify_exception(ModelConnectionError("model", "secret request detail")) == "network"
    assert classify_exception(ModelAPIError("model", "secret response detail")) == "model"
    tool_error = ToolFailedError(ToolReturnPart(tool_name="lookup", content="secret tool detail"))
    assert classify_exception(tool_error) == "tool"
    assert classify_exception(ValueError("private input")) == "agent_run_failed"


def test_retry_budget_allows_three_transient_retries_per_failure_by_default():
    budget = RetryBudget()
    assert budget.try_consume("network_timeout", "read_only") is True
    assert budget.try_consume("network_timeout", "read_only") is True
    assert budget.try_consume("network_timeout", "read_only") is True
    assert budget.try_consume("network_timeout", "read_only") is False
    assert budget.retries_used == 3


def test_retry_budget_caps_total_retries_across_distinct_transient_codes():
    budget = RetryBudget(max_total_retries=2)
    assert budget.try_consume("network_timeout", "read_only") is True
    assert budget.try_consume("request_timeout", "read_only") is True
    assert budget.try_consume("temporary_network", "read_only") is False
    assert budget.retries_used == 2


@pytest.mark.parametrize("error_code", [
    "model_service", "parameter_invalid", "tool_error", "privacy_blocked",
    "approval_rejected", "approval_expired", "result_validation", "cancelled",
    "outcome_unknown", "connection_lost", "unknown_error",
])
def test_non_transient_errors_are_not_retried(error_code):
    budget = RetryBudget()
    assert budget.try_consume(error_code, "read_only") is False
    assert budget.retries_used == 0


@pytest.mark.parametrize("risk", ["side_effect", "unknown", "read_write"])
def test_transient_failure_is_never_retried_for_non_read_only_tool(risk):
    budget = RetryBudget()
    assert budget.try_consume("network_timeout", risk) is False
    assert budget.retries_used == 0


@pytest.mark.parametrize("kwargs", [
    {"max_total_retries": -1},
    {"max_same_failure_retries": -1},
    {"max_total_retries": True},
    {"retries_used": 4},
])
def test_invalid_budget_configuration_is_rejected(kwargs):
    with pytest.raises(ValueError):
        RetryBudget(**kwargs)
