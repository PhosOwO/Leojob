from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class ApplicationStatus(StrEnum):
    UNKNOWN = "UNKNOWN"
    SUBMITTED = "SUBMITTED"
    SCREENING = "SCREENING"
    WRITTEN_TEST = "WRITTEN_TEST"
    INTERVIEW = "INTERVIEW"
    OFFER = "OFFER"
    REJECTED = "REJECTED"
    ENDED = "ENDED"


@dataclass(frozen=True)
class ApplicationEndpointConfig:
    method: str
    url: str
    items_path: str | None = None
    job_title_path: str | None = None
    status_path: str | None = None
    id_path: str | None = None
    source_url: str | None = None
    payload: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class RawApplication:
    company: str
    job_title: str | None
    normalized_status: ApplicationStatus
    raw_status: str
    source_id: str | None = None
    source_url: str | None = None
    extra: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class SessionConfig:
    company: str
    enabled: bool
    base_url: str | None
    headers: dict[str, str]
    mode: str = "auto"
    provider: str | None = None
    applications: ApplicationEndpointConfig | None = None
    status_map: dict[str, ApplicationStatus] = field(default_factory=dict)


@dataclass(frozen=True)
class ExcelColumns:
    company: str = "公司"
    job_title: str = "岗位"
    raw_status: str = "官网进度"
    last_synced_at: str = "上次同步"
    sync_status: str = "同步状态"
