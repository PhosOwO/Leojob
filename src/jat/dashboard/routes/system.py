"""System GET routes."""
from __future__ import annotations

from jat.capture.preview import preview_capture_directory
from jat.dashboard.settings import read_api_settings
from .context import DashboardRequestContext

GET_ROUTES = frozenset(('/api/capture-preview', '/api/config', '/api/settings', '/health'))
GET_PREFIXES = ()

def handle_get(self, route: str, context: DashboardRequestContext) -> None:
    captures_dir = context.captures_dir
    database_path = context.database_path
    job_catalog_path = context.job_catalog_path
    llm_config_path = context.llm_config_path
    read_dashboard_table = context.read_dashboard_table

    if route == "/api/config":
        self._send_json(200, {"ok": True, "database": str(database_path.resolve())})
        return

    if route == "/api/settings":
        try:
            settings = read_api_settings(llm_config_path, job_catalog_path.parent / "job_catalog.toml")
            table = read_dashboard_table()
            settings["connections"] = {
                "queryable_companies": sum(1 for enabled in table["query_enabled"] if enabled),
                "tracked_companies": len(table["rows"]),
            }
            self._send_json(200, {
                "ok": True,
                "settings": settings,
            })
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        return

    if route == "/api/capture-preview":
        try:
            self._send_json(200, {"ok": True, "captures": preview_capture_directory(captures_dir)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "读取抓包预览失败"})
        return

    if route == "/health":
        self._send_json(200, {"ok": True, "protocol_version": 2, "database": str(database_path.resolve())})
        return
