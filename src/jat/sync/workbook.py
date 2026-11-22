from __future__ import annotations

import json
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from collections.abc import Callable
from urllib.parse import urlparse
from uuid import uuid4

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from jat.company import default_catalog, normalize_company_key, validate_company_key
from jat.progress.base import AdapterNotImplementedError, AdapterSessionError
from jat.progress.registry import AdapterRegistry
from jat.progress.rule_based import fetch_rule_based_applications
from jat.capture import applications_from_capture, capture_path, load_capture
from jat.capture.importer import normalize_capture_payload
from jat.capture.rules import CaptureRule, applications_from_rules, load_all_rules
from jat.core.models import ExcelColumns, RawApplication, SessionConfig
from jat.executor import DiagnosticError, current_operation, diagnosed, record_exception, record_issue, record_stage, record_step, recover_issues, stage
from jat.capture.diagnostics import ISSUES as CAPTURE_ISSUES, display_status
from jat.progress.diagnostics import ISSUES as PROGRESS_ISSUES, query_exception
from jat.sync.diagnostics import ISSUES as SYNC_ISSUES
from jat.sync.cancellation import SyncCancellationToken, SyncRequestCancelled
from jat.sync.records import RecordTable, SyncRecord


ROW_UUID_COLUMN = "__row_uuid"
CAPTURE_UUID_COLUMN = "__capture_uuid"
COMPANY_KEY_COLUMN = "__company_key"
CAPTURE_HOST_COLUMN = "__capture_host"
SOURCE_APPLICATION_ID_COLUMN = "__source_application_id"
SYNC_QUERY_CONCURRENCY = 3


@dataclass(frozen=True)
class SyncSummary:
    workbook_path: Path
    sheet_name: str
    rows_seen: int
    rows_updated: int
    messages: list[str]
    dry_run: bool
    diagnostics_id: str = ""
    diagnostics_status: str = ""
    diagnostics_saved: bool = True
    site_statuses: dict[str, dict[str, str]] | None = None
    failure_details: list[dict[str, str]] | None = None
    database_write_failures: int = 0
    cancelled: bool = False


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


@diagnosed("sync", "official_sync")
def sync_workbook(
    workbook_path: Path,
    *,
    sheet_name: str | None,
    registry: AdapterRegistry,
    sessions: dict[str, SessionConfig],
    columns: ExcelColumns,
    captures_dir: Path | None = None,
    builtin_rules_path: Path | None = None,
    dry_run: bool = False,
    active_query: bool = False,
    record_uuid: str | None = None,
    progress_callback: Callable[[int, int, str], None] | None = None,
    cancellation_token: SyncCancellationToken | None = None,
) -> SyncSummary:
    with stage("workbook_read"):
        try:
            workbook = _load_or_create_workbook(workbook_path, sheet_name, columns)
            sheet = workbook[sheet_name] if sheet_name else workbook.active
        except Exception as exc:
            raise DiagnosticError(SYNC_ISSUES["WORKBOOK_INVALID"], {"exception_type": type(exc).__name__}) from exc
    return _sync_sheet(
        workbook_path=workbook_path, workbook=workbook, sheet=sheet,
        registry=registry, sessions=sessions, columns=columns, captures_dir=captures_dir,
        builtin_rules_path=builtin_rules_path, dry_run=dry_run, active_query=active_query,
        record_uuid=record_uuid, progress_callback=progress_callback,
        cancellation_token=cancellation_token, save_workbook=True,
    )


def _sync_sheet(
    *, workbook_path: Path, workbook: Workbook, sheet: Worksheet, registry: AdapterRegistry,
    sessions: dict[str, SessionConfig], columns: ExcelColumns, captures_dir: Path | None,
    builtin_rules_path: Path | None, dry_run: bool, active_query: bool,
    record_uuid: str | None, progress_callback: Callable[[int, int, str], None] | None,
    cancellation_token: SyncCancellationToken | None, save_workbook: bool,
) -> SyncSummary:
    header = _read_header(sheet)
    _remove_column_if_present(sheet, header, "当前进度")
    header = _read_header(sheet)
    _ensure_columns(sheet, header, columns)
    header = _read_header(sheet)
    # The Excel adapter owns conversion in and out. The shared algorithm below
    # receives mutable records and has no openpyxl file operations.
    records = [
        SyncRecord({name: sheet.cell(row=row, column=column).value for name, column in header.items()})
        for row in range(2, sheet.max_row + 1)
    ]
    table_headers = [sheet.cell(row=1, column=column).value for column in range(1, sheet.max_column + 1)]
    table = RecordTable(records, table_headers)
    summary = _sync_record_items(
        table=table, workbook_path=workbook_path, registry=registry, sessions=sessions,
        columns=columns, captures_dir=captures_dir, builtin_rules_path=builtin_rules_path,
        dry_run=dry_run, active_query=active_query, record_uuid=record_uuid,
        progress_callback=progress_callback, cancellation_token=cancellation_token,
    )
    if summary.cancelled:
        return summary
    for row, record in enumerate(records, start=2):
        for name, column in header.items():
            sheet.cell(row=row, column=column).value = record.get(name)
    if not dry_run and save_workbook:
        workbook_path.parent.mkdir(parents=True, exist_ok=True)
        with stage("workbook_write"):
            try:
                workbook.save(workbook_path)
            except OSError as exc:
                raise DiagnosticError(SYNC_ISSUES["FILE_ACCESS_DENIED" if isinstance(exc, PermissionError) else "WRITE_FAILED"]) from exc
            record_step("台账保存完成", evidence={"rows_updated": summary.rows_updated})
    else:
        record_stage("workbook_write", "skipped")
    return summary


