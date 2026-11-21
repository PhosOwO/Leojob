"""Safe typed previews and projections for long-running official sync jobs."""
from __future__ import annotations

import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from jat.storage import list_applications

_ERROR_CODES = {
    "model", "network", "parameter", "tool", "privacy", "approval", "result_validation",
    "approval_rejected", "approval_expired", "approval_unavailable", "clarification_required",
    "cancelled", "outcome_unknown", "connection_lost", "agent_run_failed",
}


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class BatchSyncArgs(_StrictModel):
    pass


class CompanyStatusQueryArgs(_StrictModel):
    company: Annotated[str, Field(min_length=1, max_length=300)]
    job_title: Annotated[str, Field(min_length=1, max_length=300)]


class SyncStatusArgs(_StrictModel):
    job_id: Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")]


class SyncPreview(_StrictModel):
    operation: Literal["batch_sync", "company_status_query"]
    display_target: Annotated[str, Field(max_length=700)]
    display_change: Annotated[str, Field(max_length=1000)]
    target_digest: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    total_records: int = Field(ge=0, le=1_000_000)
    total_companies: int = Field(ge=0, le=1_000_000)
    record_uuids: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(max_length=100_000)
    record_uuid: Annotated[str, Field(min_length=1, max_length=100)] | None = None


class SyncTaskResult(_StrictModel):
    job_id: Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")]
    state: Literal["queued", "running", "cancel_requested", "succeeded", "partial_failure", "failed", "outcome_unknown", "cancelled"]
    cancel_requested: bool = False
    completed_companies: int = Field(ge=0, le=1_000_000)
    total_records: int = Field(ge=0, le=1_000_000)
    total_companies: int = Field(ge=0, le=1_000_000)
    rows_updated: int = Field(ge=0, le=1_000_000)
    failure_count: int = Field(ge=0, le=1_000_000)
    stage: Literal["queued", "query_configuration", "official_query", "database_write", "completed", "failed"]
    error_code: Literal[
        "model", "network", "parameter", "tool", "privacy", "approval", "result_validation",
        "approval_rejected", "approval_expired", "approval_unavailable", "clarification_required",
        "cancelled", "outcome_unknown", "connection_lost", "agent_run_failed",
    ] | None = None


