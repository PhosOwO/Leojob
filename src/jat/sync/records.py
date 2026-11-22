from __future__ import annotations

import json
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any, Mapping


@dataclass
class SyncRecord:
    """Mutable, storage-neutral record used by the synchronization core.

    ``values`` uses the public synchronization field names so workbook and
    database adapters can map their own schemas without leaking those schemas
    into query/matching behavior.
    """

    values: dict[str, Any] = field(default_factory=dict)

    def get(self, name: str | None) -> Any:
        return self.values.get(name)

    def set(self, name: str | None, value: Any) -> None:
        self.values[name] = value


@dataclass
class _Cell:
    value: Any = None


class RecordTable:
    """Small table adapter for the legacy sync algorithm, backed by records.

    It intentionally implements only the read/write surface used by the sync
    core. It does not depend on openpyxl and never reads or writes a file.
    """

    def __init__(self, records: list[SyncRecord], headers: list[str | None], *, title: str = "投递进度") -> None:
        self.records = records
        self.headers = headers
        self.title = title

    @property
    def max_row(self) -> int:
        return len(self.records) + 1

    @property
    def max_column(self) -> int:
        return len(self.headers)

    def cell(self, *, row: int, column: int) -> _Cell:
        if row == 1:
            return _Cell(self.headers[column - 1] if 0 < column <= len(self.headers) else None)
        record_index = row - 2
        if record_index < 0 or record_index >= len(self.records):
            raise IndexError(row)
        record = self.records[record_index]
        name = self.headers[column - 1]
        return _RecordCell(record, name)


@dataclass
class _RecordCell:
    record: SyncRecord
    name: str | None

    @property
    def value(self) -> Any:
        return self.record.get(self.name)

    @value.setter
    def value(self, value: Any) -> None:
        self.record.set(self.name, value)


def _record_mapping(value: object) -> dict[str, Any]:
    if isinstance(value, SyncRecord):
        return dict(value.values)
    if isinstance(value, Mapping):
        return dict(value)
    if is_dataclass(value):
        return {item.name: getattr(value, item.name) for item in fields(value)}
    if hasattr(value, "__dict__"):
        return dict(vars(value))
    raise TypeError("同步记录必须是 dict 或 dataclass")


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
        records.append(SyncRecord({
            "公司": row.get("company"), "岗位": row.get("job_title"),
            "投递状态": row.get("application_status"), "官网进度": row.get("official_progress"),
            "同步状态": row.get("sync_status"), "上次同步": row.get("last_queried_at"),
            "职位描述": row.get("jd_description"), "职责": row.get("jd_responsibilities"),
            "职位要求": row.get("jd_requirements"), "加分项": row.get("jd_bonus"),
            "工作地点": row.get("jd_location"), "招聘项目": row.get("jd_project"),
            "__row_uuid": row.get("record_uuid"), "__capture_uuid": extra.get("capture_uuid"),
            "__company_key": row.get("company_key"), "__capture_host": extra.get("capture_host"),
            "__source_application_id": row.get("source_application_id") or extra.get("source_id"),
        }))
    return records


def records_from_table(headers: list[str], rows: list[list[Any]]) -> list[SyncRecord]:
    return [SyncRecord(dict(zip(headers, row))) for row in rows]


def sync_records(
    records: list[object], *, registry: Any, sessions: dict[str, Any], columns: Any,
    captures_dir: Any = None, builtin_rules_path: Any = None, dry_run: bool = False,
    active_query: bool = False, record_uuid: str | None = None,
    progress_callback: Any = None, cancellation_token: Any = None,
) -> tuple[Any, list[SyncRecord]]:
    """Synchronize dict/dataclass records and return mutated neutral records."""
    from jat.sync.workbook import _sync_record_items

    aliases = {
        "company": columns.company, "job_title": columns.job_title,
        "official_progress": columns.raw_status, "raw_status": columns.raw_status,
        "last_queried_at": columns.last_synced_at, "last_synced_at": columns.last_synced_at,
        "sync_status": columns.sync_status, "record_uuid": "__row_uuid",
        "company_key": "__company_key", "capture_uuid": "__capture_uuid",
        "capture_host": "__capture_host", "source_application_id": "__source_application_id",
    }
    sync_records_list: list[SyncRecord] = []
    for item in records:
        mapping = _record_mapping(item)
        for source, target in aliases.items():
            if source in mapping and target not in mapping:
                mapping[target] = mapping[source]
        sync_records_list.append(SyncRecord(mapping))
    headers = list(dict.fromkeys(
        [columns.company, columns.job_title, columns.raw_status, columns.last_synced_at,
         columns.sync_status, "__row_uuid", "__capture_uuid", "__company_key",
         "__capture_host", "__source_application_id"]
        + [key for record in sync_records_list for key in record.values]
    ))
    for record in sync_records_list:
        for name in headers:
            record.values.setdefault(name, None)
    table = RecordTable(sync_records_list, headers)
    summary = _sync_record_items(
        table=table, workbook_path=None, registry=registry, sessions=sessions,
        columns=columns, captures_dir=captures_dir, builtin_rules_path=builtin_rules_path,
        dry_run=dry_run, active_query=active_query, record_uuid=record_uuid,
        progress_callback=progress_callback, cancellation_token=cancellation_token,
    )
    return summary, sync_records_list