def _sync_record_items(
    *, table: RecordTable, workbook_path: Path | None, registry: AdapterRegistry,
    sessions: dict[str, SessionConfig], columns: ExcelColumns, captures_dir: Path | None,
    builtin_rules_path: Path | None, dry_run: bool, active_query: bool,
    record_uuid: str | None, progress_callback: Callable[[int, int, str], None] | None,
    cancellation_token: SyncCancellationToken | None,
) -> SyncSummary:
    sheet = table
    header = _read_header(sheet)
    company_col = _require_column(header, columns.company)
    job_col = header.get(columns.job_title)
    raw_col = _require_column(header, columns.raw_status)
    synced_col = _require_column(header, columns.last_synced_at)
    sync_status_col = _require_column(header, columns.sync_status)
    row_uuid_col = _require_column(header, ROW_UUID_COLUMN)
    capture_uuid_col = _require_column(header, CAPTURE_UUID_COLUMN)
    company_key_col = _require_column(header, COMPANY_KEY_COLUMN)
    capture_host_col = _require_column(header, CAPTURE_HOST_COLUMN)
    source_application_id_col = header.get(SOURCE_APPLICATION_ID_COLUMN)
    _repair_row_uuids(sheet, row_uuid_col)

    now = datetime.now().replace(microsecond=0).isoformat(sep=" ")
    messages: list[str] = []
    failure_details: list[dict[str, str]] = []
    rows_updated = 0
    applications_cache: dict[str, list[RawApplication]] = {}
    capture_backed_companies: set[str] = set()
    adapter_errors: dict[str, SyncIssue] = {}
    site_statuses: dict[str, dict[str, str]] = {}
    try:
        capture_rules = load_all_rules(builtin_path=builtin_rules_path)
    except Exception as exc:
        record_exception(exc, issue=CAPTURE_ISSUES["BUILTIN_RULES_INVALID"])
        capture_rules = []
    catalog = default_catalog()
    resolved_by_label: dict[str, str] = {}
    sessions_by_label = _sessions_by_label(sessions)

    if active_query:
        _prefetch_active_queries(
            sheet=sheet, company_col=company_col, company_key_col=company_key_col,
            row_uuid_col=row_uuid_col, record_uuid=record_uuid, sessions=sessions,
            sessions_by_label=sessions_by_label, catalog=catalog, registry=registry,
            applications_cache=applications_cache, adapter_errors=adapter_errors,
            site_statuses=site_statuses, queried_at=now,
            progress_callback=progress_callback,
            cancellation_token=cancellation_token,
        )
        if cancellation_token and cancellation_token.is_cancelled():
            return SyncSummary(
                workbook_path=workbook_path or Path(), sheet_name=sheet.title,
                rows_seen=max(sheet.max_row - 1, 0), rows_updated=0,
                messages=[], dry_run=dry_run, site_statuses=site_statuses,
                failure_details=failure_details, cancelled=True,
            )

    if not active_query:
        record_stage("official_query", "skipped")

    for row in range(2, sheet.max_row + 1):
        current_record_uuid = _cell_text(sheet, row, row_uuid_col) or ""
        if record_uuid and current_record_uuid != record_uuid:
            continue
        company_name = _cell_text(sheet, row, company_col)
        if not company_name:
            continue
        bound_capture_uuid = _cell_text(sheet, row, capture_uuid_col)
        bound_company = _cell_text(sheet, row, company_key_col)
        bound_host = _cell_text(sheet, row, capture_host_col)

        resolved_company = (
            bound_company
            or catalog.resolve_company_key(company_name)
            or sessions_by_label.get(normalize_company_key(company_name))
            or registry.resolve(company_name)
        )
        capture_file = (
            _capture_file_for_uuid(captures_dir or Path("config") / "captures", bound_capture_uuid)
            if bound_capture_uuid
            else None
        )
        if resolved_company is None and capture_file is not None:
            resolved_company = _capture_key(load_capture(capture_file), capture_file)
            _write(sheet, row, company_key_col, resolved_company)
            _write_capture_host(sheet, row, capture_host_col, capture_file)
        if resolved_company is None:
            capture_match = _capture_file_for_unresolved_label(
                captures_dir or Path("config") / "captures",
                company_name=company_name,
                capture_host=bound_host,
                resolved_by_label=resolved_by_label,
            )
            if capture_match is not None:
                resolved_company, capture_file = capture_match
                _write_capture_uuid(sheet, row, capture_uuid_col, capture_file)
                _write(sheet, row, company_key_col, resolved_company)
                _write_capture_host(sheet, row, capture_host_col, capture_file)

        if resolved_company is None:
            try:
                resolved_company = resolved_by_label.get(company_name) or validate_company_key(company_name)
            except ValueError:
                record_issue(CAPTURE_ISSUES["COMPANY_UNCERTAIN"], record_uuid=_cell_text(sheet, row, row_uuid_col), action="保留旧数据")
                run = current_operation()
                if run:
                    run.failed += 1
                continue

        # Persist the canonical identity after resolving a row's current label.
        # Future label edits must not change which company this record syncs against.
        if not bound_company:
            _write(sheet, row, company_key_col, resolved_company)

        session = _session_for_company(resolved_company, sessions=sessions, catalog=catalog)
        if resolved_company not in applications_cache and resolved_company not in adapter_errors:
            if capture_file is None:
                capture_file = _capture_file_for_company(
                    captures_dir or Path("config") / "captures",
                    resolved_company=resolved_company,
                    company_name=company_name,
                    capture_host=bound_host,
                    catalog=catalog,
                    resolved_by_label=resolved_by_label,
                )
            if capture_file is not None:
                resolved_company = resolved_by_label.get(company_name, resolved_company)
                _write_capture_uuid(sheet, row, capture_uuid_col, capture_file)
                _write(sheet, row, company_key_col, resolved_company)
                _write_capture_host(sheet, row, capture_host_col, capture_file)
                session = _session_for_company(resolved_company, sessions=sessions, catalog=catalog)

            if active_query and session is not None and session.mode == "manual_query":
                with stage("official_query", company=resolved_company, record_uuid=_cell_text(sheet, row, row_uuid_col)):
                    record_step("该公司需要在招聘官网完成短信验证后手动更新；本次跳过主动接口请求")
                applications_cache[resolved_company] = []
            elif active_query:
                with stage("official_query", company=resolved_company, record_uuid=_cell_text(sheet, row, row_uuid_col)):
                    if session is not None and session.enabled and session.applications is not None:
                        if registry.resolve(resolved_company) is not None:
                            _load_from_adapter(
                                company_name=resolved_company, resolved_company=resolved_company,
                                registry=registry, sessions=sessions,
                                applications_cache=applications_cache, adapter_errors=adapter_errors,
                            )
                        else:
                            _load_from_session_endpoint(
                                resolved_company=resolved_company, session=session,
                                applications_cache=applications_cache, adapter_errors=adapter_errors,
                            )
                    else:
                        record_stage("site_query", "skipped", company=resolved_company)
                        issue = PROGRESS_ISSUES["ENDPOINT_UNCONFIGURED"]
                        record_issue(issue, action="保留旧进度和旧更新时间")
                        adapter_errors[resolved_company] = SyncIssue(issue.code, issue.message)
            elif session is not None and session.mode == "manual_query":
                _load_manual_capture(
                    resolved_company=resolved_company,
                    provider=session.provider,
                    capture_file=capture_file or capture_path(captures_dir or Path("config") / "captures", resolved_company),
                    capture_rules=capture_rules,
                    applications_cache=applications_cache,
                    capture_backed_companies=capture_backed_companies,
                    adapter_errors=adapter_errors,
                )
            else:
                if (
                    resolved_company not in applications_cache
                    and capture_file is not None
                    and capture_file.exists()
                    and (session is None or session.applications is None)
                ):
                    _try_load_capture_fallback(
                        resolved_company=resolved_company,
                        capture_file=capture_file,
                        capture_rules=capture_rules,
                        applications_cache=applications_cache,
                        capture_backed_companies=capture_backed_companies,
                        adapter_errors=adapter_errors,
                    )
                    if resolved_company in capture_backed_companies:
                        record_step("使用已保存捕获数据作为明确标记的旧结果", evidence={"source": "capture_fallback", "company": resolved_company})
                        messages.append(f"{company_name}：使用已保存捕获数据，结果不是本次实时查询")

                has_registered_adapter = registry.resolve(resolved_company) is not None
                if (
                    resolved_company not in applications_cache
                    and not has_registered_adapter
                    and session is not None
                    and session.applications is not None
                ):
                    _load_from_session_endpoint(
                        resolved_company=resolved_company,
                        session=session,
                        applications_cache=applications_cache,
                        adapter_errors=adapter_errors,
                    )
                    if (
                        resolved_company in adapter_errors
                        and capture_file is not None
                        and capture_file.exists()
                    ):
                        _try_load_capture_fallback(
                            resolved_company=resolved_company,
                            capture_file=capture_file,
                            capture_rules=capture_rules,
                            applications_cache=applications_cache,
                            capture_backed_companies=capture_backed_companies,
                            adapter_errors=adapter_errors,
                        )
                        if resolved_company in applications_cache:
                            record_step("实时查询失败，回退到已保存捕获数据", evidence={"source": "capture_fallback", "company": resolved_company,
                                        "query_failure": adapter_errors[resolved_company].code})
                            messages.append(f"{company_name}：实时查询失败，显示的是已保存捕获数据")
                            del adapter_errors[resolved_company]

                if resolved_company not in applications_cache and resolved_company not in adapter_errors:
                    _load_from_adapter(
                        company_name=company_name,
                        resolved_company=resolved_company,
                        registry=registry,
                        sessions=sessions,
                        applications_cache=applications_cache,
                        adapter_errors=adapter_errors,
                    )

            if active_query:
                if session is not None and session.mode == "manual_query":
                    site_statuses[resolved_company] = {"status": "manual_required", "queried_at": ""}
                elif resolved_company in applications_cache:
                    site_statuses[resolved_company] = {"status": "queryable", "queried_at": now}
                elif resolved_company in adapter_errors:
                    issue_code = adapter_errors[resolved_company].code
                    status = _query_status_for_issue(issue_code)
                    site_statuses[resolved_company] = {
                        "status": status,
                        "queried_at": "",
                    }

            if (
                resolved_company in applications_cache
                and resolved_company in capture_backed_companies
                and not applications_cache[resolved_company]
            ):
                adapter_errors[resolved_company] = SyncIssue(
                    code="CAPTURE_NO_PROGRESS",
                    message="未找到进度",
                )

        if resolved_company in adapter_errors:
            issue = adapter_errors[resolved_company]
            _write(sheet, row, sync_status_col, issue.message)
            messages.append(issue.message)
            failure = {
                "company": company_name,
                "company_key": resolved_company,
                "status": (site_statuses.get(resolved_company) or {}).get("status", "unavailable"),
                "category": _failure_category(issue.code),
                "message": issue.message,
                "user_reason": _user_failure_reason(issue.code),
                "user_suggestion": _user_failure_suggestion(issue.code),
            }
            if failure not in failure_details:
                failure_details.append(failure)
            run = current_operation()
            if run:
                run.failed += 1
            if not issue.code.startswith(("progress.", "capture.", "executor.")):
                record_issue(CAPTURE_ISSUES["APPLICATION_ENDPOINT_NOT_FOUND"], company=resolved_company,
                             record_uuid=_cell_text(sheet, row, row_uuid_col), action="保留旧进度和旧更新时间")
            continue

        match = _match_applications(
            applications_cache[resolved_company],
            source_id=_cell_text(sheet, row, source_application_id_col),
            job_title=_cell_text(sheet, row, job_col),
        )
        if match is None:
            if applications_cache[resolved_company]:
                _write(sheet, row, sync_status_col, "官网有记录，但无法唯一匹配此投递；已保留原值")
                with stage("official_query", company=resolved_company, record_uuid=current_record_uuid):
                    record_step("查询结果未能唯一对应此投递，保留岗位名称和进度")
                continue
            if session is not None and session.mode == "manual_query":
                _write(sheet, row, sync_status_col, "需要在官网手动更新")
            elif resolved_company in capture_backed_companies:
                _write(sheet, row, sync_status_col, "已保存捕获数据没有匹配到该岗位（非实时结果）")
            elif resolved_company in applications_cache:
                _write(sheet, row, sync_status_col, "已查询，官网暂无投递记录")
                _write(sheet, row, synced_col, now)
            with stage("official_query", company=resolved_company, record_uuid=_cell_text(sheet, row, row_uuid_col)):
                if session is not None and session.mode == "manual_query":
                    record_step("等待用户完成短信验证并在官网手动更新；保留现有进度")
                else:
                    record_step("官网暂无投递记录，保留历史进度")
            continue

        if job_col is not None and match.selected.job_title:
            _write(sheet, row, job_col, match.selected.job_title)
        with stage("field_validation", company=resolved_company, record_uuid=_cell_text(sheet, row, row_uuid_col)):
            _write(sheet, row, raw_col, display_status(match.raw_status))
        if resolved_company in capture_backed_companies:
            _write(sheet, row, sync_status_col, "使用已保存捕获数据（非实时结果）")
        else:
            _write(sheet, row, sync_status_col, "已同步")
            _write(sheet, row, synced_col, now)
        rows_updated += 1
        with stage("workbook_update", company=resolved_company, record_uuid=_cell_text(sheet, row, row_uuid_col)):
            source = "capture_fallback" if resolved_company in capture_backed_companies else "official" if active_query else "configured"
            record_step("记录已更新", evidence={"source": source})

    return SyncSummary(
        workbook_path=workbook_path or Path(),
        sheet_name=sheet.title,
        rows_seen=max(sheet.max_row - 1, 0),
        rows_updated=rows_updated,
        messages=_unique(messages),
        dry_run=dry_run,
        site_statuses=site_statuses,
        failure_details=failure_details,
    )


