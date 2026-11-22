"""Dispatch Agent POST requests to lifecycle-specific handlers."""
from __future__ import annotations

from ..context import DashboardRequestContext
from .approvals import handle_approval, handle_task_cancel
from .chat import handle_chat
from .sessions import handle_conversations
from .sync import handle_sync_cancel

POST_ROUTES = frozenset((
    "/api/agent/v2/approval", "/api/agent/v2/cancel", "/api/agent/sync-jobs/cancel",
    "/api/agent/v2/chat", "/api/agent/conversations",
))


def handle_agent_post(self, route: str, context: DashboardRequestContext) -> bool:
    if route == "/api/agent/conversations":
        return handle_conversations(self, context)

    if route.startswith("/api/agent/"):
        if not self._is_local_agent_request(require_json=True):
            self.close_connection = True
            self._send_json(403, {"ok": False, "error": "Agent requests must be same-origin local JSON."})
            return True
    elif not self._is_local_request():
        self._send_json(403, {"ok": False, "error": "local requests only"})
        return True

    if route == "/api/agent/v2/approval":
        return handle_approval(self, context)
    if route == "/api/agent/v2/cancel":
        return handle_task_cancel(self, context)
    if route == "/api/agent/sync-jobs/cancel":
        return handle_sync_cancel(self, context)
    if route == "/api/agent/v2/chat":
        return handle_chat(self, context)
    return False
