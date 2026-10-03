from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

from job.capture import inspect_capture
from job.capture.session_import import SessionImportError
from job.company import validate_company_key


def import_capture_payload(
    *,
    payload: dict[str, object],
    captures_dir: Path,
) -> Path:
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
    payload = {**payload, "company": company}
    path = captures_dir / f"{company}-latest.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def session_payload_from_capture(payload: dict[str, object]) -> dict[str, object] | None:
    company = str(payload.get("company") or "").strip().lower()
    if not company:
        return None

    candidates = inspect_capture(payload)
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

    mode = payload.get("mode")
    if isinstance(mode, str) and mode.strip():
        session["mode"] = mode.strip().lower()

    provider = payload.get("provider")
    if isinstance(provider, str) and provider.strip():
        session["provider"] = provider.strip().lower()

    if company == "jd" and _has_dom_probe(payload):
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