def _prefetch_active_queries(
    *, sheet: Worksheet, company_col: int, company_key_col: int, row_uuid_col: int,
    record_uuid: str | None, sessions: dict[str, SessionConfig],
    sessions_by_label: dict[str, str], catalog: object, registry: AdapterRegistry,
    applications_cache: dict[str, list[RawApplication]], adapter_errors: dict[str, SyncIssue],
    site_statuses: dict[str, dict[str, str]], queried_at: str,
    progress_callback: Callable[[int, int, str], None] | None,
    cancellation_token: SyncCancellationToken | None = None,
) -> None:
    plans: dict[str, tuple[SessionConfig, bool]] = {}
    companies: set[str] = set()
    company_labels: dict[str, str] = {}
    for row in range(2, sheet.max_row + 1):
        current_uuid = _cell_text(sheet, row, row_uuid_col) or ""
        if record_uuid and current_uuid != record_uuid:
            continue
        company_name = _cell_text(sheet, row, company_col)
        if not company_name:
            continue
        key = (
            _cell_text(sheet, row, company_key_col)
            or catalog.resolve_company_key(company_name)
            or sessions_by_label.get(normalize_company_key(company_name))
            or registry.resolve(company_name)
        )
        if not key:
            continue
        companies.add(key)
        company_labels.setdefault(key, company_name)
        session = _session_for_company(key, sessions=sessions, catalog=catalog)
        if session and session.enabled and session.applications and session.mode != "manual_query":
            plans.setdefault(key, (session, registry.resolve(key) is not None))
        elif session and session.mode == "manual_query":
            applications_cache.setdefault(key, [])
            site_statuses[key] = {"status": "manual_required", "queried_at": ""}

    total = len(companies)
    completed = total - len(plans)
    if progress_callback:
        progress_callback(completed, total, "")
    if not plans:
        return

    plan_iter = iter(plans.items())
    with ThreadPoolExecutor(max_workers=SYNC_QUERY_CONCURRENCY, thread_name_prefix="jat-query") as executor:
        futures = {}

        def submit_available() -> None:
            while len(futures) < SYNC_QUERY_CONCURRENCY:
                try:
                    company, (session, use_adapter) = next(plan_iter)
                except StopIteration:
                    break
                if cancellation_token:
                    future = cancellation_token.submit(
                        executor, _fetch_company_applications, company, session,
                        use_adapter, registry, sessions, cancellation_token,
                    )
                    if future is None:
                        break
                else:
                    future = executor.submit(
                        _fetch_company_applications, company, session, use_adapter, registry, sessions, None,
                    )
                futures[future] = company

        submit_available()
        while futures:
            done, _ = wait(futures, return_when=FIRST_COMPLETED)
            for future in done:
                company = futures.pop(future)
                if cancellation_token:
                    cancellation_token.forget(future)
                if future.cancelled():
                    continue
                with stage("official_query", company=company):
                    try:
                        applications_cache[company] = future.result()
                        site_statuses[company] = {"status": "queryable", "queried_at": queried_at}
                        record_step("公司查询完成", evidence={"applications_found": len(applications_cache[company])})
                    except SyncRequestCancelled:
                        continue
                    except Exception as exc:
                        issue = query_exception(exc, company=company)
                        adapter_errors[company] = SyncIssue(issue.code, issue.message)
                        status = _query_status_for_issue(issue.code)
                        site_statuses[company] = {"status": status, "queried_at": ""}
                completed += 1
                if progress_callback:
                    progress_callback(completed, total, company_labels.get(company, company))
            if cancellation_token and cancellation_token.is_cancelled():
                cancellation_token.cancel()
                for future in futures:
                    future.cancel()
            else:
                submit_available()


