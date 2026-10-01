from __future__ import annotations

import tomllib
from pathlib import Path

from job_excel.models import ApplicationEndpointConfig, ApplicationStatus, SessionConfig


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
            mode=str(values.get("mode", "auto")).strip().lower() or "auto",
            provider=_optional_config_value(values.get("provider")),
            applications=_parse_applications(values.get("applications")),
            status_map=_parse_status_map(values.get("status_map")),
        )

    return configs


def _parse_applications(raw: object) -> ApplicationEndpointConfig | None:
    if not isinstance(raw, dict):
        return None

    if not raw.get("url"):
        return None

    payload = raw.get("payload") or {}
    if not isinstance(payload, dict):
        payload = {}

    return ApplicationEndpointConfig(
        method=str(raw.get("method", "GET")).upper(),
        url=str(raw["url"]),
        items_path=_optional_config_value(raw.get("items_path")),
        job_title_path=_optional_config_value(raw.get("job_title_path")),
        status_path=_optional_config_value(raw.get("status_path")),
        id_path=_optional_config_value(raw.get("id_path")),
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


def _parse_status_map(raw: object) -> dict[str, ApplicationStatus]:
    if not isinstance(raw, dict):
        return {}

    result: dict[str, ApplicationStatus] = {}
    for raw_status, normalized in raw.items():
        try:
            result[str(raw_status)] = ApplicationStatus(str(normalized))
        except ValueError:
            result[str(raw_status)] = ApplicationStatus.UNKNOWN
    return result
