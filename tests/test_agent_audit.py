from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from jat.agent.audit import append_audit_event


REQUEST_ID = "11111111-1111-4111-8111-111111111111"
TASK_ID = "22222222-2222-4222-8222-222222222222"
CALL_ID = "33333333-3333-4333-8333-333333333333"
NOW = datetime(2026, 11, 7, 12, tzinfo=timezone.utc)


@pytest.mark.parametrize("record,expected", [
    ({"event": "request.accepted"}, {"event": "request.accepted"}),
    ({"event": "request.terminal", "state": "failed", "error_code": "network"},
     {"event": "request.terminal", "state": "failed", "error_code": "network"}),
    ({"event": "request.terminal", "state": "awaiting_clarification", "duration_ms": 245},
     {"event": "request.terminal", "state": "awaiting_clarification", "duration_ms": 245}),
    ({"event": "request.suspended", "duration_ms": 245},
     {"event": "request.suspended", "duration_ms": 245}),
    ({"event": "plan.updated", "step_count": 2}, {"event": "plan.updated", "step_count": 2}),
    ({"event": "step.updated", "step_id": "search_applications", "state": "completed"},
     {"event": "step.updated", "step_id": "search_applications", "state": "completed"}),
    ({"event": "context.compacted", "message_count": 12, "input_chars_bucket": ">256",
      "summary_chars_bucket": "65-256", "status": "succeeded"},
     {"event": "context.compacted", "message_count": 12, "input_chars_bucket": ">256",
      "summary_chars_bucket": "65-256", "status": "succeeded"}),
    ({"event": "context.compacted", "message_count": 12, "input_chars_bucket": ">256",
      "summary_chars_bucket": "0", "status": "failed"},
     {"event": "context.compacted", "message_count": 12, "input_chars_bucket": ">256",
      "summary_chars_bucket": "0", "status": "failed"}),
    ({"event": "retry", "category": "network", "attempt": 3},
     {"event": "retry", "category": "network", "attempt": 3}),
    ({"event": "model.configured", "model_label": "gpt-4o-mini", "provider_label": "openai-compatible",
      "config_version": "pydantic-ai-2.66.0"},
     {"event": "model.configured", "model_label": "gpt-4o-mini", "provider_label": "openai-compatible",
      "config_version": "pydantic-ai-2.66.0"}),
])
def test_new_events_serialize_only_their_strict_allowlisted_fields(
    tmp_path: Path, record: dict[str, object], expected: dict[str, object],
) -> None:
    full_record = {"request_id": REQUEST_ID, "task_id": TASK_ID, **record}
    assert append_audit_event(full_record, directory=tmp_path, now=NOW)
    row = json.loads((tmp_path / "2026-11-07.jsonl").read_text(encoding="utf-8"))
    assert row["request_id"] == REQUEST_ID
    assert row["task_id"] == TASK_ID
    for key, value in expected.items():
        assert row[key] == value
    assert not ({"prompt", "result", "exception", "api_key", "base_url"} & row.keys())


@pytest.mark.parametrize("record", [
    {"event": "request.accepted", "source": "browser"},
    {"event": "context.compacted", "message_count": 1, "input_chars_bucket": "17-64",
     "summary_chars_bucket": "1-16", "status": "succeeded", "summary": "private text"},
    {"event": "retry", "category": "network", "attempt": 1, "exception": "private error"},
    {"event": "model.configured", "model_label": "model", "provider_label": "provider",
     "api_key": "sk-secret"},
])
def test_new_event_rejects_unlisted_fields(tmp_path: Path, record: dict[str, object]) -> None:
    assert not append_audit_event({"request_id": REQUEST_ID, "task_id": TASK_ID, **record}, directory=tmp_path, now=NOW)
    assert not list(tmp_path.glob("*.jsonl"))


@pytest.mark.parametrize("record", [
    {"event": "plan.updated", "step_count": True},
    {"event": "plan.updated", "step_count": 51},
    {"event": "step.updated", "step_id": "../secret", "state": "completed"},
    {"event": "step.updated", "step_id": "valid_step", "state": "approved"},
    {"event": "context.compacted", "message_count": 0, "input_chars_bucket": "1-16",
     "summary_chars_bucket": "1-16", "status": "succeeded"},
    {"event": "retry", "category": "network", "attempt": 4},
    {"event": "model.configured", "model_label": "https://host/key", "provider_label": "provider"},
    {"event": "model.configured", "model_label": "model", "provider_label": "sk-plaintext-key"},
])
def test_new_event_rejects_invalid_values(tmp_path: Path, record: dict[str, object]) -> None:
    assert not append_audit_event({"request_id": REQUEST_ID, "task_id": TASK_ID, **record}, directory=tmp_path, now=NOW)
    assert not list(tmp_path.glob("*.jsonl"))


def test_new_event_requires_uuid_correlation_ids(tmp_path: Path) -> None:
    assert not append_audit_event({
        "event": "request.accepted", "request_id": "request-1", "task_id": TASK_ID,
    }, directory=tmp_path, now=NOW)
    assert not list(tmp_path.glob("*.jsonl"))


def test_legacy_event_still_drops_unknown_sensitive_fields(tmp_path: Path) -> None:
    assert append_audit_event({
        "event": "tool.started", "request_id": REQUEST_ID, "task_id": TASK_ID,
        "tool": "applications_search", "call_id": CALL_ID,
        "prompt": "private prompt", "api_key": "sk-test-private", "raw_arguments": "secret",
    }, directory=tmp_path, now=NOW)
    content = (tmp_path / "2026-11-07.jsonl").read_text(encoding="utf-8")
    row = json.loads(content)
    assert row["tool"] == "applications_search"
    assert row["call_id"] == CALL_ID
    assert all(secret not in content for secret in ("private prompt", "sk-test-private", "raw_arguments"))


def test_retention_and_daily_size_limits_apply_to_new_events(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from jat.agent import audit

    old_day = (NOW - timedelta(days=audit._RETENTION_DAYS + 1)).date().isoformat()
    (tmp_path / f"{old_day}.jsonl").write_text("stale\n", encoding="utf-8")
    record = {"event": "request.accepted", "request_id": REQUEST_ID, "task_id": TASK_ID}
    assert append_audit_event(record, directory=tmp_path, now=NOW)
    assert not (tmp_path / f"{old_day}.jsonl").exists()

    monkeypatch.setattr(audit, "_MAX_DAILY_BYTES", 1)
    assert not append_audit_event(record, directory=tmp_path, now=NOW)
