"""Internal pydantic runtime models module."""

from __future__ import annotations

import re

import threading

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping

from dataclasses import dataclass, field

from pathlib import Path

from typing import Any, AsyncGenerator, Literal

from jat.agent.retry_policy import RetryBudget, classify_exception

from jat.privacy import PrivacyError, assert_agent_request_safe

ToolExecutor = Callable[[str, dict[str, Any], dict[str, Any]], dict[str, Any]]

PrivacyChecker = Callable[[str], None]

RetryObserver = Callable[[str, int], None]

ApprovalGate = Callable[[str, str, dict[str, Any]], Awaitable[str]]

ApplicationUpdateExecutor = Callable[[dict[str, str], dict[str, Any]], dict[str, Any]]

JobMarkExecutor = Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]

JDImportExecutor = Callable[[dict[str, Any], dict[str, Any], str], dict[str, Any]]

SyncStarter = Callable[[str, dict[str, Any], dict[str, Any]], dict[str, Any]]

SyncStatusReader = Callable[[str], dict[str, Any] | None]

CompanyArchiveExecutor = Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]

EventType = Literal[
    "assistant.delta",
    "tool.started",
    "tool.completed",
    "tool.failed",
    "approval.requested",
    "plan.updated",
    "task.step",
    "question.required",
    "assistant.message",
    "run.completed",
    "run.failed",
    "run.awaiting_input",
]

@dataclass(frozen=True)
class AgentEvent:
    """Transport-neutral event containing only allowlisted display data."""

    type: EventType
    conversation_id: str
    run_id: str
    seq: int
    task_id: str | None = None
    text: str | None = None
    tool_name: str | None = None
    tool_call_id: str | None = None
    background_job_id: str | None = None
    error_code: str | None = None
    approval_id: str | None = None
    approval_target: str | None = None
    approval_change: str | None = None
    approval_expires_at: str | None = None
    question_id: str | None = None
    plan_steps: list[dict[str, str]] | None = None
    step_id: str | None = None
    step_state: str | None = None

    def as_dict(self) -> dict[str, str]:
        return {
            key: value
            for key, value in {
                "schema_version": 1,
                "type": self.type,
                "conversation_id": self.conversation_id,
                "run_id": self.run_id,
                "seq": self.seq,
                "event_id": f"{self.run_id}:{self.seq}",
                "task_id": self.task_id,
                "text": self.text,
                "tool_name": self.tool_name,
                "tool_call_id": self.tool_call_id,
                "background_job_id": self.background_job_id,
                "error_code": self.error_code,
                "approval_id": self.approval_id,
                "approval_target": self.approval_target,
                "approval_change": self.approval_change,
                "approval_expires_at": self.approval_expires_at,
                "question_id": self.question_id,
                "plan_steps": self.plan_steps,
                "step_id": self.step_id,
                "step_state": self.step_state,
            }.items()
            if value is not None
        }

@dataclass
class ApplicationSearchDeps:
    """Per-run dependencies; construct a new instance for each run."""

    database_path: Path
    job_catalog_path: Path | None = None
    job_marks_path: Path | None = None
    diagnostics_path: Path | None = None
    resume_sources: Mapping[str, str] = field(default_factory=dict)
    resume_analysis_allowed: bool = False
    jd_sources: Mapping[str, str] = field(default_factory=dict)
    jd_import_allowed: bool = False
    resume_categories_path: Path | None = None
    resume_llm_config_path: Path | None = None
    resume_analysis_call_count: int = 0
    pending_question: str | None = None
    current_user_request: str | None = None
    recommendation_target_label: str = ""
    recommendation_target_job_titles: tuple[str, ...] = ()
    tool_context: Mapping[str, Any] = field(default_factory=dict)
    tool_executor: ToolExecutor | None = None
    application_update_executor: ApplicationUpdateExecutor | None = None
    job_mark_executor: JobMarkExecutor | None = None
    jd_import_executor: JDImportExecutor | None = None
    sync_starter: SyncStarter | None = None
    sync_status_reader: SyncStatusReader | None = None
    company_archive_executor: CompanyArchiveExecutor | None = None
    approval_gate: ApprovalGate | None = None
    privacy_checker: PrivacyChecker = assert_agent_request_safe
    successful_results: list[dict[str, Any]] = field(default_factory=list)
    successful_result_names: list[str] = field(default_factory=list)
    successful_tool_call_ids: set[str] = field(default_factory=set)
    successful_updates: list[dict[str, Any]] = field(default_factory=list)
    successful_job_marks: list[dict[str, Any]] = field(default_factory=list)
    successful_jd_imports: list[dict[str, Any]] = field(default_factory=list)
    successful_sync_jobs: list[dict[str, Any]] = field(default_factory=list)
    successful_archives: list[dict[str, Any]] = field(default_factory=list)
    retry_budget: RetryBudget = field(default_factory=RetryBudget)
    retry_observer: RetryObserver | None = None
    retry_count: int = 0
    planned_read_only: bool = False
    recommendation_detail_plan: bool = False
    recommendation_attempted: bool = False
    recommendation_done: bool = False
    recommendation_empty: bool = False
    recommended_job_id: str | None = None
    job_detail_attempted: bool = False
    job_detail_done: bool = False
    failure_code: str | None = None
    tool_call_count: int = 0
    counted_tool_call_ids: set[str] = field(default_factory=set)
    read_tool_call_count: int = 0
    call_lock: threading.Lock = field(default_factory=threading.Lock)

    def context(self) -> dict[str, Any]:
        # A caller cannot redirect a read to an arbitrary path through tool_context.
        fixed = {"database": str(self.database_path)}
        if self.job_catalog_path is not None:
            fixed["job_catalog"] = str(self.job_catalog_path)
        if self.job_marks_path is not None:
            fixed["job_marks"] = str(self.job_marks_path)
        if self.diagnostics_path is not None:
            fixed["diagnostics"] = str(self.diagnostics_path)
        return {**self.tool_context, **fixed}

class RuntimeFault(RuntimeError):
    """Safe runtime category; never stores prompt, arguments, or result content."""

    def __init__(self, error_code: str) -> None:
        self.error_code = error_code
        super().__init__(error_code)

_RUN_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")

_APPLICATION_INTENT_STATUSES = {"待确认", "需要处理"}

_MAX_COMPANY_CHARS = 300

_MAX_JOB_TITLE_CHARS = 200

_MAX_READ_TOOL_CALLS_PER_RUN = 8

_READ_TOOL_NAMES = {"applications_search", "jobs_search", "jobs_recommend", "job_detail", "diagnostics_summary", "resume_analysis", "sync_status"}
