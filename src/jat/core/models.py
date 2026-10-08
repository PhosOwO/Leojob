from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ApplicationEndpointConfig:
    method: str
    url: str
    items_path: str | None = None
    job_title_path: str | None = None
    status_path: str | None = None
    id_path: str | None = None
    applied_at_path: str | None = None
    job_title_paths: tuple[str, ...] = ()
    status_paths: tuple[str, ...] = ()
    id_paths: tuple[str, ...] = ()
    applied_at_paths: tuple[str, ...] = ()
    status_map: dict[str, str] = field(default_factory=dict)
    source_url: str | None = None
    payload: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class RawApplication:
    company: str
    job_title: str | None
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
    company_label: str | None = None
    mode: str = "auto"
    provider: str | None = None
    applications: ApplicationEndpointConfig | None = None


@dataclass(frozen=True)
class ExcelColumns:
    company: str = "公司"
    job_title: str = "岗位"
    raw_status: str = "官网进度"
    last_synced_at: str = "上次同步"
    sync_status: str = "同步状态"