def _fetch_company_applications(
    company: str, session: SessionConfig, use_adapter: bool,
    registry: AdapterRegistry, sessions: dict[str, SessionConfig],
    cancellation_token: SyncCancellationToken | None = None,
) -> list[RawApplication]:
    if cancellation_token and not cancellation_token.begin_request():
        raise SyncRequestCancelled
    if use_adapter:
        adapter = registry.create(company, sessions)
        if adapter is None:
            raise AdapterNotImplementedError("个人投递进度接口尚未验证")
        return adapter.fetch_applications()
    return fetch_rule_based_applications(session)


def _failure_category(code: str) -> str:
    if code == "progress.AUTH_REJECTED":
        return "官网拒绝认证"
    if code == "progress.SESSION_EXPIRED":
        return "会话已过期"
    if code == "progress.SESSION_MISSING":
        return "登录配置缺失"
    if code == "progress.REQUEST_FIELD_MISSING":
        return "同步请求缺少官网要求的字段"
    if code == "progress.ENDPOINT_UNCONFIGURED":
        return "查询接口未配置"
    if code in {"progress.ENDPOINT_UNAVAILABLE", "progress.RESPONSE_REJECTED"}:
        return "查询接口不可用或拒绝请求"
    if code == "progress.METHOD_NOT_ALLOWED":
        return "HTTP 405：接口不接受当前请求方式"
    if code == "progress.REQUEST_TIMEOUT":
        return "网络超时"
    if code == "progress.CONNECTION_FAILED":
        return "网络连接失败"
    if code == "capture.NO_REQUESTS" or code == "CAPTURE_REQUIRED":
        return "抓包缺失"
    if code == "capture.RESPONSE_BODY_MISSING":
        return "响应内容缺失"
    if code == "capture.ITEMS_PATH_MISMATCH":
        return "响应结构不匹配"
    if code in {"capture.JOB_FIELD_MISSING", "capture.STATUS_FIELD_MISSING", "capture.APPLICATION_ID_MISSING", "capture.RECORDS_PARTIALLY_PARSED"}:
        return "记录字段缺失或不完整"
    if code == "executor.UNEXPECTED_ERROR":
        return "程序处理异常"
    return "查询失败"