def _fold(value: object) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def _digest(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _target_rows(database_path: Path) -> list[dict[str, Any]]:
    return [
        row for row in list_applications(database_path)
        if not row.get("is_archived") and isinstance(row.get("record_uuid"), str) and row["record_uuid"]
    ]


def _company_count(rows: list[dict[str, Any]]) -> int:
    return len({str(row.get("company_uuid") or row.get("company_key") or row.get("company") or "") for row in rows})


def build_batch_sync_preview(database_path: Path) -> SyncPreview:
    rows = _target_rows(database_path)
    identities = sorted(
        (str(row["record_uuid"]), str(row.get("company_uuid") or ""),
         str(row.get("company_key") or ""), str(row.get("job_title") or ""), str(row.get("updated_at") or ""))
        for row in rows
    )
    companies = _company_count(rows)
    return SyncPreview(
        operation="batch_sync",
        display_target="全部未归档投递记录",
        display_change=f"将访问已配置招聘网站，查询 {companies} 家公司，并更新本机 {len(rows)} 条投递记录。",
        target_digest=_digest({"operation": "batch_sync", "records": identities}),
        total_records=len(rows),
        total_companies=companies,
        record_uuids=[str(row["record_uuid"]) for row in rows],
    )


def build_company_query_preview(
    database_path: Path,
    sessions_path: Path,
    company: str,
    job_title: str,
) -> SyncPreview:
    from jat.dashboard.data import read_database_table

    company_key = _fold(company)
    title_key = _fold(job_title)
    matches = [
        row for row in _target_rows(database_path)
        if _fold(row.get("job_title")) == title_key
        and company_key in {_fold(row.get("company")), _fold(row.get("company_key"))}
    ]
    if len(matches) != 1:
        raise ValueError("无法唯一确定投递记录，请提供准确的公司和岗位名称。")
    selected = matches[0]
    table = read_database_table(database_path, sessions_path)
    table_ids = table.get("row_uuids")
    enabled = table.get("query_enabled")
    company_ids = table.get("company_uuids")
    company_keys = table.get("company_keys")
    if not all(isinstance(value, list) for value in (table_ids, enabled, company_ids, company_keys)):
        raise ValueError("找不到可查询的投递记录，请刷新后重试。")
    company_uuid = str(selected.get("company_uuid") or "")
    selected_company_key = str(selected.get("company_key") or "")
    row_indexes = [
        index for index, (table_company_id, table_company_key) in enumerate(zip(company_ids, company_keys))
        if (company_uuid and str(table_company_id or "") == company_uuid)
        or (not table_company_id and _fold(table_company_key) == _fold(selected_company_key))
        or (not company_uuid and _fold(table_company_key) == _fold(selected_company_key))
    ]
    if not row_indexes:
        raise ValueError("找不到可查询的投递记录，请刷新后重试。")
    if not any(index < len(enabled) and bool(enabled[index]) for index in row_indexes):
        raise ValueError("该公司没有可用的主动查询配置。")
    scope = [
        row for row in _target_rows(database_path)
        if (company_uuid and str(row.get("company_uuid") or "") == company_uuid)
        or (not company_uuid and _fold(row.get("company_key")) == _fold(selected.get("company_key")))
    ]
    identities = sorted(
        (str(row["record_uuid"]), str(row.get("company_uuid") or ""),
         str(row.get("company_key") or ""), str(row.get("job_title") or ""), str(row.get("updated_at") or ""))
        for row in scope
    )
    company_label = str(selected.get("company") or company)
    title_label = str(selected.get("job_title") or job_title)
    return SyncPreview(
        operation="company_status_query",
        display_target=f"{company_label} · {title_label}",
        display_change=f"将访问该公司的已配置招聘网站，并更新该公司 {len(scope)} 条投递记录的同步状态。",
        target_digest=_digest({"operation": "company_status_query", "records": identities}),
        total_records=len(scope),
        total_companies=1,
        record_uuids=[str(row["record_uuid"]) for row in scope],
        record_uuid=str(selected["record_uuid"]),
    )


def build_record_query_preview(
    database_path: Path,
    sessions_path: Path,
    record_uuid: str,
) -> SyncPreview:
    """Build a query preview for one explicitly selected local record."""
    selected_id = str(record_uuid or "").strip()
    selected = next((row for row in _target_rows(database_path)
                     if str(row.get("record_uuid") or "") == selected_id), None)
    if selected is None:
        raise ValueError("找不到这条投递记录，请刷新页面后重试。")

    from jat.dashboard.data import read_database_table

    table = read_database_table(database_path, sessions_path)
    row_ids = table.get("row_uuids")
    query_enabled = table.get("query_enabled")
    if not isinstance(row_ids, list) or not isinstance(query_enabled, list):
        raise ValueError("找不到可查询的投递记录，请刷新后重试。")
    try:
        row_index = row_ids.index(selected_id)
    except ValueError as exc:
        raise ValueError("找不到可查询的投递记录，请刷新后重试。") from exc
    if row_index >= len(query_enabled) or not bool(query_enabled[row_index]):
        raise ValueError("该公司没有可用的主动查询配置。")

    identity = (
        selected_id,
        str(selected.get("company_uuid") or ""),
        str(selected.get("company_key") or ""),
        str(selected.get("job_title") or ""),
        str(selected.get("updated_at") or ""),
    )
    company = str(selected.get("company") or selected.get("company_key") or "")
    title = str(selected.get("job_title") or "")
    return SyncPreview(
        operation="company_status_query",
        display_target=f"{company} · {title}",
        display_change="将访问该公司的已配置招聘网站，并仅更新这条投递记录。",
        target_digest=_digest({"operation": "company_status_query", "record": identity}),
        total_records=1,
        total_companies=1,
        record_uuids=[selected_id],
        record_uuid=selected_id,
    )


def project_sync_result(
    job_id: str,
    state: str,
    progress: dict[str, Any],
    rows_updated: int,
    failure_count: int,
    error_code: str | None,
) -> dict[str, Any]:
    """Build a strict result projection; arbitrary backend messages are never copied."""
    progress = progress if isinstance(progress, dict) else {}
    stage = progress.get("stage")
    allowed_stages = {"queued", "query_configuration", "official_query", "database_write", "completed", "failed"}
    safe_error = error_code if isinstance(error_code, str) and error_code in _ERROR_CODES else None
    fallback_stage = "queued" if state == "queued" else "official_query" if state == "running" else "completed" if state in {"succeeded", "partial_failure"} else "failed"
    safe_stage = stage if isinstance(stage, str) and stage in allowed_stages else fallback_stage
    return SyncTaskResult(
        job_id=job_id,
        state=state,
        cancel_requested=bool(progress.get("cancel_requested", state == "cancel_requested")),
        completed_companies=progress.get("completed_companies", 0),
        total_records=progress.get("total_records", 0),
        total_companies=progress.get("total_companies", 0),
        rows_updated=rows_updated,
        failure_count=failure_count,
        stage=safe_stage,
        error_code=safe_error,
    ).model_dump(mode="json")
