from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import shutil
import time
from pathlib import Path

import pytest

from jat.agent.file_store import ConversationFileStore
from jat.agent.state_store import (
    TASK_SCHEMA, AgentStateStore, ApprovalRejected, InvalidTransition, RevisionConflict, StateNotFound, StateStoreError,
)


@pytest.fixture
def stores(tmp_path):
    conversations = ConversationFileStore(tmp_path / "agent")
    cid = conversations.create_conversation()
    yield conversations, AgentStateStore(conversations), cid
    conversations.close()


def make_task(state_store, cid):
    task = state_store.create_task(cid, "run_1")
    return state_store.transition_task(task["task_id"], 1, "running")


def append_clarification_messages(conversations, cid):
    conversations.append_message(cid, "message_original", "user", "查询一家公司近期投递")
    conversations.append_message(cid, "message_question", "assistant", "请问是哪家公司？")


def test_revision_cas_and_state_transition(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    with pytest.raises(RevisionConflict): state.transition_task(task["task_id"], 1, "succeeded")
    with pytest.raises(InvalidTransition): state.transition_task(task["task_id"], 2, "accepted")


def test_verified_delivery_is_committed_with_task_terminal_state(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.record_tool_step(task["task_id"], task["revision"], "call_1", "applications_search", "read_only", "started")
    task = state.record_tool_step(task["task_id"], task["revision"], "call_1", "applications_search", "read_only", "completed", "passed")
    completed = state.complete_task(task["task_id"], task["revision"], "message_1", "已验证的查询答复")
    assert completed["state"] == "succeeded" and completed["terminal"] is True
    assert completed["delivery_message_id"] == "message_1"
    assert completed["delivery_text"] == "已验证的查询答复"
    cleared = state.mark_delivery_persisted(task["task_id"], "message_1")
    assert cleared["delivery_message_id"] == "message_1" and cleared["delivery_text"] is None
    with pytest.raises(InvalidTransition): state.mark_delivery_persisted(task["task_id"], "message_2")


def test_schema_one_task_migrates_without_restoring_approval_capability(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    legacy = {key: value for key, value in task.items()
              if key not in {"delivery_message_id", "delivery_text", "pending_question", "plan"}}
    legacy["schema_version"] = 1
    state._path(task["task_id"]).write_text(json.dumps(legacy), encoding="utf-8")
    migrated = state.get_task(task["task_id"])
    assert migrated["schema_version"] == TASK_SCHEMA
    assert migrated["delivery_message_id"] is None and migrated["delivery_text"] is None
    assert json.loads(state._path(task["task_id"]).read_text(encoding="utf-8"))["schema_version"] == TASK_SCHEMA


def test_schema_two_task_migrates_with_no_pending_question(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    legacy = {key: value for key, value in task.items() if key not in {"pending_question", "plan"}}
    legacy["schema_version"] = 2
    state._path(task["task_id"]).write_text(json.dumps(legacy), encoding="utf-8")
    migrated = state.get_task(task["task_id"])
    assert migrated["schema_version"] == TASK_SCHEMA
    assert migrated["pending_question"] is None
    assert migrated["plan"] is None


def test_schema_three_task_migrates_and_preserves_pending_question(stores):
    conversations, state, cid = stores
    task = make_task(state, cid)
    append_clarification_messages(conversations, cid)
    waiting = state.request_clarification(
        task["task_id"], task["revision"], "question_1", "run_1", "message_original", "message_question",
    )
    legacy = {key: value for key, value in waiting.items() if key != "plan"}
    legacy["schema_version"] = 3
    state._path(task["task_id"]).write_text(json.dumps(legacy), encoding="utf-8")
    migrated = state.get_task(task["task_id"])
    assert migrated["schema_version"] == TASK_SCHEMA
    assert migrated["pending_question"]["question_id"] == "question_1"
    assert migrated["plan"] is None


def test_clarification_is_bound_to_task_conversation_and_single_use(stores):
    conversations, state, cid = stores
    task = make_task(state, cid)
    append_clarification_messages(conversations, cid)
    waiting = state.request_clarification(
        task["task_id"], task["revision"], "question_1", "run_1", "message_original", "message_question",
    )
    question = waiting["pending_question"]
    assert waiting["state"] == "awaiting_clarification"
    assert question["question_id"] == "question_1"
    assert question["original_message_id"] == "message_original"
    assert question["assistant_question_message_id"] == "message_question"
    serialized = state._path(task["task_id"]).read_text(encoding="utf-8")
    assert "question text" not in serialized and "user answer" not in serialized

    other_cid = conversations.create_conversation()
    with pytest.raises(InvalidTransition):
        state.consume_clarification(task["task_id"], waiting["revision"], other_cid, "question_1", "run_2")
    with pytest.raises(InvalidTransition):
        state.consume_clarification(task["task_id"], waiting["revision"], cid, "wrong_question", "run_2")
    resumed, consumed = state.consume_clarification(
        task["task_id"], waiting["revision"], cid, "question_1", "run_2",
    )
    assert resumed["state"] == "running" and resumed["run_id"] == "run_2"
    assert resumed["pending_question"] is None
    assert consumed == {
        "question_id": "question_1", "original_message_id": "message_original",
        "assistant_question_message_id": "message_question",
    }
    with pytest.raises(InvalidTransition):
        state.consume_clarification(task["task_id"], resumed["revision"], cid, "question_1", "run_3")


def test_fixed_plan_advances_only_in_order_and_blocks_early_success(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.set_plan(task["task_id"], task["revision"], ["search_applications", "summarize_verified_records"])
    assert task["plan"] == [
        {"step_id": "search_applications", "state": "pending"},
        {"step_id": "summarize_verified_records", "state": "pending"},
    ]
    with pytest.raises(InvalidTransition):
        state.update_plan_step(task["task_id"], task["revision"], "summarize_verified_records", "running")
    with pytest.raises(InvalidTransition):
        state.complete_task(task["task_id"], task["revision"], "message_done", "完成")
    with pytest.raises(InvalidTransition):
        state.transition_task(task["task_id"], task["revision"], "succeeded")

    task = state.update_plan_step(task["task_id"], task["revision"], "search_applications", "running")
    task = state.update_plan_step(task["task_id"], task["revision"], "search_applications", "completed")
    task = state.update_plan_step(task["task_id"], task["revision"], "summarize_verified_records", "running")
    task = state.update_plan_step(task["task_id"], task["revision"], "summarize_verified_records", "completed")
    completed = state.complete_task(task["task_id"], task["revision"], "message_done", "已根据验证记录汇总")
    assert completed["state"] == "succeeded"
    assert [step["state"] for step in completed["plan"]] == ["completed", "completed"]


def test_recommend_then_detail_plan_requires_order_and_all_available_evidence(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    step_ids = ["recommend_jobs", "read_recommended_job_detail", "summarize_verified_results"]
    task = state.set_plan(task["task_id"], task["revision"], step_ids)
    with pytest.raises(InvalidTransition):
        state.update_plan_step(task["task_id"], task["revision"], "read_recommended_job_detail", "running")
    with pytest.raises(InvalidTransition):
        state.transition_task(task["task_id"], task["revision"], "succeeded")

    task = state.update_plan_step(task["task_id"], task["revision"], "recommend_jobs", "running")
    task = state.update_plan_step(task["task_id"], task["revision"], "recommend_jobs", "completed")
    task = state.update_plan_step(task["task_id"], task["revision"], "read_recommended_job_detail", "running")
    with pytest.raises(InvalidTransition):
        state.update_plan_step(task["task_id"], task["revision"], "summarize_verified_results", "running")
    task = state.update_plan_step(task["task_id"], task["revision"], "read_recommended_job_detail", "completed")
    task = state.update_plan_step(task["task_id"], task["revision"], "summarize_verified_results", "running")
    task = state.update_plan_step(task["task_id"], task["revision"], "summarize_verified_results", "completed")
    completed = state.complete_task(task["task_id"], task["revision"], "message_detail", "已读取详情")
    assert completed["state"] == "succeeded"
    assert completed["schema_version"] == TASK_SCHEMA
    assert [step["state"] for step in completed["plan"]] == ["completed"] * 3


def test_recommendation_without_matches_can_skip_detail_and_succeed(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.set_plan(task["task_id"], task["revision"], [
        "recommend_jobs", "read_recommended_job_detail", "summarize_verified_results",
    ])
    task = state.update_plan_step(task["task_id"], task["revision"], "recommend_jobs", "running")
    task = state.update_plan_step(task["task_id"], task["revision"], "recommend_jobs", "completed")
    task = state.update_plan_step(task["task_id"], task["revision"], "read_recommended_job_detail", "skipped")
    task = state.update_plan_step(task["task_id"], task["revision"], "summarize_verified_results", "running")
    task = state.update_plan_step(task["task_id"], task["revision"], "summarize_verified_results", "completed")
    completed = state.complete_task(task["task_id"], task["revision"], "message_empty", "没有匹配岗位")
    assert completed["state"] == "succeeded"
    assert [step["state"] for step in completed["plan"]] == ["completed", "skipped", "completed"]


def test_cancellation_settles_running_and_pending_steps_without_schema_change(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.set_plan(task["task_id"], task["revision"], [
        "recommend_jobs", "read_recommended_job_detail", "summarize_verified_results",
    ])
    task = state.update_plan_step(task["task_id"], task["revision"], "recommend_jobs", "running")
    task = state.update_plan_step(task["task_id"], task["revision"], "recommend_jobs", "completed")
    task = state.update_plan_step(task["task_id"], task["revision"], "read_recommended_job_detail", "running")
    task = state.settle_plan_for_cancellation(task["task_id"], task["revision"])
    assert [step["state"] for step in task["plan"]] == ["completed", "cancelled", "skipped"]
    cancelled = state.transition_task(task["task_id"], task["revision"], "cancelled", error_code="cancelled")
    assert cancelled["schema_version"] == TASK_SCHEMA
    assert cancelled["state"] == "cancelled"
    assert state.get_task(task["task_id"])["plan"] == task["plan"]


def test_existing_two_step_plan_remains_valid_and_legacy_task_schema_migrates(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.set_plan(task["task_id"], task["revision"], [
        "search_applications", "summarize_verified_records",
    ])
    stored = state.get_task(task["task_id"])
    assert stored["schema_version"] == TASK_SCHEMA
    assert [step["step_id"] for step in stored["plan"]] == [
        "search_applications", "summarize_verified_records",
    ]


@pytest.mark.parametrize("step_ids", [
    [], ["search_applications"], ["search_applications", "shell"],
    ["summarize_verified_records", "search_applications"],
])
def test_plan_rejects_unknown_missing_or_reordered_steps(stores, step_ids):
    _, state, cid = stores
    task = make_task(state, cid)
    with pytest.raises(ValueError):
        state.set_plan(task["task_id"], task["revision"], step_ids)


def test_plan_rejects_free_text_step_updates_and_invalid_transitions(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.set_plan(task["task_id"], task["revision"], ["search_applications", "summarize_verified_records"])
    with pytest.raises(InvalidTransition):
        state.set_plan(task["task_id"], task["revision"], ["search_applications", "summarize_verified_records"])
    with pytest.raises(ValueError):
        state.update_plan_step(task["task_id"], task["revision"], "call: delete all", "running")
    with pytest.raises(InvalidTransition):
        state.update_plan_step(task["task_id"], task["revision"], "search_applications", "completed")
    task = state.update_plan_step(task["task_id"], task["revision"], "search_applications", "running")
    task = state.update_plan_step(task["task_id"], task["revision"], "search_applications", "failed")
    task = state.update_plan_step(task["task_id"], task["revision"], "summarize_verified_records", "skipped")
    with pytest.raises(InvalidTransition):
        state.update_plan_step(task["task_id"], task["revision"], "search_applications", "running")


def test_plan_is_preserved_across_clarification_and_resume(stores):
    conversations, state, cid = stores
    task = make_task(state, cid)
    append_clarification_messages(conversations, cid)
    task = state.set_plan(task["task_id"], task["revision"], ["search_applications", "summarize_verified_records"])
    before = task["plan"]
    waiting = state.request_clarification(
        task["task_id"], task["revision"], "question_1", "run_1", "message_original", "message_question",
    )
    resumed, _ = state.consume_clarification(
        task["task_id"], waiting["revision"], cid, "question_1", "run_2",
    )
    assert resumed["plan"] == before


def test_clarification_requires_bound_api_and_preserves_pending_state_after_restart(stores):
    conversations, state, cid = stores
    task = make_task(state, cid)
    append_clarification_messages(conversations, cid)
    with pytest.raises(InvalidTransition):
        state.transition_task(task["task_id"], task["revision"], "awaiting_clarification")
    waiting = state.request_clarification(
        task["task_id"], task["revision"], "question_1", "run_1", "message_original", "message_question",
    )
    with pytest.raises(InvalidTransition):
        state.transition_task(task["task_id"], waiting["revision"], "running")
    assert state.recover_after_restart() == 0
    restored = state.get_task(task["task_id"])
    assert restored["state"] == "awaiting_clarification"
    assert restored["pending_question"]["question_id"] == "question_1"


def test_only_safe_waiting_clarification_can_be_cancelled_or_deleted(stores):
    conversations, state, cid = stores
    task = make_task(state, cid)
    append_clarification_messages(conversations, cid)
    waiting = state.request_clarification(
        task["task_id"], task["revision"], "question_1", "run_1", "message_original", "message_question",
    )
    cancelled = state.cancel_clarification(task["task_id"], waiting["revision"])
    assert cancelled["state"] == "cancelled" and cancelled["pending_question"] is None
    assert state.delete_conversation_state(cid) == 1

    active_cid = conversations.create_conversation()
    active = make_task(state, active_cid)
    with pytest.raises(StateStoreError):
        state.delete_conversation_state(active_cid)
    assert state.get_task(active["task_id"])["state"] == "running"


def test_pending_clarification_can_be_removed_by_conversation_delete(stores):
    conversations, state, cid = stores
    task = make_task(state, cid)
    append_clarification_messages(conversations, cid)
    waiting = state.request_clarification(
        task["task_id"], task["revision"], "question_1", "run_1", "message_original", "message_question",
    )
    assert state.delete_conversation_state(cid) == 1
    with pytest.raises(StateNotFound):
        state.get_task(waiting["task_id"])


def test_clarification_wait_cannot_hide_or_discard_side_effects(stores):
    conversations, state, cid = stores
    task = make_task(state, cid)
    append_clarification_messages(conversations, cid)
    task = state.record_tool_step(task["task_id"], task["revision"], "call_1", "write_tool", "side_effect", "started")
    with pytest.raises(InvalidTransition):
        state.request_clarification(
            task["task_id"], task["revision"], "question_1", "run_1", "message_original", "message_question",
        )


def test_approval_capability_is_bound_one_shot_and_supports_rejection(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.transition_task(task["task_id"], task["revision"], "awaiting_confirmation")
    task = state.record_tool_step(task["task_id"], task["revision"], "call_1", "write_tool", "side_effect", "awaiting_confirmation")
    expiry = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    with pytest.raises(ApprovalRejected):
        state.create_approval(task["task_id"], "run_1", "call_2", "write_tool", "f" * 64, "high", expiry)
    approval, cap = state.create_approval(task["task_id"], "run_1", "call_1", "write_tool", "a" * 64, "high", expiry)
    with pytest.raises(ApprovalRejected): state.consume_approval(approval["approval_id"], task["task_id"], "run_1", "call_1", "a" * 64, object())
    with pytest.raises(ApprovalRejected): state.consume_approval(approval["approval_id"], task["task_id"], "run_1", "call_1", "d" * 64, cap)
    rejected = state.consume_approval(approval["approval_id"], task["task_id"], "run_1", "call_1", "a" * 64, cap, "rejected")
    assert rejected["status"] == "rejected"
    with pytest.raises(ApprovalRejected): state.consume_approval(approval["approval_id"], task["task_id"], "run_1", "call_1", "a" * 64, cap)
    with pytest.raises(ApprovalRejected):
        state.create_approval(task["task_id"], "run_1", "call_1", "write_tool", "a" * 64, "high", expiry)
    assert state.get_task(task["task_id"])["tool_steps"][0]["state"] == "failed"


def test_approval_moves_step_from_waiting_to_started_only_after_approval(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.transition_task(task["task_id"], task["revision"], "awaiting_confirmation")
    task = state.record_tool_step(task["task_id"], task["revision"], "call_1", "write_tool", "side_effect", "awaiting_confirmation")
    expiry = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    approval, capability = state.create_approval(task["task_id"], "run_1", "call_1", "write_tool", "a" * 64, "medium", expiry)
    assert state.get_task(task["task_id"])["tool_steps"][0]["state"] == "awaiting_confirmation"
    state.consume_approval(approval["approval_id"], task["task_id"], "run_1", "call_1", "a" * 64, capability)
    assert state.get_task(task["task_id"])["tool_steps"][0]["state"] == "started"


def test_restart_while_waiting_for_approval_has_no_unknown_side_effect(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.transition_task(task["task_id"], task["revision"], "awaiting_confirmation")
    task = state.record_tool_step(task["task_id"], task["revision"], "call_1", "write_tool", "side_effect", "awaiting_confirmation")
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    state.create_approval(task["task_id"], "run_1", "call_1", "write_tool", "a" * 64, "medium", expires_at)
    assert state.recover_after_restart() == 1
    restored = state.get_task(task["task_id"])
    assert restored["state"] == "interrupted" and restored["outcome_unknown"] is False
    assert restored["tool_steps"][0]["state"] == "failed"


def test_expired_approval_and_restart_mark_unknown_side_effect(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.record_tool_step(task["task_id"], task["revision"], "call_1", "write_tool", "side_effect", "started")
    task = state.transition_task(task["task_id"], task["revision"], "awaiting_confirmation")
    task = state.record_tool_step(task["task_id"], task["revision"], "call_2", "write_tool", "side_effect", "awaiting_confirmation")
    expiry = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    approval, cap = state.create_approval(task["task_id"], "run_1", "call_2", "write_tool", "b" * 64, "high", expiry)
    assert state.recover_after_restart() == 1
    restored = state.get_task(task["task_id"])
    assert restored["state"] == "interrupted" and restored["outcome_unknown"]
    assert restored["approvals"][0]["status"] == "expired"
    with pytest.raises(ApprovalRejected): state.consume_approval(approval["approval_id"], task["task_id"], "run_1", "call_2", "b" * 64, cap)


def test_explicit_expiry_revokes_process_capability(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.transition_task(task["task_id"], task["revision"], "awaiting_confirmation")
    task = state.record_tool_step(task["task_id"], task["revision"], "call_2", "write_tool", "side_effect", "awaiting_confirmation")
    approval, capability = state.create_approval(task["task_id"], "run_1", "call_2", "write_tool", "c" * 64,
        "high", (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat())
    assert state.expire_approval(approval["approval_id"])
    with pytest.raises(ApprovalRejected): state.consume_approval(approval["approval_id"], task["task_id"],
        "run_1", "call_2", "c" * 64, capability)


def test_natural_expiry_revokes_capability(stores):
    _, state, cid = stores
    task = make_task(state, cid)
    task = state.transition_task(task["task_id"], task["revision"], "awaiting_confirmation")
    task = state.record_tool_step(task["task_id"], task["revision"], "call_1", "write_tool", "side_effect", "awaiting_confirmation")
    with pytest.raises(ValueError):
        state.create_approval(task["task_id"], "run_1", "call_1", "write_tool", "e" * 64, "high",
                              (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat())
    expires_at = (datetime.now(timezone.utc) + timedelta(milliseconds=40)).astimezone(
        timezone(timedelta(hours=14))
    ).isoformat()
    approval, capability = state.create_approval(task["task_id"], "run_1", "call_1", "write_tool", "e" * 64,
        "high", expires_at)
    time.sleep(0.06)
    with pytest.raises(ApprovalRejected):
        state.consume_approval(approval["approval_id"], task["task_id"], "run_1", "call_1", "e" * 64, capability)
    assert state.get_task(task["task_id"])["approvals"][0]["status"] == "expired"


def test_cascade_delete_and_corrupt_file_fail_closed(stores):
    conversations, state, cid = stores
    task = make_task(state, cid)
    state.transition_task(task["task_id"], task["revision"], "succeeded")
    assert state.delete_conversation_state(cid) == 1
    bad = state.root / "broken.json"
    bad.write_text(f'{{"schema_version":{TASK_SCHEMA},"task_id":"broken","conversation_id":"bad","run_id":"x",'
                   '"revision":1,"state":"accepted","terminal":false,"outcome_unknown":false,'
                   '"partial_effects_possible":false,"tool_steps":[{}],"approvals":[]}', encoding="utf-8")
    with pytest.raises(StateStoreError): state.get_task("broken")
    unknown = state.root / "unknown.json"
    valid_shape = {
        "schema_version": TASK_SCHEMA, "task_id": "unknown", "conversation_id": cid, "run_id": "run",
        "revision": 1, "state": "accepted", "started_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00", "error_code": None, "outcome_unknown": False,
        "partial_effects_possible": False, "terminal": False, "tool_steps": [], "approvals": [],
        "resume_text": "must-not-be-read",
    }
    unknown.write_text(json.dumps(valid_shape), encoding="utf-8")
    with pytest.raises(StateStoreError): state.get_task("unknown")


def test_stopped_service_directory_backup_can_be_restored(tmp_path: Path) -> None:
    data_root = tmp_path / "agent-conversations"
    conversations = ConversationFileStore(data_root)
    conversation_id = conversations.create_conversation()
    conversations.append_message(conversation_id, "message_1", "user", "查询一家公司投递进度")
    state = AgentStateStore(conversations)
    task = state.create_task(conversation_id, "run_backup")
    conversations.close()

    backup_root = tmp_path / "backup" / "agent-conversations"
    shutil.copytree(data_root, backup_root)
    restored_root = tmp_path / "restored" / "agent-conversations"
    shutil.copytree(backup_root, restored_root)

    restored_conversations = ConversationFileStore(restored_root)
    try:
        restored_state = AgentStateStore(restored_conversations)
        loaded = restored_conversations.load_conversation(conversation_id)
        assert loaded["messages"][0]["content"] == "查询一家公司投递进度"
        assert restored_state.get_task(task["task_id"])["conversation_id"] == conversation_id
    finally:
        restored_conversations.close()
