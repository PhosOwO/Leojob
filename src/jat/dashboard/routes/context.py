"""Typed runtime dependencies passed from the dashboard handler to route modules."""
from __future__ import annotations

from dataclasses import dataclass
import threading
from _thread import LockType
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Protocol, TypedDict

from jat.agent.file_store import ConversationFileStore
from jat.agent.state_store import AgentStateStore
from jat.agent.sync_job_store import SyncJobStore
from jat.sync.cancellation import SyncCancellationToken
from jat.sync.workbook import SyncSummary

if TYPE_CHECKING:
    from pydantic_ai import Agent

    from jat.agent.pydantic_runtime_models import ApplicationSearchDeps
    from jat.resume.llm import LlmConfig


class AuditAgentEvent(Protocol):
    def __call__(self, request_id: str, task_id: str, event: str, **fields: object) -> None: ...


class BuildQueryAgent(Protocol):
    def __call__(self, config: LlmConfig) -> Agent[ApplicationSearchDeps, str]: ...


class IntegrateSavedCapture(Protocol):
    def __call__(
        self,
        *,
        company_key: str,
        captures_dir: Path,
        sessions_path: Path,
        database_path: Path,
        llm_config_path: Path | None = None,
    ) -> dict[str, object]: ...


class RunSyncJob(Protocol):
    def __call__(
        self,
        store_job_id: str,
        *,
        dashboard_job_id: str | None = None,
        record_uuid: str | None = None,
        total_records: int = 0,
        total_companies: int = 0,
        cancellation_token: SyncCancellationToken | None = None,
    ) -> None: ...


class SyncDatabase(Protocol):
    def __call__(
        self,
        *,
        database_path: Path,
        sessions_path: Path,
        captures_dir: Path,
        record_uuid: str | None = None,
        dry_run: bool = False,
        cancellation_token: SyncCancellationToken | None = None,
    ) -> SyncSummary: ...


class DashboardTable(TypedDict):
    rows: list[list[str]]
    row_uuids: list[str]
    query_enabled: list[bool]


@dataclass(frozen=True, slots=True)
class DashboardRequestContext:
    """Explicit handler configuration, runtime state, and replaceable seams."""

    _audit_length_bucket: Callable[[int], str]
    _audit_model_label: Callable[[str], str]
    _intent_update_digest: Callable[[dict[str, str]], str]
    _task_effect_flags: Callable[[dict[str, object]], tuple[bool, bool]]
    _validated_resume_fill_profile: Callable[[object], dict[str, object]]
    active_v2_approvals: dict[str, dict[str, object]]
    active_v2_conversations: set[str]
    active_v2_lock: LockType
    active_v2_tasks: dict[str, threading.Event]
    agent_state_store: AgentStateStore | None
    audit_agent_event: AuditAgentEvent
    build_query_agent: BuildQueryAgent
    captures_dir: Path
    conversation_store: ConversationFileStore | None
    database_path: Path
    default_v2_conversation: dict[str, str | None]
    demo_mode: bool
    integrate_saved_capture: IntegrateSavedCapture
    jd_categories_path: Path
    job_catalog_path: Path
    job_marks_path: Path
    llm_config_path: Path
    opportunities_path: Path | None
    opportunities_sheet: str | None
    read_dashboard_table: Callable[[], DashboardTable]
    run_sync_job: RunSyncJob
    sessions_path: Path
    sync_job_store: SyncJobStore | None
    sync_database: SyncDatabase
    sync_jobs: dict[str, dict[str, object]]
    sync_jobs_lock: LockType
    sync_worker_cancellations: dict[str, SyncCancellationToken]
    sync_workers_lock: LockType
    sync_workers_started: set[str]