def _user_failure_reason(code: str) -> str:
    return {
        "progress.METHOD_NOT_ALLOWED": "官网不接受当前查询方式",
        "progress.AUTH_REJECTED": "官网拒绝了当前登录信息",
        "progress.SESSION_EXPIRED": "登录状态已失效",
        "progress.SESSION_MISSING": "尚未配置可用的登录会话",
        "progress.REQUEST_TIMEOUT": "官网响应超时",
        "progress.CONNECTION_FAILED": "暂时无法连接官网",
        "progress.ENDPOINT_UNAVAILABLE": "官网查询接口暂不可用",
        "progress.RESPONSE_REJECTED": "官网拒绝了本次查询",
        "progress.REQUEST_FIELD_MISSING": "查询请求缺少官网要求的信息",
        "CAPTURE_NO_PROGRESS": "捕获记录中没有可更新的进度",
        "capture.NO_REQUESTS": "没有找到可用的官网请求",
        "capture.RESPONSE_BODY_MISSING": "捕获记录缺少官网响应",
    }.get(code, "暂时无法查询官网进度")


def _user_failure_suggestion(code: str) -> str:
    return {
        "progress.METHOD_NOT_ALLOWED": "重新捕获个人投递页中的查询请求后再试。",
        "progress.AUTH_REJECTED": "确认官网仍处于登录状态；必要时重新登录并更新本地会话。",
        "progress.SESSION_EXPIRED": "重新登录官网后再查询。",
        "progress.SESSION_MISSING": "先登录官网并更新本地会话配置。",
        "progress.REQUEST_TIMEOUT": "稍后重试；如果持续发生，请检查网络。",
        "progress.CONNECTION_FAILED": "检查网络连接后再试。",
        "progress.ENDPOINT_UNAVAILABLE": "重新捕获个人投递页中的查询请求后再试。",
        "progress.RESPONSE_REJECTED": "确认官网可正常访问后再试；持续失败时查看本地诊断日志。",
        "progress.REQUEST_FIELD_MISSING": "重新捕获一次成功的个人投递查询请求。",
        "CAPTURE_NO_PROGRESS": "确认捕获的是个人投递记录首页。",
        "capture.NO_REQUESTS": "打开个人投递记录页后重新捕获。",
        "capture.RESPONSE_BODY_MISSING": "重新捕获包含官网响应的请求。",
    }.get(code, "稍后重试；如果继续失败，请查看本地诊断日志。")


