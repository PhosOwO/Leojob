from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

from jat.capture import inspect_capture
from jat.capture.session_import import SessionImportError
from jat.company import default_catalog, validate_company_key


def import_capture_payload(
    *,
    payload: dict[str, object],
    captures_dir: Path,
) -> Path:
    payload = normalize_capture_payload(payload)
    company_value = payload.get("company")
    if not isinstance(company_value, str) or not company_value.strip():
        raise SessionImportError("capture payload is missing company")

    try:
        company = validate_company_key(company_value)
    except ValueError as exc:
        raise SessionImportError(str(exc)) from exc

    requests = payload.get("requests")
    if not isinstance(requests, list):
        raise SessionImportError("capture payload is missing requests")

    captures_dir.mkdir(parents=True, exist_ok=True)
    payload = _ensure_capture_uuid({**payload, "company": company})
    if requests:
        path = captures_dir / f"{company}-latest.json"
    else:
        # An empty retry should remain available for diagnostics without
        # replacing the latest valid capture used by sync and rule matching.
        path = captures_dir / f"{company}-empty-{uuid4()}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def normalize_capture_payload(payload: dict[str, object]) -> dict[str, object]:
    payload = _ensure_capture_uuid(payload)
    company_value = payload.get("company")
    if not isinstance(company_value, str) or not company_value.strip():
        return payload

    company = validate_company_key(company_value)
    catalog = default_catalog()
    company_rule = catalog.resolve_company_key(company)
    if company_rule is not None:
        rule = catalog.companies_by_key.get(company_rule)
    elif _should_resolve_company_from_host(payload, company):
        rule = _company_rule_from_capture_hosts(payload)
    else:
        rule = None

    if rule is None:
        return payload

    normalized = {**payload, "company": rule.key}
    label = payload.get("companyLabel") or payload.get("company_label")
    if not isinstance(label, str) or not label.strip() or _looks_like_host_label(label):
        normalized["companyLabel"] = rule.label
    if not isinstance(payload.get("provider"), str) or not str(payload.get("provider")).strip():
        if rule.provider:
            normalized["provider"] = rule.provider
    return normalized


def session_payload_from_capture(payload: dict[str, object]) -> dict[str, object] | None:
    payload = normalize_capture_payload(payload)
    company = str(payload.get("company") or "").strip().lower()
    if not company:
        return None

    candidates = inspect_capture(payload)
    has_jd_dom_probe = company == "jd" and _has_dom_probe(payload)
    if not candidates and not has_jd_dom_probe:
        return None

    request = _request_for_candidate(payload, candidates[0]) if candidates else _first_request(payload)
    if request is None:
        return None

    url = str(request.get("url") or payload.get("pageUrl") or "")
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return None

    session: dict[str, object] = {
        "company": company,
        "enabled": True,
        "base_url": f"{parsed.scheme}://{parsed.netloc}",
    }

    company_label = payload.get("companyLabel") or payload.get("company_label")
    if isinstance(company_label, str) and company_label.strip():
        session["company_label"] = company_label.strip()

    mode = payload.get("mode")
    if isinstance(mode, str) and mode.strip():
        session["mode"] = mode.strip().lower()

    provider = payload.get("provider")
    if isinstance(provider, str) and provider.strip():
        session["provider"] = provider.strip().lower()

    if has_jd_dom_probe:
        session["mode"] = "manual_query"
        session["provider"] = "dom"

    headers = request.get("requestHeaders")
    if isinstance(headers, dict):
        clean_headers = {str(key).lower(): str(value) for key, value in headers.items() if str(value).strip()}
        if _has_auth_header(clean_headers):
            session["headers"] = clean_headers

    if candidates:
        candidate = candidates[0]
        applications: dict[str, object] = {
            "method": candidate.method,
            "url": candidate.relative_url,
            "items_path": candidate.items_path,
            "job_title_path": candidate.job_title_path,
            "status_path": candidate.status_path,
            "source_url": str(payload.get("pageUrl") or ""),
        }
        if candidate.id_path:
            applications["id_path"] = candidate.id_path

        request_body = request.get("requestBody")
        if isinstance(request_body, dict):
            applications["payload"] = request_body

        session["applications"] = applications

    return session


def _has_dom_probe(payload: dict[str, object]) -> bool:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        return False
    for request in requests:
        if not isinstance(request, dict):
            continue
        response_json = request.get("responseJson")
        if isinstance(response_json, dict) and response_json.get("domProbe") is True:
            return True
    return False


def _request_for_candidate(payload: dict[str, object], candidate: object) -> dict[str, object] | None:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        return None
    for request in requests:
        if not isinstance(request, dict):
            continue
        if str(request.get("url") or "") == getattr(candidate, "url", ""):
            return request
    return None


def _first_request(payload: dict[str, object]) -> dict[str, object] | None:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        return None
    return next((request for request in requests if isinstance(request, dict)), None)


def _has_auth_header(headers: dict[str, str]) -> bool:
    return any(
        str(headers.get(name) or "").strip()
        for name in ["cookie", "authorization", "csrftoken", "x-csrf-token", "x-xsrf-token"]
    )


def _company_rule_from_capture_hosts(payload: dict[str, object]) -> object | None:
    catalog = default_catalog()
    for url in _capture_urls(payload):
        parsed = urlparse(url)
        if not parsed.hostname:
            continue
        rule = catalog.company_for_host(parsed.hostname)
        if rule is not None:
            return rule
    return None


def _capture_urls(payload: dict[str, object]) -> list[str]:
    urls = [str(payload.get("pageUrl") or "")]
    requests = payload.get("requests")
    if isinstance(requests, list):
        urls.extend(str(request.get("url") or "") for request in requests if isinstance(request, dict))
    return [url for url in urls if url]


def _looks_like_host_label(value: str) -> bool:
    text = value.strip()
    return "." in text and " " not in text and all("\u4e00" > char or char > "\u9fff" for char in text)


def _should_resolve_company_from_host(payload: dict[str, object], company: str) -> bool:
    label = payload.get("companyLabel") or payload.get("company_label")
    if isinstance(label, str) and _looks_like_host_label(label):
        return True

    for url in _capture_urls(payload):
        host = urlparse(url).hostname
        if host and company == _host_slug(host):
            return True
    return False


def _host_slug(host: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", host.lower()).strip("-")


def _ensure_capture_uuid(payload: dict[str, object]) -> dict[str, object]:
    capture_uuid = payload.get("capture_uuid") or payload.get("captureUuid")
    if isinstance(capture_uuid, str) and capture_uuid.strip():
        return {**payload, "capture_uuid": capture_uuid.strip()}
    return {**payload, "capture_uuid": str(uuid4())}


