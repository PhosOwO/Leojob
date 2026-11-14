from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

from jat.capture import inspect_capture
from jat.capture.session_import import SessionImportError
from jat.company import default_catalog, validate_company_key
from jat.core.response import classify_response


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
    persisted_payload = _strip_capture_credentials(payload)
    path.write_text(json.dumps(persisted_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _strip_capture_credentials(payload: dict[str, object]) -> dict[str, object]:
    """Retain credentials only for requests verified as personal application APIs."""
    return _retain_verified_request_credentials(payload)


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

    normalized = payload
    if rule is not None:
        normalized = {**payload, "company": rule.key}
        label = payload.get("companyLabel") or payload.get("company_label")
        if not isinstance(label, str) or not label.strip() or _looks_like_host_label(label):
            normalized["companyLabel"] = rule.label
        if not isinstance(payload.get("provider"), str) or not str(payload.get("provider")).strip():
            if rule.provider:
                normalized["provider"] = rule.provider
    return _retain_verified_request_credentials(normalized)


def _retain_verified_request_credentials(payload: dict[str, object]) -> dict[str, object]:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        return payload
    verified_indices = {candidate.request_index for candidate in inspect_capture(payload)}
    from jat.capture.discovery import discover_candidates

    verified_indices.update(candidate.request_index for candidate in discover_candidates(payload))
    company = str(payload.get("company") or "").lower()
    if company:
        from jat.capture.rules import _find_request, empty_rule, load_all_rules

        for rule in load_all_rules():
            if rule.company != company:
                continue
            matched = empty_rule(payload, company, [rule])
            if matched is not None:
                matched_request = _find_request(payload, matched)
                verified_indices.update(index for index, request in enumerate(requests) if request is matched_request)
    sensitive_headers = {"cookie", "authorization", "ajsessionid", "csrftoken", "x-csrf-token", "x-xsrf-token",
                         "x-csrf", "x-appkey", "x-channel", "x-usertype"}
    cleaned_requests = []
    changed = False
    for index, request in enumerate(requests):
        if not isinstance(request, dict) or index in verified_indices:
            cleaned_requests.append(request)
            continue
        header_key = "requestHeaders" if isinstance(request.get("requestHeaders"), dict) else "headers"
        headers = request.get(header_key)
        if not isinstance(headers, dict):
            cleaned_requests.append(request)
            continue
        safe_headers = {key: value for key, value in headers.items() if str(key).lower() not in sensitive_headers}
        if len(safe_headers) != len(headers):
            changed = True
            request = {**request, header_key: safe_headers}
        cleaned_requests.append(request)
    return {**payload, "requests": cleaned_requests} if changed else payload


def session_payload_from_capture(payload: dict[str, object], *, request_index: int | None = None) -> dict[str, object] | None:
    payload = normalize_capture_payload(payload)
    company = str(payload.get("company") or "").strip().lower()
    if not company:
        return None

    candidates = inspect_capture(payload)
    if not candidates:
        # A validated personal endpoint can still be queried when its status is
        # empty or encoded as an unmapped code; status parsing is independent.
        from jat.capture.discovery import discover_candidates
        candidates = discover_candidates(payload)
    has_jd_dom_probe = company == "jd" and _has_dom_probe(payload)
    if not candidates and not has_jd_dom_probe:
        return None
    candidate = None
    if request_index is not None and candidates:
        candidate = next((item for item in candidates if item.request_index == request_index), None)
        if candidate is None:
            return None

    requests = payload.get("requests")
    if request_index is not None:
        request = requests[request_index] if isinstance(requests, list) and 0 <= request_index < len(requests) else None
        if not isinstance(request, dict) or classify_response(request).get("kind") != "valid":
            return None
    else:
        candidate = candidate or (candidates[0] if candidates else None)
        if candidate is not None:
            request = _request_for_candidate(payload, candidate)
        elif has_jd_dom_probe:
            request = next((item for item in requests if isinstance(item, dict) and isinstance(item.get("responseJson"), dict)
                            and item["responseJson"].get("domProbe") is True), None) if isinstance(requests, list) else None
        else:
            request = None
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

    headers = request.get("requestHeaders") if candidates else None
    if isinstance(headers, dict):
        allowed_headers = {"cookie", "authorization", "ajsessionid", "csrftoken", "x-csrf-token", "x-xsrf-token",
                           "content-type", "accept", "accept-language", "origin", "referer", "user-agent",
                           "sec-fetch-dest", "sec-fetch-mode", "sec-fetch-site", "sec-ch-ua", "sec-ch-ua-mobile",
                           "sec-ch-ua-platform", "x-appkey", "x-channel", "x-csrf", "x-usertype", "x-requested-with"}
        clean_headers = {str(key).lower(): str(value) for key, value in headers.items()
                         if str(key).lower() in allowed_headers and str(value).strip()}
        if _has_auth_header(clean_headers):
            session["headers"] = clean_headers
            session["headers_complete"] = request.get("requestHeadersComplete") is True
    if candidates and "headers" not in session:
        return None

    if candidate is not None:
        applications: dict[str, object] = {
            "method": candidate.method,
            "url": getattr(candidate, "relative_url", None) or getattr(candidate, "url_path", ""),
            "items_path": getattr(candidate, "items_path", None) or getattr(candidate, "array_path", ""),
            "job_title_path": candidate.job_title_path,
            "status_path": candidate.status_path,
            "source_url": str(payload.get("pageUrl") or ""),
        }
        if candidate.id_path:
            applications["id_path"] = candidate.id_path

        request_body = request.get("requestBody")
        if (request.get("requestBodyCaptured") is True or "requestBody" in request) and isinstance(request_body, dict):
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
    index = getattr(candidate, "request_index", -1)
    if isinstance(index, int) and 0 <= index < len(requests):
        request = requests[index]
        if isinstance(request, dict) and classify_response(request).get("kind") == "valid":
            return request
        return None
    for request in requests:
        if not isinstance(request, dict):
            continue
        if (str(request.get("url") or "") == getattr(candidate, "url", "")
                and classify_response(request).get("kind") == "valid"):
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
        for name in ["cookie", "authorization", "csrftoken", "x-csrf", "x-csrf-token", "x-xsrf-token", "ajsessionid"]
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


