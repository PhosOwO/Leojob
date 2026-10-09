from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

from openpyxl import Workbook, load_workbook

from jat.capture import applications_from_capture
from jat.capture.discovery import discover_candidates
from jat.capture.importer import import_capture_payload, normalize_capture_payload, session_payload_from_capture
from jat.capture.llm_discovery import RuleProposalLlm, propose_rule_with_llm
from jat.capture.rules import CaptureRule, applications_from_rules, empty_rule, load_all_rules, save_builtin_rule, validate_rule
from jat.capture.session_import import import_session_payload_to_sessions
from jat.core.models import ExcelColumns, RawApplication
from jat.resume.llm import ResumeLlmError
from jat.executor import DiagnosticError, current_operation, diagnosed, record_exception, record_issue, record_step, recover_issues, stage
from jat.capture.diagnostics import ISSUES, display_status, inspect_responses, model_failure_kind
from jat.sync.diagnostics import ISSUES as SYNC_ISSUES
from jat.progress.site_status import write_site_statuses


SUMMARY_MESSAGES = {
    "synced": "解析成功",
    "no_applications": "未识别到投递记录，请重新捕获",
    "missing_response_body": "缺少响应数据，请重新捕获",
    "llm_failed": "规则识别失败，请检查模型配置",
    "rule_failed": "规则校验失败，请检查模型配置",
    "save_failed": "保存失败，请启动本地助手后重试",
    "helper_error": "保存失败，请启动本地助手后重试",
    "network_error": "保存失败，请启动本地助手后重试",
    "capture_saved_only": "保存成功",
    "empty": "官网暂无投递记录",
    "session_import_failed": "记录已解析，会话配置未保存；请重新登录后捕获",
    "excel_write_failed": "记录已解析，Excel保存失败；请关闭文件后重试",
    "endpoint_conflict": "接口结果冲突，记录未更新；请重新捕获",
    "response_not_json": "响应格式不符，请重新捕获投递记录",
    "json_invalid": "响应格式无效，请重新捕获",
    "items_path_mismatch": "接口结构已变化，请重新捕获",
}

ROW_UUID_COLUMN = "__row_uuid"
CAPTURE_UUID_COLUMN = "__capture_uuid"
COMPANY_KEY_COLUMN = "__company_key"
CAPTURE_HOST_COLUMN = "__capture_host"


@dataclass(frozen=True)
class CaptureIngestSummary:
    status: str
    message: str
    requests_seen: int
    json_responses: int
    applications_found: int
    excel_rows_updated: int
    workbook_path: str | None = None
    diagnostics_id: str = ""
    diagnostics_status: str = ""
    diagnostics_saved: bool = True

    def to_payload(self) -> dict[str, object]:
        return asdict(self)


