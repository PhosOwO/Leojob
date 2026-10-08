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
from jat.capture.rules import CaptureRule, applications_from_rules, load_all_rules, save_builtin_rule, validate_rule
from jat.capture.session_import import import_session_payload_to_sessions
from jat.core.models import ExcelColumns, RawApplication
from jat.resume.llm import ResumeLlmError


SUMMARY_MESSAGES = {
    "synced": "解析成功",
    "no_applications": "解析失败，请重试",
    "missing_response_body": "解析失败，请重试",
    "llm_failed": "解析失败，请检查配置",
    "rule_failed": "解析失败，请检查配置",
    "save_failed": "保存失败，请确认本地助手已启动后重试",
    "helper_error": "保存失败，请确认本地助手已启动后重试",
    "network_error": "保存失败，请确认本地助手已启动后重试",
    "capture_saved_only": "保存成功",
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

    def to_payload(self) -> dict[str, object]:
        return asdict(self)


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
    payload = normalize_capture_payload(payload)
    capture_path = import_capture_payload(payload=payload, captures_dir=captures_dir)

    company = str(payload.get("company") or "").strip().lower()
    provider = str(payload.get("provider") or "").strip() or None
    requests_seen, json_responses = _capture_counts(payload)
    applications, failure_status, query_session_payload = _extract_applications(
        payload,
        company=company,
        provider=provider,
        builtin_rules_path=builtin_rules_path,
        llm_config_path=llm_config_path,
        llm=llm,
    )
    if query_session_payload is not None:
        import_session_payload_to_sessions(payload=query_session_payload, sessions_path=sessions_path)

    if not applications:
        if failure_status in {"llm_failed", "rule_failed"}:
            status = failure_status
        else:
            status = "missing_response_body" if _has_suspicious_request_without_body(payload) else (failure_status or "no_applications")
        return capture_path, CaptureIngestSummary(
            status=status,
            message=summary_message(status),
            requests_seen=requests_seen,
            json_responses=json_responses,
            applications_found=0,
            excel_rows_updated=0,
        )

    applications_to_sync = _latest_applications_by_company(applications)
    updated = upsert_applications_to_workbook(
        workbook_path=workbook_path,
        sheet_name=sheet_name,
        applications=applications_to_sync,
        company_label=_company_label(payload),
        capture_uuid=_capture_uuid(payload),
        capture_host=_capture_host(payload),
        columns=columns or ExcelColumns(),
    )
    return capture_path, CaptureIngestSummary(
        status="synced",
        message=summary_message("synced"),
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
    rules = load_all_rules(builtin_path=builtin_rules_path)
    applications, rule = applications_from_rules(payload, company=company, rules=rules)
    if applications and rule is not None:
        return applications, "", _session_payload_from_rule(payload, rule)

    applications = applications_from_capture(payload, company=company, provider=provider)
    if applications:
        return applications, "", session_payload_from_capture(payload)

    candidates = discover_candidates(payload)
    if not candidates:
        return [], "no_applications", None

    try:
        proposed = propose_rule_with_llm(
            company=company,
            candidates=candidates,
            config_path=llm_config_path,
            llm=llm,
        )
    except ResumeLlmError:
        return [], "llm_failed", None

    try:
        applications = validate_rule(payload, proposed)
    except ValueError:
        return [], "rule_failed", None

    save_builtin_rule(proposed, builtin_rules_path)
    return applications, "", _session_payload_from_rule(payload, proposed)


def summary_message(status: str) -> str:
    return SUMMARY_MESSAGES.get(status, "解析失败，请重试")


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
    workbook = _load_or_create_workbook(workbook_path, sheet_name, columns)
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
        sheet.cell(row=row, column=raw_col).value = application.raw_status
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
    workbook.save(workbook_path)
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
        if any(word in path for word in ["apply", "application", "deliver", "resume", "interview", "position"]):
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
