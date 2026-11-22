"""Settings domain POST routes."""
from __future__ import annotations

from .context import DashboardRequestContext

ROUTES = frozenset(('/api/settings',))

def handle_post(self, route: str, context: DashboardRequestContext) -> None:
    job_catalog_path = context.resolve('job_catalog_path')
    llm_config_path = context.resolve('llm_config_path')
    save_api_settings = context.resolve('save_api_settings')

    if route == "/api/settings":
        try:
            payload = self._read_json_body(max_bytes=32_000)
            settings = save_api_settings(
                llm_config_path=llm_config_path,
                tencent_config_path=job_catalog_path.parent / "job_catalog.toml",
                payload=payload,
            )
            self._send_json(200, {"ok": True, "settings": settings})
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "本地配置保存失败。"})
        return

