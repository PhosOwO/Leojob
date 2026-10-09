"""Diagnostics persist structural evidence, never response bodies or credentials."""
from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit


EVIDENCE_KEYS = {
    "url", "method", "http_status", "business_code", "exception_type", "line", "column",
    "items_path", "job_title_path", "status_path", "actual_type", "request_index",
    "requests_seen", "json_responses", "applications_found", "rows_updated", "skipped",
    "candidate_count", "capture_uuid", "raw_status", "source", "failure_kind", "score",
    "confidence", "status_mapped", "fallback", "parsed_count", "stage_name", "recovered_count",
}


def safe_text(value: object, limit: int = 300) -> str:
    text = str(value)[:limit]
    text = re.sub(r"(?i)(cookie)\s*[:=]\s*[^\r\n]+", r"\1=[已隐藏]", text)
    text = re.sub(r"(?i)(authorization)\s*[:=]\s*(?:bearer\s+)?[^\s,;]+", r"\1=[已隐藏]", text)
    text = re.sub(r"(?i)(csrf(?:[-_ ]?token)?|captcha|verification(?:[-_ ]?code)?|token|cookie|authorization|password|secret|session|验证码)\s*[:=：]\s*[^\s,;]+", r"\1=[已隐藏]", text)
    text = re.sub(r"(?i)bearer\s+[^\s,;]+", "Bearer [已隐藏]", text)
    return re.sub(r"\b1[3-9]\d{9}\b|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[已隐藏]", text)


def sanitize_evidence(evidence: dict[str, object]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in evidence.items():
        if key not in EVIDENCE_KEYS or value is None or isinstance(value, (dict, list, tuple)):
            continue
        if key == "url":
            try:
                url = urlsplit(str(value))
                value = urlunsplit((url.scheme, url.hostname or "", url.path, "", ""))
            except ValueError:
                value = "[无效地址]"
        if key == "raw_status":
            # Raw codes are useful; arbitrary strings can contain personal information.
            value = str(value)
            if not re.fullmatch(r"[\w.+-]{1,64}", value, flags=re.ASCII):
                value = "[已隐藏]"
        result[key] = value if isinstance(value, (int, float, bool)) else safe_text(value)
    return result
