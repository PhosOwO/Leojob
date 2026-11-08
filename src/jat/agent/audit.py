"""Allowlisted, local-only audit records for Agent task execution."""
from __future__ import annotations

import json
import re
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from jat.executor.diagnostics.store import default_directory


_LOCK = threading.Lock()
_UUID = re.compile(r"[0-9a-fA-F-]{36}\Z")
_CALL_ID = _UUID
_TOOL_FIELDS: dict[str, frozenset[str]] = {
    "applications_search": frozenset({"query", "status", "limit"}),
    "jobs_search": frozenset({"query", "industry", "limit"}),
    "jobs_recommend": frozenset({"query", "industry", "location", "limit"}),
    "job_detail": frozenset({"job_id"}),
    "diagnostics_summary": frozenset({"since"}),
    "resume_analysis": frozenset({"category_id", "resume_text"}),
    "start_batch_sync": frozenset(),
    "sync_status": frozenset({"job_id"}),
    "company_status_query": frozenset({"record_uuid"}),
    "application_tracking_update": frozenset({"intent_id", "status", "detail"}),
    "application_archive": frozenset({"record_uuid"}),
    "job_mark_update": frozenset({"job_id", "mark"}),
    "jd_import": frozenset({"record_uuid", "text"}),
}
_EVENTS = frozenset({
    "request.accepted", "task.state", "task.terminal", "confirmation.required", "confirmation.resolved",
    "tool.started", "tool.effect_started", "tool.completed", "tool.failed", "tool.error", "privacy.blocked",
    "tool.validation", "tool.result_forwarded", "tool.result_receipt_forwarded",
    "request.terminal", "request.suspended", "plan.updated", "step.updated", "context.compacted", "retry", "model.configured",
})
_STATES = frozenset({"accepted", "running", "awaiting_confirmation", "awaiting_clarification", "succeeded", "failed", "cancelled", "interrupted"})
_STEP_STATES = frozenset({"pending", "running", "started", "completed", "failed", "skipped", "awaiting_confirmation"})
_ERROR_CODES = frozenset({
    "model_service", "tool_execution", "privacy_blocked", "user_denied",
    "connection_lost", "result_invalid", "outcome_unknown", "model", "network", "parameter",
    "tool", "privacy", "approval", "result_validation", "cancelled", "agent_run_failed",
})
_RETRY_CATEGORIES = frozenset({"model", "network", "parameter", "tool", "privacy", "approval", "result_validation"})
_COMPACTION_STATES = frozenset({"succeeded", "failed"})
_LENGTH_BUCKETS = frozenset({"0", "1-16", "17-64", "65-256", ">256"})
_SAFE_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}\Z")
_SECRET_LABEL = re.compile(r"(?i)(?:^sk-|^api[_-]?key|^bearer|^token[-_:]|[?&](?:key|token)=|^https?://)")
_STEP_ID = re.compile(r"[a-z][a-z0-9_.-]{0,63}\Z")
_STRICT_NEW_EVENT_FIELDS: dict[str, frozenset[str]] = {
    "request.accepted": frozenset({"event", "request_id", "task_id"}),
    "request.terminal": frozenset({"event", "request_id", "task_id", "state", "error_code", "duration_ms"}),
    "request.suspended": frozenset({"event", "request_id", "task_id", "duration_ms"}),
    "plan.updated": frozenset({"event", "request_id", "task_id", "step_count"}),
    "step.updated": frozenset({"event", "request_id", "task_id", "step_id", "state"}),
    "context.compacted": frozenset({
        "event", "request_id", "task_id", "message_count", "input_chars_bucket",
        "summary_chars_bucket", "status",
    }),
    "retry": frozenset({"event", "request_id", "task_id", "category", "attempt"}),
    "model.configured": frozenset({"event", "request_id", "task_id", "model_label", "provider_label", "config_version"}),
}
_REASONS = frozenset({
    "user_cancelled", "user_denied", "model_error", "sdk_aborted", "execution_error", "request_error",
    "runtime_exit", "connection_or_runtime_interrupted", "result_not_delivered", "outcome_unknown",
})
# runtime_result_validated is the Runtime/application-side check, not a browser ACK.
_VALIDATION_CODES = frozenset({
    "privacy_scan_passed", "privacy_scan_failed", "application_schema_passed", "application_schema_failed",
    "result_json_invalid", "runtime_result_validated", "not_applicable",
})
_PRIVACY_CATEGORIES = frozenset({
    "phone", "email", "identity_number", "birth_date", "social_account", "address",
    "person_name", "url_identifier", "known_value", "checker_unavailable", "unknown",
})
_PRIVACY_PURPOSES = frozenset({"strict", "resume", "job_content", "agent_request"})
_MAX_DAILY_BYTES = 8 * 1024 * 1024
_MAX_LINE_BYTES = 4096
_RETENTION_DAYS = 30


