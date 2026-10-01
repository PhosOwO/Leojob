from __future__ import annotations

import argparse
import json
import re
import tomllib
from pathlib import Path
from urllib.parse import urlparse


class FetchImportError(ValueError):
    pass


ALLOWED_COMPANIES = {"kuaishou", "jd", "tencent", "netease", "dji"}


def import_fetch_to_sessions(
    *,
    company: str,
    fetch_text: str,
    sessions_path: Path,
) -> None:
    parsed = parse_fetch(fetch_text)
    raw_config = _load_raw_toml(sessions_path)
    company_key = company.lower()
    company_config = raw_config.setdefault(company_key, {})

    company_config["enabled"] = True
    company_config["base_url"] = parsed["base_url"]

    headers = dict(company_config.get("headers") or {})
    headers.update(parsed["headers"])
    company_config["headers"] = headers

    company_config["applications"] = _application_config_for(company_key, parsed["url"], parsed["method"])

    sessions_path.parent.mkdir(parents=True, exist_ok=True)
    sessions_path.write_text(_dumps_toml(raw_config), encoding="utf-8")


def import_session_payload_to_sessions(
    *,
    payload: dict[str, object],
    sessions_path: Path,
) -> None:
    company_value = payload.get("company")
    if not isinstance(company_value, str) or not company_value.strip():
        raise FetchImportError("session payload is missing company")

    company_key = company_value.strip().lower()
    if company_key not in ALLOWED_COMPANIES:
        raise FetchImportError(f"unsupported company: {company_key}")

    raw_config = _load_raw_toml(sessions_path)
    company_config = raw_config.setdefault(company_key, {})
    company_config["enabled"] = True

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
        existing_headers = dict(company_config.get("headers") or {})
        existing_headers.update(
            {
                str(key).lower(): str(value)
                for key, value in headers.items()
                if str(value).strip()
            }
        )
        company_config["headers"] = existing_headers
        _require_auth_header(existing_headers)

    applications = payload.get("applications")
    if isinstance(applications, dict):
        company_config["applications"] = _clean_config_dict(applications)

    status_map = payload.get("status_map")
    if isinstance(status_map, dict):
        company_config["status_map"] = {str(key): str(value) for key, value in status_map.items()}

    sessions_path.parent.mkdir(parents=True, exist_ok=True)
    sessions_path.write_text(_dumps_toml(raw_config), encoding="utf-8")


def _require_auth_header(headers: dict[object, object]) -> None:
    cookie = str(headers.get("cookie") or "").strip()
    authorization = str(headers.get("authorization") or "").strip()
    csrftoken = str(headers.get("csrftoken") or "").strip()
    x_csrf_token = str(headers.get("x-csrf-token") or "").strip()
    x_xsrf_token = str(headers.get("x-xsrf-token") or "").strip()
    if not any([cookie, authorization, csrftoken, x_csrf_token, x_xsrf_token]):
        raise FetchImportError("session payload is missing cookie, authorization, or csrf token")


def parse_fetch(fetch_text: str) -> dict[str, object]:
    url = _extract_fetch_url(fetch_text)
    options = _extract_fetch_options(fetch_text)
    headers = options.get("headers") or {}
    if not isinstance(headers, dict):
        raise FetchImportError("fetch headers must be an object")

    parsed_url = urlparse(url)
    if not parsed_url.scheme or not parsed_url.netloc:
        raise FetchImportError(f"fetch URL is not absolute: {url}")

    method = str(options.get("method") or "GET").upper()
    clean_headers = {str(key).lower(): str(value) for key, value in headers.items()}

    return {
        "url": url,
        "base_url": f"{parsed_url.scheme}://{parsed_url.netloc}",
        "method": method,
        "headers": clean_headers,
    }


def _extract_fetch_url(fetch_text: str) -> str:
    match = re.search(r"fetch\(\s*([\"'])(?P<url>.+?)\1\s*,", fetch_text, flags=re.DOTALL)
    if not match:
        raise FetchImportError("could not find fetch URL")

    return _unwrap_markdown_url(match.group("url"))


def _extract_fetch_options(fetch_text: str) -> dict[str, object]:
    start_match = re.search(r"fetch\(\s*[\"'].+?[\"']\s*,\s*", fetch_text, flags=re.DOTALL)
    if not start_match:
        raise FetchImportError("could not find fetch options")

    start = start_match.end()
    depth = 0
    in_string: str | None = None
    escape = False

    for index in range(start, len(fetch_text)):
        char = fetch_text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == in_string:
                in_string = None
            continue

        if char in ('"', "'"):
            in_string = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                options_text = fetch_text[start : index + 1]
                return json.loads(options_text)

    raise FetchImportError("could not parse fetch options object")


def _unwrap_markdown_url(url: str) -> str:
    markdown_match = re.fullmatch(r"\[(?P<label>.+?)\]\((?P<url>.+?)\)", url)
    if markdown_match:
        return markdown_match.group("url")
    return url


def _application_config_for(company: str, url: object, method: object) -> dict[str, object]:
    if company != "kuaishou":
        raise FetchImportError(f"company is not supported by import-fetch yet: {company}")

    url_text = str(url)
    parsed = urlparse(url_text)
    relative_url = parsed.path + (f"?{parsed.query}" if parsed.query else "")

    if "/apply/record/list" not in parsed.path:
        raise FetchImportError("kuaishou fetch URL is not the application record list endpoint")

    return {
        "method": str(method).upper(),
        "url": relative_url,
        "items_path": "result.list",
        "job_title_path": "applyPositionName",
        "status_path": "applyStageCode",
        "id_path": "applyCode",
        "source_url": "https://campus.kuaishou.cn/recruit/campus/e/#/campus/my-apply",
    }


def _clean_config_dict(values: dict[object, object]) -> dict[str, object]:
    cleaned: dict[str, object] = {}
    for key, value in values.items():
        key_text = str(key)
        if isinstance(value, dict):
            nested = _clean_config_dict(value)
            if nested:
                cleaned[key_text] = nested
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

        lines.append(f"[{company}]")
        for key, value in values.items():
            if isinstance(value, dict):
                continue
            lines.append(f"{key} = {_toml_value(value)}")
        lines.append("")

        for section_name in ["headers", "applications", "status_map"]:
            section = values.get(section_name)
            if isinstance(section, dict):
                lines.append(f"[{company}.{section_name}]")
                for key, value in section.items():
                    if isinstance(value, dict):
                        continue
                    lines.append(f"{_toml_key(str(key))} = {_toml_value(value)}")
                lines.append("")

                for key, value in section.items():
                    if isinstance(value, dict):
                        lines.append(f"[{company}.{section_name}.{key}]")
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
    return json.dumps(str(value), ensure_ascii=False)


def import_fetch_from_args(args: argparse.Namespace) -> None:
    if args.fetch_file:
        fetch_text = args.fetch_file.read_text(encoding="utf-8")
    else:
        import sys

        fetch_text = sys.stdin.read()

    import_fetch_to_sessions(
        company=args.company,
        fetch_text=fetch_text,
        sessions_path=args.sessions,
    )
