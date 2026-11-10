from __future__ import annotations

import hashlib
import threading

import pytest

from jat.agent.sync_job_store import SyncJobActiveError, SyncJobStore


def _create(store: SyncJobStore, *, call: str = "call-1"):
    return store.create_job(
        conversation_id="conversation-1", task_id="task-1", run_id="run-1",
        tool_call_id=call, operation="batch_sync", target_digest=hashlib.sha256(b"target").hexdigest(),
        total_records=5, total_companies=2,
    )


def test_sync_jobs_are_idempotent_scoped_and_store_only_allowlisted_metadata(tmp_path):
    store = SyncJobStore(tmp_path / "sync-jobs")
    job = _create(store)
    assert _create(store) == job
    assert store.get_job(job["job_id"], "conversation-other") is None
    assert store.get_job(job["job_id"], "conversation-1")["state"] == "queued"
    with pytest.raises(SyncJobActiveError):
        _create(store, call="call-2")

    progress = store.update_progress(job["job_id"], 1, 2, 3, 0, "official_query")
    assert progress["state"] == "running"
    assert progress["completed_companies"] == 1
    assert progress["total_companies"] == 2
    assert store.finish_job(job["job_id"], "partial_failure", 3, 1, "network")["state"] == "partial_failure"
    stored_text = (store.root / f"{job['job_id']}.json").read_text(encoding="utf-8")
    assert "company name" not in stored_text
    assert "record_uuid" not in stored_text
    assert "database_path" not in stored_text
    assert "failure_details" not in stored_text
    assert store.list_jobs("conversation-1")[0]["failure_count"] == 1


def test_running_jobs_become_unknown_after_restart_and_never_resume(tmp_path):
    store = SyncJobStore(tmp_path / "sync-jobs")
    job = _create(store)
    store.update_progress(job["job_id"], 1, 2, 3, 0, "database_write")

    recovered = SyncJobStore(store.root)
    assert recovered.recover_after_restart() == 1
    unknown = recovered.get_job(job["job_id"], "conversation-1")
    assert unknown is not None
    assert unknown["state"] == "outcome_unknown"
    assert unknown["error_code"] == "outcome_unknown"
    with pytest.raises(Exception, match="已结束"):
        recovered.update_progress(job["job_id"], 2, 2, 3, 0, "completed")
    assert recovered.active_job() is None


def test_concurrent_creates_allow_only_one_active_job(tmp_path):
    store = SyncJobStore(tmp_path / "sync-jobs")
    barrier = threading.Barrier(3)
    outcomes = []

    def create(call_id: str) -> None:
        barrier.wait()
        try:
            outcomes.append(("created", _create(store, call=call_id)["job_id"]))
        except SyncJobActiveError:
            outcomes.append(("active", call_id))

    threads = [threading.Thread(target=create, args=(f"call-{index}",)) for index in range(2)]
    for thread in threads:
        thread.start()
    barrier.wait()
    for thread in threads:
        thread.join(timeout=3)
    assert [kind for kind, _ in outcomes].count("created") == 1
    assert [kind for kind, _ in outcomes].count("active") == 1


def test_cancel_queued_job_is_terminal_and_running_job_requires_worker_finish(tmp_path):
    store = SyncJobStore(tmp_path / "sync-jobs")
    queued = _create(store)
    cancelled = store.request_cancel(queued["job_id"], "conversation-1")
    assert cancelled is not None
    assert cancelled["state"] == "cancelled"
    assert store.request_cancel(queued["job_id"], "conversation-1")["state"] == "cancelled"

    running = _create(store, call="call-2")
    store.update_progress(running["job_id"], 0, 2, 0, 0, "official_query")
    stopping = store.request_cancel(running["job_id"], "conversation-1")
    assert stopping is not None
    assert stopping["state"] == "cancel_requested"
    assert store.active_job()["job_id"] == running["job_id"]
    assert store.update_progress(running["job_id"], 1, 2, 0, 0, "official_query")["state"] == "cancel_requested"
    assert store.finish_job(running["job_id"], "cancelled", 0, 0, "cancelled")["state"] == "cancelled"


def test_cancel_requires_conversation_ownership_and_restart_is_unknown(tmp_path):
    store = SyncJobStore(tmp_path / "sync-jobs")
    job = _create(store)
    store.update_progress(job["job_id"], 0, 2, 0, 0, "official_query")
    assert store.request_cancel(job["job_id"], "conversation-other") is None
    assert store.request_cancel(job["job_id"], "conversation-1")["state"] == "cancel_requested"
    recovered = SyncJobStore(store.root)
    assert recovered.recover_after_restart() == 1
    assert recovered.get_job(job["job_id"], "conversation-1")["state"] == "outcome_unknown"


def test_sync_execution_lock_serializes_threads(tmp_path):
    from jat.agent.sync_job_store import sync_execution_lock

    lock_path = tmp_path / "business-sync.lock"
    entered = threading.Event()
    release = threading.Event()
    second_entered = threading.Event()

    def first() -> None:
        with sync_execution_lock(lock_path):
            entered.set()
            release.wait(timeout=3)

    def second() -> None:
        entered.wait(timeout=3)
        with sync_execution_lock(lock_path):
            second_entered.set()

    one = threading.Thread(target=first)
    two = threading.Thread(target=second)
    one.start()
    two.start()
    assert entered.wait(timeout=2)
    assert not second_entered.wait(timeout=0.1)
    release.set()
    one.join(timeout=3)
    two.join(timeout=3)
    assert second_entered.is_set()
