"""Settings domain POST routes."""
from __future__ import annotations

from jat.dashboard.settings import save_api_settings, test_api_connection
from .context import DashboardRequestContext

ROUTES = frozenset(('/api/settings', '/api/settings/test'))

def handle_post(self, route: str, context: DashboardRequestContext) -> None:
    job_catalog_path = context.job_catalog_path
    llm_config_path = context.llm_config_path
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

    if route == "/api/settings/test":
        try:
            payload = self._read_json_body(max_bytes=32_000)
            test_api_connection(
                llm_config_path=llm_config_path,
                tencent_config_path=job_catalog_path.parent / "job_catalog.toml",
                payload=payload,
            )
            self._send_json(200, {"ok": True})
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "连接测试失败，请稍后重试。"})
        return
