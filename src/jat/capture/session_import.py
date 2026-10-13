from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from jat.company import validate_company_key


class SessionImportError(ValueError):
    pass


def import_session_payload_to_sessions(
    *,
    payload: dict[str, object],
    sessions_path: Path,
) -> None:
    company_value = payload.get("company")
    if not isinstance(company_value, str) or not company_value.strip():
        raise SessionImportError("session payload is missing company")

    try:
        company_key = validate_company_key(company_value)
    except ValueError as exc:
        raise SessionImportError(str(exc)) from exc

    raw_config = _load_raw_toml(sessions_path)
    company_config = raw_config.setdefault(company_key, {})
    company_config["enabled"] = True

    company_label = payload.get("company_label") or payload.get("companyLabel")
    if isinstance(company_label, str) and company_label.strip():
        company_config["company_label"] = company_label.strip()

    mode = payload.get("mode")
    if isinstance(mode, str) and mode.strip():
        company_config["mode"] = mode.strip().lower()

    provider = payload.get("provider")
    if isinstance(provider, str) and provider.strip():
        company_config["provider"] = provider.strip().lower()

    base_url = payload.get("base_url")
    if isinstance(base_url, str) and base_url:
        company_config["base_url"] = base_url

    headers = payload.get("headers")
    if isinstance(headers, dict):
        captured_headers = {
            str(key).lower(): str(value)
            for key, value in headers.items()
            if str(value).strip()
        }
        if payload.get("headers_complete") is True:
            # A paired webRequest record represents the actual outgoing header set.
            # Replacing it prevents old auth or browser headers from leaking into
            # a newly generated Session.
            saved_headers = captured_headers
        else:
            saved_headers = dict(company_config.get("headers") or {})
            saved_headers.update(captured_headers)
        company_config["headers"] = saved_headers
        _require_auth_header(saved_headers)

    applications = payload.get("applications")
    if isinstance(applications, dict):
        company_config["applications"] = _clean_config_dict(applications)

    sessions_path.parent.mkdir(parents=True, exist_ok=True)
    sessions_path.write_text(_dumps_toml(raw_config), encoding="utf-8")


def _require_auth_header(headers: dict[object, object]) -> None:
    cookie = str(headers.get("cookie") or "").strip()
    authorization = str(headers.get("authorization") or "").strip()
    csrftoken = str(headers.get("csrftoken") or "").strip()
    x_csrf = str(headers.get("x-csrf") or "").strip()
    x_csrf_token = str(headers.get("x-csrf-token") or "").strip()
    x_xsrf_token = str(headers.get("x-xsrf-token") or "").strip()
    aj_session_id = str(headers.get("ajsessionid") or headers.get("ajSessionId") or "").strip()
    if not any([cookie, authorization, csrftoken, x_csrf, x_csrf_token, x_xsrf_token, aj_session_id]):
        raise SessionImportError("session payload is missing cookie, authorization, or csrf token")


def _clean_config_dict(values: dict[object, object]) -> dict[str, object]:
    cleaned: dict[str, object] = {}
    for key, value in values.items():
        key_text = str(key)
        if isinstance(value, dict):
            nested = _clean_config_dict(value)
            if nested:
                cleaned[key_text] = nested
            continue
        if isinstance(value, list | tuple):
            items = [str(item).strip() for item in value if str(item).strip() and str(item).strip().upper() != "TODO"]
            if items:
                cleaned[key_text] = items
            continue

        value_text = str(value).strip()
        if not value_text or value_text.upper() == "TODO":
            continue
        cleaned[key_text] = value
    return cleaned


def _load_raw_toml(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _dumps_toml(config: dict[str, object]) -> str:
    lines = [
        "# Local browser session data.",
        "# Do not commit real cookies.",
        "",
    ]

    for company, values in config.items():
        if not isinstance(values, dict):
            continue

        company_key = _toml_key(str(company))
        lines.append(f"[{company_key}]")
        for key, value in values.items():
            if isinstance(value, dict):
                continue
            lines.append(f"{key} = {_toml_value(value)}")
        lines.append("")

        for section_name in ["headers", "applications"]:
            section = values.get(section_name)
            if isinstance(section, dict):
                lines.append(f"[{company_key}.{section_name}]")
                for key, value in section.items():
                    if isinstance(value, dict):
                        continue
                    lines.append(f"{_toml_key(str(key))} = {_toml_value(value)}")
                lines.append("")

                for key, value in section.items():
                    if isinstance(value, dict):
                        lines.append(f"[{company_key}.{section_name}.{_toml_key(str(key))}]")
                        for nested_key, nested_value in value.items():
                            lines.append(f"{_toml_key(str(nested_key))} = {_toml_value(nested_value)}")
                        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _toml_key(key: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]+", key):
        return key
    return json.dumps(key, ensure_ascii=False)


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, list | tuple):
        return "[" + ", ".join(json.dumps(str(item), ensure_ascii=False) for item in value) + "]"
    return json.dumps(str(value), ensure_ascii=False)