@diagnosed("capture", "capture_import")
def ingest_capture_payload(
    *,
    payload: dict[str, object],
    captures_dir: Path,
    sessions_path: Path,
    workbook_path: Path,
    sheet_name: str | None = None,
    columns: ExcelColumns | None = None,
    builtin_rules_path: Path | None = None,
    llm_config_path: Path | None = None,
    llm: RuleProposalLlm | None = None,
) -> tuple[Path, CaptureIngestSummary]:
    with stage("capture_read"):
        payload = normalize_capture_payload(payload)
        plugin_events = payload.get("diagnostics")
        for event in (plugin_events if isinstance(plugin_events, list) else [])[:20]:
            if isinstance(event, dict):
                code = str(event.get("code") or "").removeprefix("capture.")
                if code in {"LISTENER_FAILED", "BUFFER_TRUNCATED", "HELPER_UNREACHABLE", "HELPER_AUTH_REJECTED"}:
                    record_issue(ISSUES[code], company=str(event.get("company") or ""),
                                 evidence={"source": "plugin"}, resolved=code.startswith("HELPER_"),
                                 action="本次已重新连接" if code.startswith("HELPER_") else "查看捕获完整性")
        inspect_responses(payload)
        capture_path = import_capture_payload(payload=payload, captures_dir=captures_dir)
        record_step("捕获已保存", evidence={"capture_uuid": payload.get("capture_uuid")})

    company = str(payload.get("company") or "").strip().lower()
    provider = str(payload.get("provider") or "").strip() or None
    requests_seen, json_responses = _capture_counts(payload)
    session_imported = False
    with stage("application_parse", company=company):
        record_step("开始识别投递记录", evidence={"requests_seen": requests_seen, "json_responses": json_responses})
        applications, failure_status, query_session_payload = _extract_applications(
            payload,
            company=company,
            provider=provider,
            builtin_rules_path=builtin_rules_path,
            llm_config_path=llm_config_path,
            llm=llm,
        )
    if query_session_payload is not None:
        try:
            with stage("session_save", company=company):
                import_session_payload_to_sessions(payload=query_session_payload, sessions_path=sessions_path)
                session_imported = True
                record_step("会话配置已导入本地文件")
        except Exception as exc:
            record_exception(exc, issue=ISSUES["SESSION_IMPORT_FAILED"])
            failure_status = "session_import_failed"
    else:
        record_stage("session_save", "skipped", company=company)

    if not applications:
        record_stage("field_validation", "skipped", company=company)
        record_stage("workbook_write", "skipped", company=company)
        if failure_status == "empty":
            status = "empty"
        elif failure_status in {"llm_failed", "rule_failed", "session_import_failed", "endpoint_conflict"}:
            status = failure_status
        else:
            status = _diagnostic_failure_status() or ("missing_response_body" if _has_suspicious_request_without_body(payload) else (failure_status or "no_applications"))
        return capture_path, CaptureIngestSummary(
            status=status,
            message=summary_message(status),
            requests_seen=requests_seen,
            json_responses=json_responses,
            applications_found=0,
            excel_rows_updated=0,
        )

    recover_issues({"capture.ITEMS_PATH_MISMATCH", "capture.ENDPOINT_CONFLICT"},
                   stage_name="builtin_rule_parse", evidence={"fallback": "valid_applications"}, company=company)
    with stage("field_validation", company=company):
        if "." in _company_label(payload) and " " not in _company_label(payload):
            record_issue(ISSUES["COMPANY_UNCERTAIN"], action="保留公司绑定，允许修正显示名称")
    applications_to_sync = _latest_applications_by_company(applications)
    try:
        with stage("workbook_write", company=company):
            updated = upsert_applications_to_workbook(
                workbook_path=workbook_path,
                sheet_name=sheet_name,
                applications=applications_to_sync,
                company_label=_company_label(payload),
                capture_uuid=_capture_uuid(payload),
                capture_host=_capture_host(payload),
                columns=columns or ExcelColumns(),
            )
            record_step("Excel写入完成", evidence={"applications_found": len(applications), "rows_updated": updated})
    except Exception as exc:
        record_exception(exc, issue=SYNC_ISSUES["WRITE_FAILED"])
        return capture_path, CaptureIngestSummary(status="excel_write_failed", message=summary_message("excel_write_failed"),
            requests_seen=requests_seen, json_responses=json_responses, applications_found=len(applications),
            excel_rows_updated=0)
    if session_imported:
        try:
            with stage("site_status_write", company=company):
                run = current_operation()
                write_site_statuses(
                    workbook_path.with_suffix(".site_status.json"),
                    {company: {"status": "queryable", "queried_at": datetime.now().replace(microsecond=0).isoformat(sep=" ")}},
                    run.id if run else "",
                )
                record_step("抓包解析和会话导入成功，已刷新站点同步状态")
        except Exception as exc:
            record_exception(exc, issue=ISSUES["SITE_STATUS_UPDATE_FAILED"])
    return capture_path, CaptureIngestSummary(
        status=failure_status if failure_status == "session_import_failed" else "synced",
        message=summary_message(failure_status if failure_status == "session_import_failed" else "synced"),
        requests_seen=requests_seen,
        json_responses=json_responses,
        applications_found=len(applications),
        excel_rows_updated=updated,
        workbook_path=str(workbook_path),
    )


