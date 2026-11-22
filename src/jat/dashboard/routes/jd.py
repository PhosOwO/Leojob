"""Jd domain POST routes."""
from __future__ import annotations

from .context import DashboardRequestContext

ROUTES = frozenset(('/api/jd/categories/regenerate', '/api/jd/manual-upload'))

def handle_post(self, route: str, context: DashboardRequestContext) -> None:
    ResumeLlmError = context.resolve('ResumeLlmError')
    applications_as_matches = context.resolve('applications_as_matches')
    category_payload = context.resolve('category_payload')
    database_path = context.resolve('database_path')
    import_manual_jd = context.resolve('import_manual_jd')
    jd_categories_path = context.resolve('jd_categories_path')
    llm_config_path = context.resolve('llm_config_path')
    read_dashboard_table = context.resolve('read_dashboard_table')
    read_job_digests = context.resolve('read_job_digests')
    regenerate_jd_categories = context.resolve('regenerate_jd_categories')

    if route == "/api/jd/categories/regenerate":
        try:
            categories = regenerate_jd_categories(
                jd_matches_path=database_path,
                categories_path=jd_categories_path,
                llm_config_path=llm_config_path,
            )
            jobs = read_job_digests(database_path)
            self._send_json(200, {"ok": True, "categories": [category_payload(item, jobs) for item in categories]})
        except ResumeLlmError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})
        return

    if route == "/api/jd/manual-upload":
        try:
            payload = self._read_json_body(max_bytes=2_200_000)
            result = import_manual_jd(
                database_path=database_path,
                record_uuid=str(payload.get("record_uuid") or ""),
                text=str(payload.get("text") or ""),
                llm_config_path=llm_config_path,
            )
            self._send_json(200, {
                "ok": True, **result,
                "table": read_dashboard_table(),
                "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
            })
        except (ValueError, ResumeLlmError) as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "岗位解析失败；原 JD 内容已保留。"})
        return

GET_ROUTES = frozenset(('/api/jd/categories',))
GET_PREFIXES = ()

def handle_get(self, route: str, context: DashboardRequestContext) -> None:
    database_path = context.resolve('database_path')
    jd_categories_path = context.resolve('jd_categories_path')
    read_categories = context.resolve('read_categories')

    if route == "/api/jd/categories":
        self._send_json(200, {"ok": True, "categories": read_categories(database_path, jd_categories_path)})
        return

