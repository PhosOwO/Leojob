"""GET route handling for the local dashboard HTTP API."""
from __future__ import annotations

from .context import DashboardRequestContext
from . import agent, applications, catalog, jd, resume, system

def handle_get(self, context: DashboardRequestContext) -> None:
    demo_home_page = context.resolve('demo_home_page')
    demo_mode = context.resolve('demo_mode')
    index_page = context.resolve('index_page')
    parse_qs = context.resolve('parse_qs')
    urlparse = context.resolve('urlparse')

    route = urlparse(self.path).path
    if route != "/health" and not demo_mode and not self._is_local_request():
        self._send_json(403, {"ok": False, "error": "local requests only"})
        return
    if demo_mode:
        self._get_demo_backend()

    if route in {"/api/resume/profile/active"}:
        resume.handle_get(self, route, context)
        return

    if demo_mode and route == "/":
        self._send_html(200, demo_home_page())
        return
    if route in {"/demo", "/demo/"}:
        if not demo_mode:
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        page = index_page()
        page = page.replace("</body>", '  <script src="/static/js/demo.js" defer></script>\n</body>')
        self._send_html(200, page)
        return
    if route == "/":
        self._send_html(200, index_page())
        return
    if demo_mode and route.startswith("/api/agent/"):
        backend = self._get_demo_backend()
        if route == "/api/agent/conversations":
            query = parse_qs(urlparse(self.path).query)
            requested_id = (query.get("conversation_id") or query.get("id") or [None])[0]
            self._send_json(200, backend.get_agent_conversation(requested_id))
        else:
            status, payload = backend.get(route)
            self._send_json(status, payload)
        return
    if route in agent.GET_ROUTES:
        agent.handle_get(self, route, context)
        return
    if any(route.startswith(prefix) for prefix in agent.GET_PREFIXES):
        agent.handle_sync_job_get(self, route, context)
        return
    if route.startswith("/static/"):
        self._send_static_asset(route.removeprefix("/static/"))
        return
    if demo_mode:
        if route == "/health":
            self._send_json(200, {"ok": True, "mode": "demo"})
        elif route.startswith("/api/"):
            status, payload = self._get_demo_backend().get(route)
            if route == "/api/job-catalog/events" and status == 404:
                self.send_response(204)
                self.send_header("Cache-Control", "no-cache")
                self._send_demo_cookie()
                self.end_headers()
            else:
                self._send_json(status, payload)
        else:
            self._send_json(404, {"ok": False, "error": "not found"})
        return
    if route in applications.GET_ROUTES:
        applications.handle_get(self, route, context)
        return
    if any(route.startswith(prefix) for prefix in applications.GET_PREFIXES):
        applications.handle_sync_job_get(self, route, context)
        return
    if route in catalog.GET_ROUTES:
        catalog.handle_get(self, route, context)
        return
    if route in jd.GET_ROUTES:
        jd.handle_get(self, route, context)
        return
    if route in resume.GET_ROUTES:
        resume.handle_get(self, route, context)
        return
    if route in system.GET_ROUTES:
        system.handle_get(self, route, context)
        return
    self._send_json(404, {"ok": False, "error": "not found"})