def _extract_applications(
    payload: dict[str, object],
    *,
    company: str,
    provider: str | None,
    builtin_rules_path: Path | None,
    llm_config_path: Path | None,
    llm: RuleProposalLlm | None,
) -> tuple[list[RawApplication], str, dict[str, object] | None]:
    try:
        rules = load_all_rules(builtin_path=builtin_rules_path)
    except Exception as exc:
        record_exception(exc, issue=ISSUES["BUILTIN_RULES_INVALID"])
        rules = []
    record_step("开始尝试已验证 builtin 规则", evidence={"candidate_count": sum(rule.company == company for rule in rules)})
    try:
        with stage("builtin_rule_parse", company=company):
            applications, rule = applications_from_rules(payload, company=company, rules=rules)
    except Exception as exc:
        record_exception(exc, issue=ISSUES["ENDPOINT_CONFLICT"] if isinstance(exc, DiagnosticError) else None)
        applications, rule = [], None
    if applications and rule is not None:
        record_step("builtin 规则命中", evidence={"items_path": rule.items_path, "job_title_path": rule.job_title_path,
                    "status_path": rule.status_path, "applications_found": len(applications)})
        return applications, "", _session_payload_from_rule(payload, rule)
    record_step("builtin 规则未能解析，尝试通用解析")
    known_empty = empty_rule(payload, company, rules)
    if known_empty is not None:
        recover_issues({"capture.ITEMS_PATH_MISMATCH", "capture.RECORDS_PARTIALLY_PARSED",
                        "capture.JOB_FIELD_MISSING", "capture.STATUS_FIELD_MISSING",
                        "capture.APPLICATION_ID_MISSING", "capture.ENDPOINT_CONFLICT"},
                       stage_name="builtin_rule_parse", evidence={"fallback": "known_empty_result"}, company=company)
        record_step("已验证的个人投递接口返回空列表，保留历史数据")
        return [], "empty", _session_payload_from_rule(payload, known_empty)

    try:
        with stage("generic_parse", company=company):
            applications = applications_from_capture(payload, company=company, provider=provider)
    except DiagnosticError as exc:
        record_exception(exc, issue=ISSUES["ENDPOINT_CONFLICT"])
        return [], "endpoint_conflict", None
    except Exception as exc:
        record_exception(exc)
        applications = []
    if applications:
        recover_issues({"capture.ITEMS_PATH_MISMATCH", "capture.RECORDS_PARTIALLY_PARSED",
                        "capture.JOB_FIELD_MISSING", "capture.STATUS_FIELD_MISSING",
                        "capture.APPLICATION_ID_MISSING", "capture.ENDPOINT_CONFLICT",
                        "capture.BUILTIN_RULES_INVALID"},
                       stage_name="builtin_rule_parse", evidence={"fallback": "generic_parse"}, company=company)
        record_step("通用解析回退成功，前序规则失败已恢复", evidence={"applications_found": len(applications)})
        return applications, "", session_payload_from_capture(payload)

    candidates = discover_candidates(payload)
    record_step("候选接口筛选完成，进入规则发现回退", evidence={"candidate_count": len(candidates), "fallback": "rule_discovery"})
    for candidate in candidates:
        record_step("候选接口证据", evidence={"url": candidate.url, "method": candidate.method,
                    "items_path": candidate.array_path, "request_index": candidate.request_index,
                    "score": candidate.score, "confidence": "high" if candidate.score >= 90 else "medium" if candidate.score >= 60 else "low"})
    if not candidates:
        record_issue(ISSUES["APPLICATION_ENDPOINT_NOT_FOUND"])
        return [], "no_applications", None

    try:
        proposed = propose_rule_with_llm(
            company=company,
            candidates=candidates,
            config_path=llm_config_path,
            llm=llm,
        )
    except ResumeLlmError as exc:
        record_exception(exc, issue=ISSUES["RULE_DISCOVERY_FAILED"], evidence={"failure_kind": model_failure_kind(exc)})
        return [], "llm_failed", None

    try:
        applications = validate_rule(payload, proposed)
    except ValueError as exc:
        record_exception(exc, issue=ISSUES["RULE_VALIDATION_FAILED"], evidence={"items_path": proposed.items_path,
                         "job_title_path": proposed.job_title_path, "status_path": proposed.status_path})
        return [], "rule_failed", None

    try:
        save_builtin_rule(proposed, builtin_rules_path)
    except Exception as exc:
        record_exception(exc, issue=ISSUES["RULE_SAVE_FAILED"],
                         evidence={"items_path": proposed.items_path, "job_title_path": proposed.job_title_path,
                                   "status_path": proposed.status_path})
        return applications, "", _session_payload_from_rule(payload, proposed)
    recover_issues({"capture.BUILTIN_RULES_INVALID", "executor.UNEXPECTED_ERROR"},
                   stage_name="generic_parse", evidence={"fallback": "validated_discovered_rule"}, company=company)
    record_step("规则发现回退成功，前序解析失败已恢复", evidence={"items_path": proposed.items_path,
                "job_title_path": proposed.job_title_path, "status_path": proposed.status_path,
                "applications_found": len(applications)})
    return applications, "", _session_payload_from_rule(payload, proposed)


