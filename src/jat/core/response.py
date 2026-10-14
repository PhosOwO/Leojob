"""Shared conservative validation for captured and live API responses."""
from __future__ import annotations

import re
from typing import TypedDict


class ResponseClassification(TypedDict, total=False):
    kind: str
    query_available: bool
    business_code: str | int | float | None
    required_field: str
    http_status: int | None
    response_type: str


_MISSING_FIELD = re.compile(r"([A-Za-z][A-Za-z0-9_]{0,63})不能为空")
_LOGIN_TEXT = re.compile(r"login|log.?in|sign.?in|登录|未登录|会话失效|session.?expired", re.I)
_PERMISSION_TEXT = re.compile(r"forbidden|permission|unauthori[sz]ed|无权限|权限不足|禁止访问", re.I)
_FAILURE_CODES = {"401", "403", "419", "422", "429", "500", "ERROR", "FAIL", "FAILED", "INVALID", "UNAUTHORIZED", "FORBIDDEN"}
_SUCCESS_CODES = {"0", "200", "OK", "SUCCESS", "SUCCEEDED"}


def classify_response(request: object) -> ResponseClassification:
    """Separate transport availability from response meaning and parseability."""
    if not isinstance(request, dict):
        return {"kind": "undetermined", "response_type": "unknown"}
    raw_status = request.get("responseStatus")
    try:
        status = int(raw_status) if raw_status is not None else None
    except (TypeError, ValueError):
        status = None
    response = request.get("responseJson")
    parse_state = request.get("responseParseStatus")
    result: ResponseClassification = {"http_status": status}
    body_nonempty = response is not None and not (
        isinstance(response, (str, bytes)) and not response.strip()
    )
    if parse_state in {"invalid_json", "non_json"} and request.get("responseBodyCaptured") is True:
        body_nonempty = True
    if parse_state == "binary" and int(request.get("responseBodySize") or 0) > 0:
        body_nonempty = True
    result["query_available"] = status == 200 and body_nonempty
    if (request.get("captureKind") == "dom_probe" or str(request.get("method") or "").upper() == "DOM") and isinstance(response, dict) and response.get("domProbe") is True:
        result.update(kind="valid", response_type="page_probe")
        return result
    if status is not None and status != 200:
        result.update(kind="http_error", response_type=_response_type(response))
        return result
    body_captured = bool(request.get("responseBodyCaptured")) or parse_state in {"json", "invalid_json", "non_json", "binary", "empty"} or "responseJson" in request and response is not None
    if not body_captured:
        result.update(kind="missing_response", response_type="missing")
        return result
    if parse_state in {"invalid_json", "non_json"}:
        result.update(kind="invalid_json" if parse_state == "invalid_json" else "non_json", response_type=str(parse_state))
        return result
    if parse_state == "binary":
        result.update(kind="non_json", response_type="binary")
        return result
    if parse_state == "network_error":
        result.update(kind="network_error", response_type="unavailable")
        return result
    if parse_state == "empty":
        result.update(kind="missing_response", response_type="empty")
        return result
    if not body_nonempty:
        result.update(kind="missing_response", response_type="empty")
        return result
    result["response_type"] = _response_type(response)
    failure = classify_business_failure(response)
    if failure:
        result.update(failure)
        return result
    candidates = _objects(response)
    code = next((obj.get("code") for obj in candidates if obj.get("code") is not None), None)
    message = " ".join(str(obj.get(key) or "") for obj in candidates for key in ("message", "msg", "error"))
    result["business_code"] = _safe_code(code)
    if _LOGIN_TEXT.search(message) or str(code).upper() in {"401", "419", "UNAUTHORIZED", "TOKEN_EXPIRED", "LOGIN_REQUIRED"}:
        result["kind"] = "login_invalid"
        return result
    if _PERMISSION_TEXT.search(message) or str(code).upper() in {"403", "FORBIDDEN", "NO_PERMISSION"}:
        result["kind"] = "permission_denied"
        return result
    missing = _MISSING_FIELD.search(message)
    if missing:
        result.update(kind="required_field_missing", required_field=missing.group(1))
        return result
    if any(obj.get("success") is True for obj in candidates) or code is not None and str(code).upper() in _SUCCESS_CODES:
        result["kind"] = "valid"
        return result
    if code is not None and str(code).upper() in _FAILURE_CODES:
        result["kind"] = "business_rejected"
        return result
    if code is not None:
        result["kind"] = "undetermined"
        return result
    if any("data" in obj and obj.get("data") is None for obj in candidates):
        result["kind"] = "undetermined"
        return result
    if status == 200:
        result["kind"] = "valid"
        return result
    result["kind"] = "undetermined"
    return result


def classify_business_failure(response: object) -> ResponseClassification | None:
    """Return explicit business rejection metadata, independent of HTTP status."""
    for candidate in _objects(response):
        code = candidate.get("code")
        message = " ".join(str(candidate.get(key) or "") for key in ("message", "msg", "error"))
        missing = _MISSING_FIELD.search(message)
        if missing:
            return {"kind": "required_field_missing", "business_code": _safe_code(code), "required_field": missing.group(1)}
        if candidate.get("success") is False:
            return {"kind": "business_rejected", "business_code": _safe_code(code)}
        code_text = str(code).upper() if code is not None else ""
        if code_text in _FAILURE_CODES and code_text not in {"401", "403"}:
            return {"kind": "business_rejected", "business_code": _safe_code(code)}
    return None


def _objects(value: object) -> list[dict[str, object]]:
    if not isinstance(value, dict):
        return []
    objects = [value]
    for key in ("data", "result"):
        child = value.get(key)
        if isinstance(child, dict):
            objects.append(child)
    return objects


def _response_type(value: object) -> str:
    if value is None:
        return "json_null"
    if isinstance(value, dict):
        return "json_object"
    if isinstance(value, list):
        return "json_array"
    if isinstance(value, bool):
        return "json_boolean"
    if isinstance(value, (int, float)):
        return "json_number"
    return "json_string"


def _safe_code(value: object) -> str | int | float | None:
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return value if len(str(value)) <= 40 else None
    return None
