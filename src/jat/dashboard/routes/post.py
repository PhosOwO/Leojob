"""POST route preflight and domain dispatcher."""
from __future__ import annotations

import json
from .context import DashboardRequestContext
from .agent import handle_agent_post
from . import agent, applications, catalog, jd, resume, settings

def handle_post(self, context: DashboardRequestContext) -> None:
    demo_mode = context.resolve('demo_mode')
    urlparse = context.resolve('urlparse')
    route = urlparse(self.path).path
    if demo_mode:
        backend = self._get_demo_backend()
        if not route.startswith("/api/"):
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        try:
            payload = self._read_json_body(max_bytes=2_500_000)
        except (ValueError, json.JSONDecodeError):
            self._send_json(400, {"ok": False, "error": "演示请求格式无效。"})
            return
        status, result = backend.post(route, payload)
        if route == "/api/resume/category-advice" and status == 200 and self.headers.get("Accept", "").startswith("text/event-stream"):
            self._send_demo_advice_stream(result)
        elif route == "/api/agent/v2/chat" and status == 200 and self.headers.get("Accept", "").startswith("text/event-stream"):
            self._send_demo_agent_stream(result.get("events", []))
        else:
            self._send_json(status, result)
        return

    allowed_routes = frozenset().union(
        settings.ROUTES, jd.ROUTES, catalog.ROUTES, applications.ROUTES,
        resume.ROUTES, agent.POST_ROUTES,
        {"/api/settings/test", "/api/sync"},
    )
    if route not in allowed_routes:
        self._send_json(404, {"ok": False, "error": "not found"})
        return

    if route in resume.ROUTES and route in ('/api/resume/category-advice', '/api/resume/export', '/api/resume/export-docx', '/api/resume/import', '/api/resume/preview', '/api/resume/profile/confirm', '/api/resume/profile/parse', '/api/resume/skills', '/api/resume/skills/delete'):
        resume.handle_post(self, route, context)
        return

    if handle_agent_post(self, route, context):
        return

    if route in settings.ROUTES:
        settings.handle_post(self, route, context)
        return
    if route in jd.ROUTES:
        jd.handle_post(self, route, context)
        return
    if route in catalog.ROUTES:
        catalog.handle_post(self, route, context)
        return
    if route in applications.ROUTES:
        applications.handle_post(self, route, context)
        return
    if route in resume.ROUTES:
        resume.handle_post(self, route, context)
        return

    applications.handle_batch_sync(self, context)