def _query_status_for_issue(code: str) -> str:
    if code == "progress.ENDPOINT_UNCONFIGURED":
        return "not_integrated"
    if code in {"progress.AUTH_REJECTED", "progress.SESSION_EXPIRED", "progress.SESSION_MISSING"}:
        return "auth_failed"
    if code in {
        "capture.RESPONSE_NOT_JSON", "capture.JSON_INVALID", "capture.ITEMS_PATH_MISMATCH",
        "capture.RESPONSE_UNDETERMINED", "progress.METHOD_NOT_ALLOWED", "progress.ACCESS_DENIED",
        "progress.REQUEST_FIELD_MISSING", "progress.RESPONSE_REJECTED", "progress.ENDPOINT_UNAVAILABLE",
    }:
        # These responses need a fresh browser capture or endpoint review; none
        # of them proves that the user's authenticated session has expired.
        return "manual_required"
    # Timeouts, rate limits, and connectivity errors are retryable availability
    # failures. Keep them distinct from authentication failures.
    return "unavailable"


def _load_manual_capture(
    *,
    resolved_company: str,
    provider: str | None,
    capture_file: Path,
    capture_rules: list[CaptureRule],
    applications_cache: dict[str, list[RawApplication]],
    capture_backed_companies: set[str],
    adapter_errors: dict[str, SyncIssue],
) -> None:
    if not capture_file.exists():
        adapter_errors[resolved_company] = SyncIssue(
            code="CAPTURE_REQUIRED",
            message="需要先在官网完成一次查询并保存抓包结果",
        )
        return

    try:
        with stage("capture_parse", company=resolved_company):
            applications_cache[resolved_company] = _applications_from_capture_payload(
                capture=load_capture(capture_file),
                company=resolved_company,
                provider=provider,
                capture_rules=capture_rules,
            )
        capture_backed_companies.add(resolved_company)
    except Exception as exc:
        record_exception(exc, issue=CAPTURE_ISSUES["JSON_INVALID"] if isinstance(exc, json.JSONDecodeError) else None,
                         company=resolved_company)
        adapter_errors[resolved_company] = SyncIssue(
            code="CAPTURE_FAILED",
            message="抓包结果不可用，请重新捕获投递记录",
        )


def _capture_file_for_company(
    captures_dir: Path,
    *,
    resolved_company: str,
    company_name: str,
    capture_host: str | None,
    catalog: object,
    resolved_by_label: dict[str, str],
) -> Path | None:
    direct = capture_path(captures_dir, resolved_company)
    if direct.exists():
        return direct

    for path in captures_dir.glob("*-latest.json"):
        try:
            capture = load_capture(path)
        except Exception:
            continue
        label = str(capture.get("companyLabel") or capture.get("company_label") or "").strip()
        company = str(capture.get("company") or "").strip()
        if company_name in {label, company}:
            key = path.stem.removesuffix("-latest")
            resolved_by_label[company_name] = key
            return path
        if _capture_matches_company_domain(capture, catalog, resolved_company):
            return path
        if capture_host and _capture_matches_host(capture, capture_host):
            key = _capture_key(capture, path)
            resolved_by_label[company_name] = key
            return path
    return direct if direct.exists() else None


def _capture_file_for_unresolved_label(
    captures_dir: Path,
    *,
    company_name: str,
    capture_host: str | None,
    resolved_by_label: dict[str, str],
) -> tuple[str, Path] | None:
    cached = resolved_by_label.get(company_name)
    if cached:
        path = capture_path(captures_dir, cached)
        if path.exists():
            return cached, path

    if not captures_dir.exists():
        return None

    for path in captures_dir.glob("*-latest.json"):
        try:
            capture = load_capture(path)
        except Exception:
            continue
        label = str(capture.get("companyLabel") or capture.get("company_label") or "").strip()
        company = str(capture.get("company") or "").strip()
        if company_name in {label, company}:
            key = _capture_key(capture, path)
            resolved_by_label[company_name] = key
            return key, path
        if capture_host and _capture_matches_host(capture, capture_host):
            key = _capture_key(capture, path)
            resolved_by_label[company_name] = key
            return key, path
    return None


def _capture_matches_company_domain(capture: dict[str, object], catalog: object, resolved_company: str) -> bool:
    company_rule = getattr(catalog, "companies_by_key", {}).get(resolved_company)
    if company_rule is None:
        return False
    domains = getattr(company_rule, "domains", ())
    if not domains:
        return False

    urls = [str(capture.get("pageUrl") or "")]
    requests = capture.get("requests")
    if isinstance(requests, list):
        urls.extend(str(request.get("url") or "") for request in requests if isinstance(request, dict))

    for url in urls:
        host = urlparse(url).hostname or ""
        if host and any(_domain_matches(host, domain) for domain in domains):
            return True
    return False


def _capture_key(capture: dict[str, object], path: Path) -> str:
    company = str(capture.get("company") or "").strip()
    return company or path.stem.removesuffix("-latest")


def _capture_file_for_uuid(captures_dir: Path, capture_uuid: str | None) -> Path | None:
    expected = str(capture_uuid or "").strip()
    if not expected or not captures_dir.exists():
        return None
    for path in captures_dir.glob("*-latest.json"):
        try:
            capture = load_capture(path)
        except Exception:
            continue
        value = capture.get("capture_uuid") or capture.get("captureUuid")
        if str(value or "").strip() == expected:
            return path
    return None


