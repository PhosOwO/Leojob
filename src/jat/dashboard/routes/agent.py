"""Agent read and dispatch routes."""
from __future__ import annotations

import re
import threading
from urllib.parse import parse_qs, urlparse
from jat.agent import sync_tools
from jat.agent.file_store import ConversationNotFound, ConversationStoreError
from jat.agent.state_store import StateStoreError
from .context import DashboardRequestContext
from .agent_post import POST_ROUTES, handle_agent_post


GET_ROUTES = frozenset(('/api/agent/conversations',))

GET_PREFIXES = ('/api/agent/sync-jobs/',)

def handle_get(self, route: str, context: DashboardRequestContext) -> None:
    active_v2_approvals = context.active_v2_approvals
    active_v2_lock = context.active_v2_lock
    agent_state_store = context.agent_state_store
    conversation_store = context.conversation_store
    default_v2_conversation = context.default_v2_conversation
    if route == "/api/agent/conversations":
        if not self._is_local_agent_request():
            self._send_json(403, {"ok": False, "error": "local requests only"})
            return
        try:
            with active_v2_lock:
                conversations = conversation_store.list_conversations()
                query = parse_qs(urlparse(self.path).query)
                requested_id = (query.get("conversation_id") or query.get("id") or [None])[0]
                if requested_id:
                    loaded = conversation_store.load_conversation(requested_id)
                    conversation_id = requested_id
                    default_v2_conversation["id"] = requested_id
                elif default_v2_conversation["id"] is not None:
                    conversation_id = str(default_v2_conversation["id"])
                    try:
                        loaded = conversation_store.load_conversation(conversation_id)
                    except ConversationNotFound:
                        default_v2_conversation["id"] = None
                        conversation_id = conversation_store.create_conversation()
                        default_v2_conversation["id"] = conversation_id
                        conversations = conversation_store.list_conversations()
                        loaded = conversation_store.load_conversation(conversation_id)
                else:
                    conversation_id = conversation_store.create_conversation()
                    default_v2_conversation["id"] = conversation_id
                    conversations = conversation_store.list_conversations()
                    loaded = conversation_store.load_conversation(conversation_id)
                tasks = agent_state_store.list_tasks(conversation_id)
                pending_approval_cards = [
                    {
                        "approval_id": approval_id,
                        "tool_name": str(pending.get("tool_name") or ""),
                        "target": str(pending.get("target") or ""),
                        "change": str(pending.get("change") or ""),
                        "expires_at": str(pending.get("expires_at") or ""),
                    }
                    for approval_id, pending in active_v2_approvals.items()
                    if pending.get("conversation_id") == conversation_id
                    and pending.get("decision") is None
                    and isinstance(pending.get("signal"), threading.Event)
                    and not pending["signal"].is_set()
                ]
                message_ids = {message["message_id"] for message in loaded["messages"]}
                repaired_delivery = False
                for task in tasks:
                    message_id = task.get("delivery_message_id")
                    answer = task.get("delivery_text")
                    if task["state"] == "succeeded" and message_id and answer:
                        if message_id not in message_ids:
                            conversation_store.append_message(conversation_id, message_id, "assistant", answer)
                            message_ids.add(message_id)
                            repaired_delivery = True
                        agent_state_store.mark_delivery_persisted(task["task_id"], message_id)
                if repaired_delivery:
                    loaded = conversation_store.load_conversation(conversation_id)
                self._send_json(200, {
                    "ok": True, "conversations": conversations, "tasks": tasks,
                    "pending_approvals": pending_approval_cards, **loaded,
                })
        except (ConversationStoreError, ConversationNotFound, StateStoreError):
            self._send_json(500, {"ok": False, "error": "会话无法安全读取。"})
        return

def handle_sync_job_get(self, route: str, context: DashboardRequestContext) -> None:
    sync_job_store = context.sync_job_store
    if route.startswith("/api/agent/sync-jobs/"):
        if not self._is_local_agent_request():
            self._send_json(403, {"ok": False, "error": "local requests only"})
            return
        job_id = route.removeprefix("/api/agent/sync-jobs/").strip()
        query = parse_qs(urlparse(self.path).query)
        conversation_values = query.get("conversation_id") or []
        if (len(conversation_values) != 1 or not conversation_values[0]
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", job_id)):
            self._send_json(400, {"ok": False, "error": "同步任务查询无效。"})
            return
        sync_job = sync_job_store.get_job(job_id, conversation_values[0])
        if sync_job is None:
            self._send_json(404, {"ok": False, "error": "同步任务不存在。"})
            return
        safe_job = sync_tools.project_sync_result(
            str(sync_job["job_id"]), str(sync_job["state"]), sync_job,
            int(sync_job["rows_updated"]), int(sync_job["failure_count"]),
            sync_job["error_code"],
        )
        self._send_json(200, {"ok": True, "job": safe_job})
        return
