from __future__ import annotations

import re
from pathlib import Path


_WINDOWS_FORBIDDEN_CHARS = set('<>:"/\\|?*')
_COMMON_HOST_PARTS = {
    "apply",
    "career",
    "careers",
    "campus",
    "hr",
    "job",
    "jobs",
    "join",
    "recruit",
    "zhaopin",
}


def normalize_company_key(value: str | None) -> str:
    if value is None:
        return ""
    return re.sub(r"[\s　]+", "", value.strip().lower())


def validate_company_key(value: str | None) -> str:
    key = normalize_company_key(value)
    if not key:
        raise ValueError("company is required")
    if key in {".", ".."}:
        raise ValueError(f"unsafe company key: {value}")
    if any(char in _WINDOWS_FORBIDDEN_CHARS or ord(char) < 32 for char in key):
        raise ValueError(f"unsafe company key: {value}")
    if Path(key).name != key:
        raise ValueError(f"unsafe company key: {value}")
    return key


def company_key_from_host(host: str) -> str:
    parts = [part for part in host.lower().split(".") if part]
    for part in parts:
        cleaned = re.sub(r"[^a-z0-9_-]+", "", part)
        if cleaned and cleaned not in _COMMON_HOST_PARTS and len(cleaned) > 1:
            return cleaned
    return "company"


def capture_filename(company: str) -> str:
    return f"{validate_company_key(company)}-latest.json"