def _capture_matches_host(capture: dict[str, object], capture_host: str) -> bool:
    expected = capture_host.lower().strip()
    if not expected:
        return False

    urls = [str(capture.get("pageUrl") or "")]
    requests = capture.get("requests")
    if isinstance(requests, list):
        urls.extend(str(request.get("url") or "") for request in requests if isinstance(request, dict))

    for url in urls:
        host = (urlparse(url).hostname or "").lower().strip()
        if host and _domain_matches(host, expected):
            return True
    return False


def _domain_matches(host: str, pattern: str) -> bool:
    normalized_host = host.lower().strip()
    normalized_pattern = pattern.lower().strip()
    if normalized_pattern.startswith("*."):
        suffix = normalized_pattern[2:]
        return normalized_host == suffix or normalized_host.endswith(f".{suffix}")
    return normalized_host == normalized_pattern or normalized_host.endswith(f".{normalized_pattern}")


def _try_load_capture_fallback(
    *,
    resolved_company: str,
    capture_file: Path,
    capture_rules: list[CaptureRule],
    applications_cache: dict[str, list[RawApplication]],
    capture_backed_companies: set[str],
    adapter_errors: dict[str, SyncIssue],
) -> None:
    try:
        applications = _applications_from_capture_payload(
            capture=load_capture(capture_file),
            company=resolved_company,
            provider=None,
            capture_rules=capture_rules,
        )
    except Exception as exc:
        record_exception(exc, issue=CAPTURE_ISSUES["JSON_INVALID"] if isinstance(exc, json.JSONDecodeError) else None,
                         company=resolved_company)
        return

    capture_backed_companies.add(resolved_company)
    if applications:
        applications_cache[resolved_company] = applications
        return

    adapter_errors[resolved_company] = SyncIssue(
        code="CAPTURE_NO_PROGRESS",
        message="未找到进度",
    )


def _applications_from_capture_payload(
    *,
    capture: dict[str, object],
    company: str,
    provider: str | None,
    capture_rules: list[CaptureRule],
) -> list[RawApplication]:
    capture = normalize_capture_payload(capture)
    company = str(capture.get("company") or company).strip().lower()
    try:
        with stage("builtin_rule_parse", company=company):
            applications, _ = applications_from_rules(capture, company=company, rules=capture_rules)
    except Exception as exc:
        record_exception(exc, issue=CAPTURE_ISSUES["ENDPOINT_CONFLICT"] if isinstance(exc, DiagnosticError) else None)
        applications = []
    if applications:
        return applications
    try:
        with stage("generic_parse", company=company):
            applications = applications_from_capture(capture, company=company, provider=provider)
    except DiagnosticError as exc:
        record_exception(exc, issue=CAPTURE_ISSUES["ENDPOINT_CONFLICT"])
        raise
    if applications:
        recover_issues({"capture.ITEMS_PATH_MISMATCH", "capture.RECORDS_PARTIALLY_PARSED",
                        "capture.JOB_FIELD_MISSING", "capture.STATUS_FIELD_MISSING",
                        "capture.APPLICATION_ID_MISSING", "capture.ENDPOINT_CONFLICT",
                        "capture.BUILTIN_RULES_INVALID"},
                       stage_name="builtin_rule_parse", evidence={"fallback": "generic_parse"}, company=company)
    return applications


def _sessions_by_label(sessions: dict[str, SessionConfig]) -> dict[str, str]:
    labels: dict[str, str] = {}
    for key, session in sessions.items():
        labels[normalize_company_key(key)] = key
        labels[normalize_company_key(session.company)] = key
        if session.company_label:
            labels[normalize_company_key(session.company_label)] = key
    return labels


def _session_for_company(
    company: str,
    *,
    sessions: dict[str, SessionConfig],
    catalog: object,
) -> SessionConfig | None:
    direct = sessions.get(company)
    if direct is not None:
        return direct

    company_rule = getattr(catalog, "companies_by_key", {}).get(company)
    if company_rule is None:
        return None
    domains = tuple(getattr(company_rule, "domains", ()))
    if not domains:
        return None

    for session in sessions.values():
        hosts = []
        parsed = urlparse(str(session.base_url or ""))
        if parsed.hostname:
            hosts.append(parsed.hostname)
        label = str(session.company_label or "")
        if label and "." in label:
            hosts.append(label)
        if any(_domain_matches(host, domain) for host in hosts for domain in domains):
            return session
    return None


def _load_from_session_endpoint(
    *,
    resolved_company: str,
    session: SessionConfig,
    applications_cache: dict[str, list[RawApplication]],
    adapter_errors: dict[str, SyncIssue],
) -> None:
    try:
        with stage("site_query", company=resolved_company):
            applications_cache[resolved_company] = fetch_rule_based_applications(session)
    except AdapterSessionError as exc:
        query_exception(exc, company=resolved_company)
        adapter_errors[resolved_company] = SyncIssue(
            code="progress.SESSION_MISSING",
            message=PROGRESS_ISSUES["SESSION_MISSING"].message,
        )
    except Exception as exc:
        issue = query_exception(exc, company=resolved_company)
        adapter_errors[resolved_company] = SyncIssue(
            code=issue.code,
            message=issue.message,
        )