def _safe_id(value: object, pattern: re.Pattern[str]) -> str | None:
    text = value if isinstance(value, str) else ""
    if not pattern.fullmatch(text):
        return None
    try:
        return text if str(UUID(text)) == text.lower() else None
    except ValueError:
        return None


def _length_bucket(length: int) -> str:
    if length <= 0:
        return "0"
    if length <= 16:
        return "1-16"
    if length <= 64:
        return "17-64"
    if length <= 256:
        return "65-256"
    return ">256"


def _safe_label(value: object) -> bool:
    return (
        isinstance(value, str)
        and bool(_SAFE_LABEL.fullmatch(value))
        and not _SECRET_LABEL.search(value)
    )


def sanitize_parameter_summary(tool_name: object, summary: object) -> list[dict[str, str]]:
    """Validate a Runtime-created summary; never accept parameter values here."""
    if not isinstance(tool_name, str) or tool_name not in _TOOL_FIELDS or not isinstance(summary, list):
        return []
    result: list[dict[str, str]] = []
    allowed_types = {"string", "integer", "number", "boolean", "object", "array", "null", "unknown"}
    allowed_length_buckets = {"0", "1-16", "17-64", "65-256", ">256"}
    allowed_count_buckets = {"0", "1-10", "11-100", ">100"}
    for item in summary[:32]:
        if not isinstance(item, dict):
            continue
        field = item.get("field")
        value_type = item.get("type")
        if (not isinstance(field, str) or field not in _TOOL_FIELDS[tool_name] or
                not isinstance(value_type, str) or value_type not in allowed_types):
            continue
        normalized = {"field": field, "type": value_type}
        if value_type == "string":
            bucket = item.get("length_bucket")
            if not isinstance(bucket, str) or bucket not in allowed_length_buckets:
                continue
            normalized["length_bucket"] = bucket
        elif value_type == "array":
            bucket = item.get("count_bucket")
            if not isinstance(bucket, str) or bucket not in allowed_count_buckets:
                continue
            normalized["count_bucket"] = bucket
        result.append(normalized)
    return result


def _cleanup(directory: Path, now: datetime) -> None:
    cutoff = now.date() - timedelta(days=_RETENTION_DAYS)
    # The writer creates at most one file per UTC day. Bound directory work and
    # only consider filenames in the application's own date-based format.
    inspected = 0
    for path in directory.iterdir():
        if inspected >= _RETENTION_DAYS + 2:
            break
        inspected += 1
        if not path.is_file() or not path.name.endswith(".jsonl"):
            continue
        try:
            file_day = date.fromisoformat(path.stem)
        except ValueError:
            continue
        if file_day < cutoff:
            path.unlink(missing_ok=True)


