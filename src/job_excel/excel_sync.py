from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from job_excel.adapters.base import AdapterNotImplementedError, AdapterSessionError
from job_excel.adapters.registry import AdapterRegistry
from job_excel.capture import applications_from_capture, capture_path, load_capture
from job_excel.models import ExcelColumns, RawApplication, SessionConfig


@dataclass(frozen=True)
class SyncSummary:
    workbook_path: Path
    sheet_name: str
    rows_seen: int
    rows_updated: int
    messages: list[str]
    dry_run: bool


@dataclass(frozen=True)
class SyncIssue:
    code: str
    message: str


@dataclass(frozen=True)
class ApplicationMatch:
    applications: list[RawApplication]

    @property
    def selected(self) -> RawApplication:
        return max(self.applications, key=_application_sort_key)

    @property
    def raw_status(self) -> str:
        return self.selected.raw_status

    @property
    def sync_status(self) -> str:
        return "已同步"


def sync_workbook(
    workbook_path: Path,
    *,
    sheet_name: str | None,
    registry: AdapterRegistry,
    sessions: dict[str, SessionConfig],
    columns: ExcelColumns,
    captures_dir: Path | None = None,
    dry_run: bool = False,
) -> SyncSummary:
    workbook = load_workbook(workbook_path)
    sheet = workbook[sheet_name] if sheet_name else workbook.active
    header = _read_header(sheet)
    _remove_column_if_present(sheet, header, "当前进度")
    header = _read_header(sheet)
    _ensure_columns(sheet, header, columns)

    header = _read_header(sheet)
    company_col = _require_column(header, columns.company)
    job_col = header.get(columns.job_title)
    raw_col = _require_column(header, columns.raw_status)
    synced_col = _require_column(header, columns.last_synced_at)
    sync_status_col = _require_column(header, columns.sync_status)

    now = datetime.now().replace(microsecond=0).isoformat(sep=" ")
    messages: list[str] = []
    rows_updated = 0
    applications_cache: dict[str, list[RawApplication]] = {}
    adapter_errors: dict[str, SyncIssue] = {}

    for row in range(2, sheet.max_row + 1):
        company_name = _cell_text(sheet, row, company_col)
        if not company_name:
            continue

        resolved_company = registry.resolve(company_name)
        if resolved_company is None:
            _write(sheet, row, sync_status_col, f"暂不支持同步：{company_name} 还没有适配")
            continue

        if resolved_company not in applications_cache and resolved_company not in adapter_errors:
            session = sessions.get(resolved_company)
            if session is not None and session.mode == "manual_query":
                capture_file = capture_path(captures_dir or Path("config") / "captures", resolved_company)
                if not capture_file.exists():
                    adapter_errors[resolved_company] = SyncIssue(
                        code="CAPTURE_REQUIRED",
                        message="需要先在官网完成一次查询并保存抓包结果",
                    )
                else:
                    try:
                        applications_cache[resolved_company] = applications_from_capture(
                            load_capture(capture_file),
                            company=resolved_company,
                            provider=session.provider,
                        )
                    except Exception as exc:
                        adapter_errors[resolved_company] = SyncIssue(
                            code="CAPTURE_FAILED",
                            message=f"抓包结果不可用：{exc}",
                        )
            else:
                adapter = registry.create(company_name, sessions)
                if adapter is None:
                    adapter_errors[resolved_company] = SyncIssue(
                        code="NO_ADAPTER",
                        message=f"暂不支持同步：{company_name} 还没有适配器",
                    )
                else:
                    try:
                        applications_cache[resolved_company] = adapter.fetch_applications()
                    except AdapterSessionError as exc:
                        adapter_errors[resolved_company] = SyncIssue(
                            code="LOGIN_REQUIRED",
                            message=str(exc),
                        )
                    except AdapterNotImplementedError as exc:
                        adapter_errors[resolved_company] = SyncIssue(
                            code="NOT_IMPLEMENTED",
                            message=str(exc),
                        )
                    except Exception as exc:
                        adapter_errors[resolved_company] = SyncIssue(
                            code="FETCH_FAILED",
                            message=f"同步失败：{exc}",
                        )

            if resolved_company in applications_cache and session is not None and session.mode == "manual_query":
                if not applications_cache[resolved_company]:
                    adapter_errors[resolved_company] = SyncIssue(
                        code="CAPTURE_NO_APPLICATIONS",
                        message="抓包结果中未找到投递记录",
                    )

        if resolved_company in adapter_errors:
            issue = adapter_errors[resolved_company]
            _write(sheet, row, sync_status_col, issue.message)
            messages.append(issue.message)
            continue

        match = _match_applications(applications_cache[resolved_company])
        if match is None:
            _write(sheet, row, sync_status_col, "官网记录中未找到匹配岗位")
            continue

        if job_col is not None and match.selected.job_title:
            _write(sheet, row, job_col, match.selected.job_title)
        _write(sheet, row, raw_col, match.raw_status)
        _write(sheet, row, synced_col, now)
        _write(sheet, row, sync_status_col, _sync_status_for(sessions.get(resolved_company)))
        rows_updated += 1

    if not dry_run:
        workbook.save(workbook_path)

    return SyncSummary(
        workbook_path=workbook_path,
        sheet_name=sheet.title,
        rows_seen=max(sheet.max_row - 1, 0),
        rows_updated=rows_updated,
        messages=_unique(messages),
        dry_run=dry_run,
    )


def _sync_status_for(session: SessionConfig | None) -> str:
    if session is not None and session.mode == "manual_query":
        return "已同步（来自最近一次人工查询）"
    return "已同步"


def _read_header(sheet: Worksheet) -> dict[str, int]:
    header: dict[str, int] = {}
    for col in range(1, sheet.max_column + 1):
        value = sheet.cell(row=1, column=col).value
        if value is not None and str(value).strip():
            header[str(value).strip()] = col
    return header


def _ensure_columns(sheet: Worksheet, header: dict[str, int], columns: ExcelColumns) -> None:
    required = [
        columns.raw_status,
        columns.last_synced_at,
        columns.sync_status,
    ]
    next_col = sheet.max_column + 1
    for name in required:
        if name not in header:
            sheet.cell(row=1, column=next_col).value = name
            header[name] = next_col
            next_col += 1


def _require_column(header: dict[str, int], name: str) -> int:
    if name not in header:
        raise ValueError(f"Excel is missing required column: {name}")
    return header[name]


def _remove_column_if_present(sheet: Worksheet, header: dict[str, int], name: str) -> None:
    col = header.get(name)
    if col is not None:
        sheet.delete_cols(col)


def _match_applications(applications: list[RawApplication]) -> ApplicationMatch | None:
    if not applications:
        return None

    return ApplicationMatch(applications)


def _application_sort_key(application: RawApplication) -> tuple[str, str]:
    stage_time = application.extra.get("stageTime")
    create_time = application.extra.get("createTime")
    apply_time = application.extra.get("applyTime")
    applied_at = application.extra.get("applied_at")
    deliver_time = application.extra.get("deliverTime")
    timestamp = str(stage_time or create_time or apply_time or applied_at or deliver_time or "")
    return (timestamp, application.source_id or "")


def _cell_text(sheet: Worksheet, row: int, col: int | None) -> str | None:
    if col is None:
        return None
    value = sheet.cell(row=row, column=col).value
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _write(sheet: Worksheet, row: int, col: int, value: str) -> None:
    sheet.cell(row=row, column=col).value = value


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            result.append(value)
            seen.add(value)
    return result