def _load_from_adapter(
    *,
    company_name: str,
    resolved_company: str,
    registry: AdapterRegistry,
    sessions: dict[str, SessionConfig],
    applications_cache: dict[str, list[RawApplication]],
    adapter_errors: dict[str, SyncIssue],
) -> None:
    adapter = registry.create(company_name, sessions)
    if adapter is None:
        issue = PROGRESS_ISSUES["ENDPOINT_UNCONFIGURED"]
        record_issue(issue, company=resolved_company, action="保留旧进度和旧更新时间")
        adapter_errors[resolved_company] = SyncIssue(
            code=issue.code,
            message=f"暂不支持同步：{company_name} 还没有适配器",
        )
        return

    try:
        with stage("site_query", company=resolved_company):
            applications_cache[resolved_company] = adapter.fetch_applications()
    except AdapterSessionError as exc:
        query_exception(exc, company=resolved_company)
        adapter_errors[resolved_company] = SyncIssue(
            code="progress.SESSION_MISSING",
            message=PROGRESS_ISSUES["SESSION_MISSING"].message,
        )
    except AdapterNotImplementedError as exc:
        query_exception(exc, company=resolved_company)
        adapter_errors[resolved_company] = SyncIssue(
            code="progress.ENDPOINT_UNCONFIGURED",
            message=PROGRESS_ISSUES["ENDPOINT_UNCONFIGURED"].message,
        )
    except Exception as exc:
        issue = query_exception(exc, company=resolved_company)
        adapter_errors[resolved_company] = SyncIssue(
            code=issue.code,
            message=issue.message or "同步失败，请根据本地诊断建议处理后重试",
        )


def _load_or_create_workbook(workbook_path: Path, sheet_name: str | None, columns: ExcelColumns) -> Workbook:
    if workbook_path.exists():
        return load_workbook(workbook_path)

    workbook = Workbook()
    sheet = workbook.active
    if sheet_name:
        sheet.title = sheet_name
    sheet.append(
        [
            columns.company,
            columns.job_title,
            columns.raw_status,
            columns.last_synced_at,
            columns.sync_status,
        ]
    )
    return workbook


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
        ROW_UUID_COLUMN,
        CAPTURE_UUID_COLUMN,
        COMPANY_KEY_COLUMN,
        CAPTURE_HOST_COLUMN,
    ]
    next_col = sheet.max_column + 1
    for name in required:
        if name not in header:
            sheet.cell(row=1, column=next_col).value = name
            header[name] = next_col
            next_col += 1
    _hide_internal_columns(sheet, header)


def _require_column(header: dict[str, int], name: str) -> int:
    if name not in header:
        raise ValueError(f"Excel is missing required column: {name}")
    return header[name]


def _remove_column_if_present(sheet: Worksheet, header: dict[str, int], name: str) -> None:
    col = header.get(name)
    if col is not None:
        sheet.delete_cols(col)


def _match_applications(
    applications: list[RawApplication], *, source_id: str | None = None,
    job_title: str | None = None,
) -> ApplicationMatch | None:
    from jat.capture.title_validation import is_valid_job_title

    applications = [item for item in applications if is_valid_job_title(
        item.job_title,
        field_path=str(item.extra.get("_capture_evidence", {}).get("job_title_path") or "")
        if isinstance(item.extra, dict) and isinstance(item.extra.get("_capture_evidence"), dict) else None,
        raw_status=item.raw_status,
    )]
    if not applications:
        return None
    if source_id:
        matching = [item for item in applications if item.source_id == source_id]
        if not matching:
            return None
        identities = {(item.job_title.strip().casefold(), item.raw_status) for item in matching}
        return ApplicationMatch(matching) if len(identities) == 1 else None
    if len(applications) == 1:
        return ApplicationMatch(applications)
    title = (job_title or "").strip().casefold()
    if not title:
        return None
    matching = [item for item in applications if item.job_title.strip().casefold() == title]
    # A title can be reused for multiple applications with different statuses.
    # Without a stable source ID, only a single exact-title candidate is safe.
    return ApplicationMatch(matching) if len(matching) == 1 else None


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


def _write_capture_host(sheet: Worksheet, row: int, col: int, capture_file: Path) -> None:
    try:
        capture = load_capture(capture_file)
    except Exception:
        return
    host = _capture_host(capture)
    if host:
        _write(sheet, row, col, host)


def _write_capture_uuid(sheet: Worksheet, row: int, col: int, capture_file: Path) -> None:
    try:
        capture = load_capture(capture_file)
    except Exception:
        return
    value = capture.get("capture_uuid") or capture.get("captureUuid")
    if isinstance(value, str) and value.strip():
        _write(sheet, row, col, value.strip())


def _capture_host(capture: dict[str, object]) -> str:
    urls = [str(capture.get("pageUrl") or "")]
    requests = capture.get("requests")
    if isinstance(requests, list):
        urls.extend(str(request.get("url") or "") for request in requests if isinstance(request, dict))
    for url in urls:
        host = urlparse(url).hostname
        if host:
            return host
    return ""


def _repair_row_uuids(sheet: Worksheet, row_uuid_col: int) -> None:
    seen: set[str] = set()
    for row in range(2, sheet.max_row + 1):
        existing = _cell_text(sheet, row, row_uuid_col)
        if not existing or existing in seen:
            existing = str(uuid4())
            _write(sheet, row, row_uuid_col, existing)
        seen.add(existing)


def _hide_internal_columns(sheet: Worksheet, header: dict[str, int]) -> None:
    for name in [ROW_UUID_COLUMN, CAPTURE_UUID_COLUMN, COMPANY_KEY_COLUMN, CAPTURE_HOST_COLUMN]:
        col = header.get(name)
        if col is not None:
            sheet.column_dimensions[sheet.cell(row=1, column=col).column_letter].hidden = True


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            result.append(value)
            seen.add(value)
    return result



