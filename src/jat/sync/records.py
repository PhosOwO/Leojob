from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass
class SyncRecord:
    """Mutable, storage-neutral input/output for official progress sync."""

    record_uuid: str | None = None
    company: str | None = None
    job_title: str | None = None
    application_status: str | None = None
    official_progress: str | None = None
    sync_status: str | None = None
    last_queried_at: str | None = None
    company_key: str | None = None
    capture_uuid: str | None = None
    capture_host: str | None = None
    source_application_id: str | None = None
    source_fingerprint: str | None = None
    jd_description: str | None = None
    jd_responsibilities: str | None = None
    jd_requirements: str | None = None
    jd_bonus: str | None = None
    jd_location: str | None = None
    jd_project: str | None = None


def records_from_database(rows: list[dict[str, Any]]) -> list[SyncRecord]:
    records: list[SyncRecord] = []
    for row in rows:
        extra = row.get("extra_data")
        if isinstance(extra, str):
            try:
                extra = json.loads(extra)
            except (TypeError, ValueError):
                extra = {}
        if not isinstance(extra, dict):
            extra = {}
        records.append(SyncRecord(
            record_uuid=row.get("record_uuid"), company=row.get("company"),
            job_title=row.get("job_title"), application_status=row.get("application_status"),
            official_progress=row.get("official_progress"), sync_status=row.get("sync_status"),
            last_queried_at=row.get("last_queried_at"), company_key=row.get("company_key"),
            capture_uuid=extra.get("capture_uuid"), capture_host=extra.get("capture_host"),
            source_application_id=row.get("source_application_id") or extra.get("source_id"),
            source_fingerprint=row.get("source_fingerprint") or extra.get("source_fingerprint"),
            jd_description=row.get("jd_description"), jd_responsibilities=row.get("jd_responsibilities"),
            jd_requirements=row.get("jd_requirements"), jd_bonus=row.get("jd_bonus"),
            jd_location=row.get("jd_location"), jd_project=row.get("jd_project"),
        ))
    return records


def sync_records(
    records: list[SyncRecord], *, registry: Any, sessions: dict[str, Any],
    captures_dir: Any = None, builtin_rules_path: Any = None, dry_run: bool = False,
    active_query: bool = False, record_uuid: str | None = None,
    progress_callback: Any = None, cancellation_token: Any = None,
) -> tuple[Any, list[SyncRecord]]:
    """Synchronize typed records directly and return their updated values."""
    from jat.sync.core import sync_record_items

    summary = sync_record_items(
        records=records, registry=registry, sessions=sessions, captures_dir=captures_dir,
        builtin_rules_path=builtin_rules_path, dry_run=dry_run, active_query=active_query,
        record_uuid=record_uuid, progress_callback=progress_callback,
        cancellation_token=cancellation_token,
    )
    return summary, records