def summary_message(status: str) -> str:
    return SUMMARY_MESSAGES.get(status, "解析失败，请重试")


def _diagnostic_failure_status() -> str:
    run = current_operation()
    if run is None:
        return ""
    codes = {event.code for event in run.events if event.severity == "error" and not event.resolved}
    if "capture.JSON_INVALID" in codes:
        return "json_invalid"
    if "capture.RESPONSE_NOT_JSON" in codes:
        return "response_not_json"
    if "capture.ITEMS_PATH_MISMATCH" in codes:
        return "items_path_mismatch"
    if "capture.NO_REQUESTS" in codes:
        return "no_applications"
    return ""


def _session_payload_from_rule(capture: dict[str, object], rule: CaptureRule) -> dict[str, object] | None:
    request = _request_for_rule(capture, rule)
    if request is None:
        return None

    url = str(request.get("url") or "")
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return None

    applications: dict[str, object] = {
        "method": rule.method,
        "url": parsed.path + (f"?{parsed.query}" if parsed.query else ""),
        "items_path": rule.items_path,
        "job_title_path": rule.job_title_path,
        "status_path": rule.status_path,
        "source_url": str(capture.get("pageUrl") or ""),
    }
    if rule.id_path:
        applications["id_path"] = rule.id_path
    if rule.applied_at_path:
        applications["applied_at_path"] = rule.applied_at_path
    if rule.job_title_paths:
        applications["job_title_paths"] = list(rule.job_title_paths)
    if rule.status_paths:
        applications["status_paths"] = list(rule.status_paths)
    if rule.id_paths:
        applications["id_paths"] = list(rule.id_paths)
    if rule.applied_at_paths:
        applications["applied_at_paths"] = list(rule.applied_at_paths)
    if rule.status_map:
        applications["status_map"] = rule.status_map

    request_body = request.get("requestBody")
    if isinstance(request_body, dict):
        applications["payload"] = request_body

    session_payload: dict[str, object] = {
        "company": rule.company,
        "enabled": True,
        "mode": "auto",
        "base_url": f"{parsed.scheme}://{parsed.netloc}",
        "applications": applications,
    }

    company_label = capture.get("companyLabel") or capture.get("company_label")
    if isinstance(company_label, str) and company_label.strip():
        session_payload["company_label"] = company_label.strip()

    provider = capture.get("provider")
    if isinstance(provider, str) and provider.strip():
        session_payload["provider"] = provider.strip().lower()

    headers = request.get("requestHeaders")
    if isinstance(headers, dict):
        clean_headers = {str(key).lower(): str(value) for key, value in headers.items() if str(value).strip()}
        if _has_auth_header(clean_headers):
            session_payload["headers"] = clean_headers

    return session_payload


def _request_for_rule(capture: dict[str, object], rule: CaptureRule) -> dict[str, object] | None:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return None
    for request in requests:
        if not isinstance(request, dict):
            continue
        method = str(request.get("method") or "GET").upper()
        url = str(request.get("url") or "")
        if method == rule.method and rule.url_contains in url:
            return request
    return None


def _has_auth_header(headers: dict[str, str]) -> bool:
    return any(
        str(headers.get(name) or "").strip()
        for name in ["cookie", "authorization", "csrftoken", "x-csrf-token", "x-xsrf-token"]
    )


