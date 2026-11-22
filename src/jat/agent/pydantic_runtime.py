"""Compatibility facade for the Agent runtime public API."""
from __future__ import annotations

from jat.agent.pydantic_runtime_models import (
    ToolExecutor,
    PrivacyChecker,
    RetryObserver,
    ApprovalGate,
    ApplicationUpdateExecutor,
    JobMarkExecutor,
    JDImportExecutor,
    SyncStarter,
    SyncStatusReader,
    CompanyArchiveExecutor,
    EventType,
    AgentEvent,
    ApplicationSearchDeps,
    RuntimeFault,
    _RUN_ID,
    _APPLICATION_INTENT_STATUSES,
    _MAX_COMPANY_CHARS,
    _MAX_JOB_TITLE_CHARS,
    _MAX_READ_TOOL_CALLS_PER_RUN,
    _READ_TOOL_NAMES,
)
from jat.agent.pydantic_runtime_privacy import (
    PrivacyCheckedModel,
)
from jat.agent.pydantic_runtime_rendering import (
    _render_search_answer,
    _requests_application_history,
    _is_capabilities_question,
    _render_capabilities_answer,
    _requested_job_location,
    _safe_job_url,
    _job_apply_href,
    _markdown_plain_text,
    _render_read_answer,
    _text_chunks,
    _requests_recommendation_then_details,
    _is_clear_clarification,
    _ambiguous_job_action_question,
    _render_intent_update_answer,
)
from jat.agent.pydantic_runtime_tools import (
    _run_read_tool,
    build_applications_agent,
)
from jat.agent.pydantic_runtime_stream import (
    _validate_intent_update_args,
    _validate_intent_update_result,
    _public_call_id,
    stream_applications_run,
)
