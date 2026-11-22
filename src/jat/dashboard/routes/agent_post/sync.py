"""Sync lifecycle handler for Agent POST routes."""
from __future__ import annotations

import threading

from jat.agent import sync_tools
from jat.sync.cancellation import SyncCancellationToken

from ..context import DashboardRequestContext


def handle_sync_cancel(self, context: DashboardRequestContext) -> bool:
    sync_job_store = context.sync_job_store
    sync_worker_cancellations = context.sync_worker_cancellations

    if not self._is_local_agent_request(require_json=True):
        self.close_connection = True
        self._send_json(403, {"ok": False, "error": "local requests only"})
        return True
    try:
        payload = self._read_json_body(max_bytes=2_000)
        job_id = payload.get("job_id")
        conversation_id = payload.get("conversation_id")
        if not isinstance(job_id, str) or not isinstance(conversation_id, str):
            raise ValueError("同步任务标识无效。")
        job = sync_job_store.request_cancel(job_id, conversation_id)
        if job is None:
            self._send_json(404, {"ok": False, "error": "同步任务不存在。"})
            return True
        event = sync_worker_cancellations.get(job_id)
        if event is not None and job["cancel_requested"]:
            event.cancel()
        self._send_json(202 if job["state"] == "cancel_requested" else 200, {
            "ok": True, "job_id": job_id, "state": job["state"],
            "message": "正在停止；已发出的官网请求会等待结果。" if job["state"] == "cancel_requested" else None,
        })
    except ValueError as exc:
        self._send_json(400, {"ok": False, "error": str(exc)[:160]})
    return True


def start_agent_sync(
    tool_name: str,
    args: dict[str, object],
    tool_context: dict[str, object],
    *,
    conversation_id: str,
    task_id: str,
    run_id: str,
    context: DashboardRequestContext,
) -> dict[str, object]:
    """Create and launch the approved Agent sync job, rolling back launch state on failure."""
    database_path = context.database_path
    sessions_path = context.sessions_path
    sync_job_store = context.sync_job_store
    sync_workers_lock = context.sync_workers_lock
    sync_workers_started = context.sync_workers_started
    sync_worker_cancellations = context.sync_worker_cancellations
    run_sync_job = context.run_sync_job

    operation = "batch_sync" if tool_name == "start_batch_sync" else "company_status_query"
    if tool_context.get("approved_sync_operation") != operation:
        raise ValueError("同步审批与操作不匹配。")
    if operation == "batch_sync":
        preview = sync_tools.build_batch_sync_preview(database_path)
        record_uuid = None
    else:
        preview = sync_tools.build_company_query_preview(
            database_path, sessions_path,
            str(args.get("company") or ""), str(args.get("job_title") or ""),
        )
        record_uuid = preview.record_uuid
    if (preview.target_digest != tool_context.get("approved_sync_digest")
            or preview.record_uuids != tool_context.get("approved_sync_record_uuids")
            or record_uuid != tool_context.get("approved_sync_record_uuid")):
        raise ValueError("同步范围在确认后发生变化，请重新确认。")
    sync_job = sync_job_store.create_job(
        conversation_id, task_id, run_id,
        str(tool_context.get("approved_sync_call_id") or ""),
        operation, preview.target_digest, preview.total_records, preview.total_companies,
    )
    if sync_job["state"] in {"queued", "running"}:
        launch = False
        with sync_workers_lock:
            if sync_job["job_id"] not in sync_workers_started:
                sync_workers_started.add(str(sync_job["job_id"]))
                launch = True
        if launch:
            try:
                cancel_token = SyncCancellationToken()
                sync_worker_cancellations[str(sync_job["job_id"])] = cancel_token
                sync_job_store.update_progress(
                    str(sync_job["job_id"]), 0, preview.total_companies,
                    0, 0, "queued",
                )
                worker = threading.Thread(
                    target=run_sync_job,
                    kwargs={
                        "store_job_id": str(sync_job["job_id"]),
                        "record_uuid": record_uuid,
                        "total_records": preview.total_records,
                        "total_companies": preview.total_companies,
                        "cancellation_token": cancel_token,
                    },
                    daemon=True, name=f"jat-agent-sync-{str(sync_job['job_id'])[:8]}",
                )
                worker.start()
            except Exception:
                with sync_workers_lock:
                    sync_workers_started.discard(str(sync_job["job_id"]))
                sync_worker_cancellations.pop(str(sync_job["job_id"]), None)
                latest_job = sync_job_store.get_job(str(sync_job["job_id"]), conversation_id)
                if latest_job is not None and latest_job["state"] == "cancelled":
                    return sync_tools.project_sync_result(
                        str(latest_job["job_id"]), str(latest_job["state"]), latest_job,
                        int(latest_job["rows_updated"]), int(latest_job["failure_count"]),
                        latest_job["error_code"],
                    )
                sync_job_store.finish_job(
                    str(sync_job["job_id"]), "failed", 0, 1, "tool",
                )
                raise
    return sync_tools.project_sync_result(
        str(sync_job["job_id"]), str(sync_job["state"]), sync_job,
        int(sync_job["rows_updated"]), int(sync_job["failure_count"]),
        sync_job["error_code"],
    )


def read_agent_sync_status(
    job_id: str,
    *,
    conversation_id: str,
    context: DashboardRequestContext,
) -> dict[str, object] | None:
    sync_job = context.sync_job_store.get_job(job_id, conversation_id)
    if sync_job is None:
        return None
    return sync_tools.project_sync_result(
        str(sync_job["job_id"]), str(sync_job["state"]), sync_job,
        int(sync_job["rows_updated"]), int(sync_job["failure_count"]),
        sync_job["error_code"],
    )