def append_audit_event(record: dict[str, Any], *, directory: Path | None = None,
                       now: datetime | None = None) -> bool:
    """Append a strictly allowlisted record. Return False without raising on I/O errors."""
    event = record.get("event")
    tool = record.get("tool")
    state = record.get("state")
    from_state = record.get("from_state")
    reason = record.get("reason")
    validation = record.get("validation")
    error_code = record.get("error_code")
    duration_ms = record.get("duration_ms")
    if not isinstance(event, str) or event not in _EVENTS:
        return False
    strict_fields = _STRICT_NEW_EVENT_FIELDS.get(event)
    if strict_fields is not None:
        if record.keys() - strict_fields:
            return False
        required = {
            "request.accepted": {"request_id", "task_id"},
            "request.terminal": {"request_id", "task_id", "state"},
            "request.suspended": {"request_id", "task_id"},
            "plan.updated": {"request_id", "task_id", "step_count"},
            "step.updated": {"request_id", "task_id", "step_id", "state"},
            "context.compacted": {
                "request_id", "task_id", "message_count", "input_chars_bucket",
                "summary_chars_bucket", "status",
            },
            "retry": {"request_id", "task_id", "category", "attempt"},
            "model.configured": {"request_id", "task_id", "model_label", "provider_label"},
        }[event]
        if not required.issubset(record):
            return False
    clean: dict[str, object] = {
        "time": (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="milliseconds"),
        "event": event,
    }
    for key in ("request_id", "task_id"):
        safe_value = _safe_id(record.get(key), _UUID)
        if safe_value is None:
            return False
        clean[key] = safe_value
    if tool is not None:
        if not isinstance(tool, str) or tool not in _TOOL_FIELDS:
            return False
        clean["tool"] = tool
    call_id = record.get("call_id")
    if call_id is not None:
        clean_call_id = _safe_id(call_id, _CALL_ID)
        if clean_call_id is None:
            return False
        clean["call_id"] = clean_call_id
    if state is not None:
        allowed_states = _STEP_STATES if event == "step.updated" else _STATES
        if not isinstance(state, str) or state not in allowed_states:
            return False
        clean["state"] = state
    if from_state is not None:
        if not isinstance(from_state, str) or from_state not in _STATES:
            return False
        clean["from_state"] = from_state
    if reason is not None:
        if not isinstance(reason, str) or reason not in _REASONS:
            reason = "execution_error"
        clean["reason"] = reason
    if validation is not None:
        if not isinstance(validation, str) or validation not in _VALIDATION_CODES:
            validation = "not_applicable"
        clean["validation"] = validation
    if error_code is not None:
        if not isinstance(error_code, str) or error_code not in _ERROR_CODES:
            return False
        clean["error_code"] = error_code
    if duration_ms is not None:
        if not isinstance(duration_ms, int) or isinstance(duration_ms, bool) or duration_ms < 0:
            return False
        clean["duration_ms"] = duration_ms
    if event == "request.terminal":
        if state is None:
            return False
        if error_code is not None:
            clean["error_code"] = error_code
    elif event == "request.suspended":
        pass
    elif event == "plan.updated":
        step_count = record.get("step_count")
        if type(step_count) is not int or not 1 <= step_count <= 50:
            return False
        clean["step_count"] = step_count
    elif event == "step.updated":
        step_id = record.get("step_id")
        if not isinstance(step_id, str) or not _STEP_ID.fullmatch(step_id):
            return False
        if state not in _STEP_STATES:
            return False
        clean["step_id"] = step_id
    elif event == "context.compacted":
        message_count = record.get("message_count")
        input_bucket = record.get("input_chars_bucket")
        summary_bucket = record.get("summary_chars_bucket")
        status = record.get("status")
        if type(message_count) is not int or not 1 <= message_count <= 100_000:
            return False
        if (not isinstance(input_bucket, str) or input_bucket not in _LENGTH_BUCKETS
                or not isinstance(summary_bucket, str) or summary_bucket not in _LENGTH_BUCKETS):
            return False
        if not isinstance(status, str) or status not in _COMPACTION_STATES:
            return False
        clean.update({
            "message_count": message_count,
            "input_chars_bucket": input_bucket,
            "summary_chars_bucket": summary_bucket,
            "status": status,
        })
    elif event == "retry":
        category = record.get("category")
        attempt = record.get("attempt")
        if (not isinstance(category, str) or category not in _RETRY_CATEGORIES
                or type(attempt) is not int or not 1 <= attempt <= 3):
            return False
        clean.update({"category": category, "attempt": attempt})
    elif event == "model.configured":
        model_label = record.get("model_label")
        provider_label = record.get("provider_label")
        config_version = record.get("config_version")
        if not _safe_label(model_label) or not _safe_label(provider_label):
            return False
        clean.update({"model_label": model_label, "provider_label": provider_label})
        if config_version is not None:
            if not _safe_label(config_version):
                return False
            clean["config_version"] = config_version
    if event == "privacy.blocked":
        purpose = record.get("purpose")
        if not isinstance(purpose, str) or purpose not in _PRIVACY_PURPOSES:
            return False
        categories = record.get("categories")
        if not isinstance(categories, list):
            return False
        clean_categories = sorted({value for value in categories if isinstance(value, str) and value in _PRIVACY_CATEGORIES})
        if not clean_categories:
            clean_categories = ["unknown"]
        clean["purpose"] = purpose
        clean["categories"] = clean_categories[:12]
    approved = record.get("approved")
    if approved is not None:
        if not isinstance(approved, bool):
            return False
        clean["approved"] = approved
    summary = record.get("parameter_summary")
    if summary is not None:
        clean["parameter_summary"] = sanitize_parameter_summary(tool, summary)
    line = json.dumps(clean, ensure_ascii=True, separators=(",", ":")) + "\n"
    encoded = line.encode("utf-8")
    if len(encoded) > _MAX_LINE_BYTES:
        return False

    target_dir = directory or (default_directory() / "agent-runtime")
    instant = now or datetime.now(timezone.utc)
    file_path = target_dir / f"{instant.astimezone(timezone.utc).date().isoformat()}.jsonl"
    try:
        with _LOCK:
            target_dir.mkdir(parents=True, exist_ok=True)
            _cleanup(target_dir, instant.astimezone(timezone.utc))
            current_size = file_path.stat().st_size if file_path.exists() else 0
            if current_size + len(encoded) > _MAX_DAILY_BYTES:
                return False
            with file_path.open("a", encoding="utf-8", newline="\n") as output:
                output.write(line)
        return True
    except (OSError, ValueError, TypeError):
        return False