def upsert_applications_to_workbook(
    *,
    workbook_path: Path,
    sheet_name: str | None,
    applications: list[RawApplication],
    company_label: str,
    capture_uuid: str,
    capture_host: str,
    columns: ExcelColumns,
) -> int:
    try:
        workbook = _load_or_create_workbook(workbook_path, sheet_name, columns)
    except Exception as exc:
        raise DiagnosticError(SYNC_ISSUES["WORKBOOK_INVALID"], {"exception_type": type(exc).__name__}) from exc
    sheet = workbook[sheet_name] if sheet_name else workbook.active
    header = _read_header(sheet)
    _ensure_columns(sheet, header, columns)
    header = _read_header(sheet)

    company_col = _require_column(header, columns.company)
    job_col = _require_column(header, columns.job_title)
    raw_col = _require_column(header, columns.raw_status)
    synced_col = _require_column(header, columns.last_synced_at)
    sync_status_col = _require_column(header, columns.sync_status)
    row_uuid_col = _require_column(header, ROW_UUID_COLUMN)
    capture_uuid_col = _require_column(header, CAPTURE_UUID_COLUMN)
    company_key_col = _require_column(header, COMPANY_KEY_COLUMN)
    capture_host_col = _require_column(header, CAPTURE_HOST_COLUMN)

    now = datetime.now().replace(microsecond=0).isoformat(sep=" ")
    updated = 0
    for application in applications:
        title = application.job_title or ""
        row = _find_company_row_to_keep(
            sheet,
            company_col,
            job_col,
            company_key_col,
            company_label,
            application.company,
            title,
        )
        if row is None:
            row = sheet.max_row + 1
            sheet.cell(row=row, column=company_col).value = company_label or application.company

        _ensure_row_uuid(sheet, row, row_uuid_col)
        if title:
            sheet.cell(row=row, column=job_col).value = title
        with stage("field_validation", company=application.company,
                   record_uuid=str(sheet.cell(row=row, column=row_uuid_col).value)):
            sheet.cell(row=row, column=raw_col).value = display_status(application.raw_status)
        sheet.cell(row=row, column=synced_col).value = now
        sheet.cell(row=row, column=sync_status_col).value = "已同步"
        if capture_uuid:
            sheet.cell(row=row, column=capture_uuid_col).value = capture_uuid
        sheet.cell(row=row, column=company_key_col).value = application.company
        if capture_host:
            sheet.cell(row=row, column=capture_host_col).value = capture_host
        updated += 1

    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    _hide_internal_columns(sheet, _read_header(sheet))
    try:
        workbook.save(workbook_path)
    except OSError as exc:
        issue = SYNC_ISSUES["FILE_ACCESS_DENIED" if isinstance(exc, PermissionError) else "WRITE_FAILED"]
        raise DiagnosticError(issue, {"exception_type": type(exc).__name__}) from exc
    return updated


def _latest_applications_by_company(applications: list[RawApplication]) -> list[RawApplication]:
    latest: dict[str, tuple[tuple[datetime, str, str], int, RawApplication]] = {}
    for index, application in enumerate(applications):
        company = application.company.strip().lower() if application.company else ""
        key = company or f"__row_{index}"
        sort_key = (_application_datetime(application), _application_time_text(application), application.source_id or "")
        existing = latest.get(key)
        if existing is None or (sort_key, index) > (existing[0], existing[1]):
            latest[key] = (sort_key, index, application)
    return [item[2] for item in sorted(latest.values(), key=lambda item: item[1])]


def _application_datetime(application: RawApplication) -> datetime:
    text = _application_time_text(application)
    if not text:
        return datetime.min

    normalized = text.removesuffix("Z").replace("T", " ")
    for fmt in [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%Y/%m/%d",
    ]:
        try:
            return datetime.strptime(normalized[:19], fmt)
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return datetime.min


def _application_time_text(application: RawApplication) -> str:
    for key in ["applied_at", "applyTime", "appliedAt", "createdOn", "createTime", "deliverTime", "stageTime"]:
        value = application.extra.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _capture_counts(payload: dict[str, object]) -> tuple[int, int]:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        return 0, 0
    json_responses = sum(1 for item in requests if isinstance(item, dict) and item.get("responseJson") is not None)
    return len(requests), json_responses


def _has_suspicious_request_without_body(payload: dict[str, object]) -> bool:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        return False
    for request in requests:
        if not isinstance(request, dict):
            continue
        if request.get("responseJson") is not None:
            continue
        url = str(request.get("url") or "").lower()
        path = urlparse(url).path.lower()
        if any(word in path for word in ["apply", "application", "deliver", "resume", "interview", "record"]):
            if any(word in path for word in ["recommend", "search", "position/list", "job/list"]):
                continue
            return True
    return False


