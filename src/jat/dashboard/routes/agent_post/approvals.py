"""Approvals lifecycle handler for Agent POST routes."""
from __future__ import annotations

import threading
import time
from jat.agent.state_store import ActiveApproval, StateStoreError
from ..context import DashboardRequestContext


def handle_approval(self, context: DashboardRequestContext) -> bool:
    _intent_update_digest = context._intent_update_digest
    active_v2_approvals = context.active_v2_approvals
    active_v2_lock = context.active_v2_lock
    agent_state_store = context.agent_state_store
    database_path = context.database_path
    job_catalog_path = context.job_catalog_path
    job_marks_path = context.job_marks_path
    sessions_path = context.sessions_path
    sync_job_store = context.sync_job_store

    try:
        payload = self._read_json_body(max_bytes=2_000)
        approval_id = payload.get("approval_id")
        decision = payload.get("decision")
        if not isinstance(approval_id, str) or decision not in {"approved", "rejected"}:
            raise ValueError("确认请求无效。")
        with active_v2_lock:
            pending = active_v2_approvals.get(approval_id)
            if pending is None:
                self._send_json(409, {"ok": False, "error": "确认已失效，请重新发起操作。"})
                return True
            task_id = str(pending["task_id"])
            current_task = agent_state_store.get_task(task_id)
            signal = pending["signal"]
            capability = pending["capability"]
            if not isinstance(signal, threading.Event) or not isinstance(capability, ActiveApproval):
                raise ValueError("确认请求无效。")
            if signal.is_set() or current_task["state"] != "awaiting_confirmation":
                self._send_json(409, {"ok": False, "error": "确认已处理或任务已结束。"})
                return True
            expires_monotonic = float(pending["expires_monotonic"])
            actual_decision = str(decision)
            preview = pending["preview"]
            if time.monotonic() >= expires_monotonic:
                actual_decision = "expired"
            elif actual_decision == "approved":
                if pending.get("tool_name") == "application_tracking_update":
                    from jat.agent.application_tools import preview_application_intent_update
                    try:
                        fresh = preview_application_intent_update(
                            database_path, str(preview["intent_id"]), str(preview["new_status"]),
                        )
                    except ValueError:
                        actual_decision = "expired"
                    else:
                        if _intent_update_digest(fresh) != str(pending["target_digest"]):
                            actual_decision = "expired"
                elif pending.get("tool_name") == "job_mark_update":
                    from jat.agent.job_mark_tools import build_job_mark_preview
                    try:
                        fresh = build_job_mark_preview(
                            job_catalog_path, job_marks_path,
                            str(preview["job_id"]), str(preview["new_mark"]),
                        )
                    except ValueError:
                        actual_decision = "expired"
                    else:
                        if fresh.digest != str(pending["target_digest"]):
                            actual_decision = "expired"
                elif pending.get("tool_name") == "jd_import":
                    from jat.agent.jd_import_tools import build_jd_import_preview
                    try:
                        fresh = build_jd_import_preview(
                            database_path,
                            str(preview["company"]),
                            str(preview["job_title"]),
                            str(preview["source_message_id"]),
                            str(pending.get("source_text") or ""),
                        )
                    except ValueError:
                        actual_decision = "expired"
                    else:
                        if fresh.digest != str(pending["target_digest"]):
                            actual_decision = "expired"
                elif pending.get("tool_name") in {"start_batch_sync", "company_status_query"}:
                    from jat.agent.sync_tools import build_batch_sync_preview, build_company_query_preview
                    try:
                        if pending.get("tool_name") == "start_batch_sync":
                            fresh_sync_preview = build_batch_sync_preview(database_path)
                        else:
                            fresh_sync_preview = build_company_query_preview(
                                database_path, sessions_path,
                                str(pending.get("canonical_args", {}).get("company") or ""),
                                str(pending.get("canonical_args", {}).get("job_title") or ""),
                            )
                    except ValueError:
                        actual_decision = "expired"
                    else:
                        if fresh_sync_preview.target_digest != str(pending["target_digest"]):
                            actual_decision = "expired"
                        elif sync_job_store.active_job() is not None:
                            actual_decision = "expired"
                elif pending.get("tool_name") == "archive_company_applications":
                    from jat.agent.archive_tools import build_company_archive_preview
                    try:
                        fresh_archive_preview = build_company_archive_preview(
                            database_path,
                            str(pending.get("canonical_args", {}).get("company") or ""),
                        )
                    except ValueError:
                        actual_decision = "expired"
                    else:
                        if fresh_archive_preview.digest != str(pending["target_digest"]):
                            actual_decision = "expired"
                else:
                    actual_decision = "expired"
            try:
                record = agent_state_store.consume_approval(
                    approval_id, task_id, str(pending["run_id"]), str(pending["call_id"]),
                    str(pending["target_digest"]), capability,
                    "approved" if actual_decision == "approved" else "expired" if actual_decision == "expired" else "rejected",
                )
            except StateStoreError:
                agent_state_store.expire_approval(approval_id)
                actual_decision = "expired"
            pending["decision"] = actual_decision
            if actual_decision == "approved":
                if pending.get("tool_name") == "application_tracking_update":
                    pending["approved_expected_status"] = str(preview["current_status"])
                task_record = agent_state_store.get_task(task_id)
                agent_state_store.transition_task(
                    task_id, int(task_record["revision"]), "running",
                )
            signal.set()
        if actual_decision == "expired":
            self._send_json(409, {"ok": False, "error": "确认已过期或目标已变化；操作未执行，请重新发起。"})
        else:
            self._send_json(200, {"ok": True, "decision": actual_decision})
    except (ValueError, StateStoreError) as exc:
        self._send_json(409, {"ok": False, "error": str(exc)[:180]})
    except Exception:
        self._send_json(500, {"ok": False, "error": "确认无法安全处理。"})
    return True

def handle_task_cancel(self, context: DashboardRequestContext) -> bool:
    active_v2_approvals = context.active_v2_approvals
    active_v2_lock = context.active_v2_lock
    active_v2_tasks = context.active_v2_tasks
    agent_state_store = context.agent_state_store

    try:
        payload = self._read_json_body(max_bytes=2_000)
        task_id = payload.get("task_id")
        if not isinstance(task_id, str):
            raise ValueError("任务标识无效。")
        with active_v2_lock:
            cancellation = active_v2_tasks.get(task_id)
            current_task = agent_state_store.get_task(task_id)
            if current_task["state"] == "awaiting_clarification":
                cancelled_task = agent_state_store.cancel_clarification(
                    task_id, int(current_task["revision"]),
                )
                if cancellation is not None:
                    cancellation.set()
                self._send_json(200, {"ok": True, "task_id": task_id, "state": cancelled_task["state"]})
                return True
            if cancellation is None:
                self._send_json(409, {"ok": False, "error": "任务已结束或不在运行。"})
                return True
            current_task = agent_state_store.get_task(task_id)
            if current_task["terminal"]:
                self._send_json(409, {"ok": False, "error": "任务已完成。"})
                return True
            for approval_id, pending in list(active_v2_approvals.items()):
                if pending.get("task_id") == task_id and pending.get("decision") is None:
                    agent_state_store.expire_approval(approval_id)
                    pending["decision"] = "rejected"
                    signal = pending.get("signal")
                    if isinstance(signal, threading.Event):
                        signal.set()
            cancellation.set()
        self._send_json(202, {"ok": True, "task_id": task_id, "state": "cancellation_requested"})
    except ValueError as exc:
        self._send_json(400, {"ok": False, "error": str(exc)[:160]})
    return True
