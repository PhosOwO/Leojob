from __future__ import annotations

import tomllib
from pathlib import Path

from jat.core.models import ApplicationEndpointConfig, SessionConfig
from jat.core.request_payload import request_payload_from_config


def load_session_configs(path: Path) -> dict[str, SessionConfig]:
    if not path.exists():
        return {}

    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    configs: dict[str, SessionConfig] = {}

    for company, values in raw.items():
        if not isinstance(values, dict):
            continue

        headers = values.get("headers") or {}
        if not isinstance(headers, dict):
            headers = {}

        configs[company.lower()] = SessionConfig(
            company=company.lower(),
            enabled=bool(values.get("enabled", False)),
            base_url=values.get("base_url"),
            headers={str(key): str(value) for key, value in headers.items()},
            company_label=_optional_config_value(values.get("company_label")),
            mode=str(values.get("mode", "auto")).strip().lower() or "auto",
            provider=_optional_config_value(values.get("provider")),
            applications=_parse_applications(values.get("applications")),
        )

    return configs


def _parse_applications(raw: object) -> ApplicationEndpointConfig | None:
    if not isinstance(raw, dict):
        return None

    if not raw.get("url"):
        return None

    payload = request_payload_from_config(raw)

    return ApplicationEndpointConfig(
        method=str(raw.get("method", "GET")).upper(),
        url=str(raw["url"]),
        items_path=_optional_config_value(raw.get("items_path")),
        job_title_path=_optional_config_value(raw.get("job_title_path")),
        status_path=_optional_config_value(raw.get("status_path")),
        id_path=_optional_config_value(raw.get("id_path")),
        applied_at_path=_optional_config_value(raw.get("applied_at_path")),
        job_title_paths=_path_tuple(raw.get("job_title_paths")),
        status_paths=_path_tuple(raw.get("status_paths")),
        id_paths=_path_tuple(raw.get("id_paths")),
        applied_at_paths=_path_tuple(raw.get("applied_at_paths")),
        status_map=_string_map(raw.get("status_map")),
        source_url=_optional_config_value(raw.get("source_url")),
        payload=dict(payload),
    )


def _optional_config_value(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() == "TODO":
        return None
    return text


def _string_map(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(item) for key, item in value.items()}


def _path_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(text for item in value if (text := _optional_config_value(item)))



