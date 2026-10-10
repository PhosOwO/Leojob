from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

@dataclass(frozen=True)
class AppliedJob:
    company: str
    company_label: str
    title: str
    raw_status: str | None = None
    source: str = "excel"
    source_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class JDMatch:
    company: str
    company_label: str
    applied_title: str
    status: str
    confidence: float
    matched_title: str | None = None
    job_id: str | None = None
    job_url: str | None = None
    location: str | None = None
    department: str | None = None
    project: str | None = None
    responsibilities: str | None = None
    requirements: str | None = None
    bonus: str | None = None
    description: str | None = None
    jd_source: int | None = None
    evidence: list[str] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

