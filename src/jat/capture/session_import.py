from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from jat.company import validate_company_key
from jat.core.request_payload import (
    RequestPayloadError,
    dumps_request_payload,
    normalize_request_payload,
    request_payload_from_config,
    request_payloads_equal,
)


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
    expected_request_payload: dict[str, object] | None = None
    if isinstance(applications, dict):
        applications_without_payload = {
            key: value for key, value in applications.items() if str(key) != "payload"
        }
        cleaned_applications = _clean_config_dict(applications_without_payload)
        if "payload" in applications:
            try:
                expected_request_payload = normalize_request_payload(applications["payload"])
                cleaned_applications["payload_json"] = dumps_request_payload(expected_request_payload)
            except RequestPayloadError as exc:
                raise SessionImportError(str(exc)) from exc
        company_config["applications"] = cleaned_applications

    sessions_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = _dumps_toml(raw_config)
    try:
        reloaded = tomllib.loads(serialized)
    except tomllib.TOMLDecodeError as exc:
        raise SessionImportError("generated session TOML is invalid") from exc
    if expected_request_payload is not None:
        try:
            reloaded_applications = reloaded[company_key]["applications"]
            reloaded_payload = request_payload_from_config(reloaded_applications)
        except (KeyError, TypeError, RequestPayloadError) as exc:
            raise SessionImportError("request payload was not preserved after session serialization") from exc
        if not request_payloads_equal(expected_request_payload, reloaded_payload):
            raise SessionImportError("request payload types changed after session serialization")
    sessions_path.write_text(serialized, encoding="utf-8")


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
            items = [_clean_config_value(item) for item in value]
            items = [item for item in items if item is not _OMIT]
            if items:
                cleaned[key_text] = items
            continue
        cleaned_value = _clean_config_value(value)
        if cleaned_value is not _OMIT:
            cleaned[key_text] = cleaned_value
    return cleaned


_OMIT = object()


def _clean_config_value(value: object) -> object:
    if value is None:
        return _OMIT
    if isinstance(value, str):
        text = value.strip()
        return _OMIT if not text or text.upper() == "TODO" else value
    if isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, dict):
        nested = _clean_config_dict(value)
        return nested if nested else _OMIT
    if isinstance(value, (list, tuple)):
        items = [_clean_config_value(item) for item in value]
        filtered = [item for item in items if item is not _OMIT]
        return filtered if filtered else _OMIT
    text = str(value).strip()
    return _OMIT if not text or text.upper() == "TODO" else text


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
        _append_toml_table(lines, (_toml_key(str(company)),), values)

    return "\n".join(lines).rstrip() + "\n"


def _append_toml_table(lines: list[str], path: tuple[str, ...], values: dict[object, object]) -> None:
    lines.append(f"[{'.'.join(path)}]")
    for key, value in values.items():
        if isinstance(value, dict):
            continue
        lines.append(f"{_toml_key(str(key))} = {_toml_value(value)}")
    lines.append("")
    for key, value in values.items():
        if isinstance(value, dict):
            _append_toml_table(lines, (*path, _toml_key(str(key))), value)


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
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        items = ", ".join(
            f"{_toml_key(str(key))} = {_toml_value(item)}" for key, item in value.items()
        )
        return "{ " + items + " }"
    return json.dumps(str(value), ensure_ascii=False)