def _company_label(payload: dict[str, object]) -> str:
    label = str(payload.get("companyLabel") or payload.get("company_label") or "").strip()
    if label:
        return label
    return str(payload.get("company") or "").strip()


def _capture_uuid(payload: dict[str, object]) -> str:
    value = payload.get("capture_uuid") or payload.get("captureUuid")
    return str(value or "").strip()


def _capture_host(payload: dict[str, object]) -> str:
    urls = [str(payload.get("pageUrl") or "")]
    requests = payload.get("requests")
    if isinstance(requests, list):
        urls.extend(str(request.get("url") or "") for request in requests if isinstance(request, dict))
    for url in urls:
        host = urlparse(url).hostname
        if host:
            return host
    return ""


def _load_or_create_workbook(workbook_path: Path, sheet_name: str | None, columns: ExcelColumns) -> Workbook:
    if workbook_path.exists():
        return load_workbook(workbook_path)
    workbook = Workbook()
    sheet = workbook.active
    if sheet_name:
        sheet.title = sheet_name
    sheet.append([columns.company, columns.job_title, columns.raw_status, columns.last_synced_at, columns.sync_status])
    return workbook


def _ensure_columns(sheet: object, header: dict[str, int], columns: ExcelColumns) -> None:
    next_col = sheet.max_column + 1
    for name in [
        columns.raw_status,
        columns.last_synced_at,
        columns.sync_status,
        ROW_UUID_COLUMN,
        CAPTURE_UUID_COLUMN,
        COMPANY_KEY_COLUMN,
        CAPTURE_HOST_COLUMN,
    ]:
        if name not in header:
            sheet.cell(row=1, column=next_col).value = name
            header[name] = next_col
            next_col += 1
    _hide_internal_columns(sheet, header)


def _read_header(sheet: object) -> dict[str, int]:
    header: dict[str, int] = {}
    for col in range(1, sheet.max_column + 1):
        value = sheet.cell(row=1, column=col).value
        if value is not None and str(value).strip():
            header[str(value).strip()] = col
    return header


def _require_column(header: dict[str, int], name: str) -> int:
    if name not in header:
        raise ValueError(f"Excel is missing required column: {name}")
    return header[name]


def _find_company_row_to_keep(
    sheet: object,
    company_col: int,
    job_col: int,
    company_key_col: int,
    company_label: str,
    company_key: str,
    title: str,
) -> int | None:
    rows = _find_company_rows(sheet, company_col, company_key_col, company_label, company_key)
    if not rows:
        return None

    target = rows[0]
    if title:
        target = next((row for row in rows if _cell_text(sheet, row, job_col) == title), target)

    for row in sorted((row for row in rows if row != target), reverse=True):
        sheet.delete_rows(row, 1)
        if row < target:
            target -= 1
    return target


def _find_company_rows(sheet: object, company_col: int, company_key_col: int, company_label: str, company_key: str) -> list[int]:
    company_names = {name for name in [company_label, company_key] if name}
    rows: list[int] = []
    for row in range(2, sheet.max_row + 1):
        company = _cell_text(sheet, row, company_col)
        bound_key = _cell_text(sheet, row, company_key_col)
        if bound_key == company_key or company in company_names:
            rows.append(row)
    return rows


def _ensure_row_uuid(sheet: object, row: int, row_uuid_col: int) -> None:
    if not _cell_text(sheet, row, row_uuid_col):
        sheet.cell(row=row, column=row_uuid_col).value = str(uuid4())


def _hide_internal_columns(sheet: object, header: dict[str, int]) -> None:
    for name in [ROW_UUID_COLUMN, CAPTURE_UUID_COLUMN, COMPANY_KEY_COLUMN, CAPTURE_HOST_COLUMN]:
        col = header.get(name)
        if col is not None:
            sheet.column_dimensions[sheet.cell(row=1, column=col).column_letter].hidden = True


def _cell_text(sheet: object, row: int, col: int) -> str:
    value = sheet.cell(row=row, column=col).value
    if value is None:
        return ""
    return str(value).strip()
