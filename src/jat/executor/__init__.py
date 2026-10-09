"""Shared execution and diagnostics API for every JAT feature."""
from jat.executor.context import current_operation, diagnosed, operation, record_exception, record_issue, record_step, stage
from jat.executor.diagnostics import DiagnosticError, IssueSpec

__all__ = ["DiagnosticError", "IssueSpec", "current_operation", "operation", "stage",
           "record_issue", "record_exception", "record_step", "diagnosed"]
