from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from jat.company import default_catalog, normalize_company_key, validate_company_key
from jat.progress.base import AdapterNotImplementedError, AdapterSessionError
from jat.progress.registry import AdapterRegistry
from jat.progress.rule_based import fetch_rule_based_applications
from jat.capture import applications_from_capture, capture_path, load_capture
from jat.capture.rules import CaptureRule, applications_from_rules, load_all_rules
from jat.core.models import ExcelColumns, RawApplication, SessionConfig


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
) -> SyncSummary:
    workbook = _load_or_create_workbook(workbook_path, sheet_name, columns)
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
    capture_backed_companies: set[str] = set()
    adapter_errors: dict[str, SyncIssue] = {}
    capture_rules = load_all_rules(builtin_path=builtin_rules_path)
    catalog = default_catalog()
    resolved_by_label: dict[str, str] = {}
    sessions_by_label = _sessions_by_label(sessions)

    for row in range(2, sheet.max_row + 1):
        company_name = _cell_text(sheet, row, company_col)
        if not company_name:
            continue

        resolved_company = (
            registry.resolve(company_name)
            or catalog.resolve_company_key(company_name)
            or sessions_by_label.get(normalize_company_key(company_name))
        )
        if resolved_company is None:
            try:
                resolved_company = resolved_by_label.get(company_name) or validate_company_key(company_name)
            except ValueError:
                _write(sheet, row, sync_status_col, f"暂不支持同步：{company_name} 不是有效公司标识")
                continue

        if resolved_company not in applications_cache and resolved_company not in adapter_errors:
            session = sessions.get(resolved_company)
            capture_file = _capture_file_for_company(
                captures_dir or Path("config") / "captures",
                resolved_company=resolved_company,
                company_name=company_name,
                catalog=catalog,
                resolved_by_label=resolved_by_label,
            )
            if capture_file is not None:
                resolved_company = resolved_by_label.get(company_name, resolved_company)
                session = sessions.get(resolved_company)

            if session is not None and session.mode == "manual_query":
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
                if session is None and capture_file is not None and capture_file.exists():
                    _try_load_capture_fallback(
                        resolved_company=resolved_company,
                        capture_file=capture_file,
                        capture_rules=capture_rules,
                        applications_cache=applications_cache,
                        capture_backed_companies=capture_backed_companies,
                    )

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

                if resolved_company not in applications_cache:
                    _load_from_adapter(
                        company_name=company_name,
                        resolved_company=resolved_company,
                        registry=registry,
                        sessions=sessions,
                        applications_cache=applications_cache,
                        adapter_errors=adapter_errors,
                    )

            if (
                resolved_company in applications_cache
                and resolved_company in capture_backed_companies
                and not applications_cache[resolved_company]
            ):
                adapter_errors[resolved_company] = SyncIssue(
                    code="CAPTURE_NO_APPLICATIONS",
                    message="抓包未找到投递记录",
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
        _write(
            sheet,
            row,
            sync_status_col,
            _sync_status_for(
                sessions.get(resolved_company),
                capture_backed=resolved_company in capture_backed_companies,
            ),
        )
        rows_updated += 1

    if not dry_run:
        workbook_path.parent.mkdir(parents=True, exist_ok=True)
        workbook.save(workbook_path)

    return SyncSummary(
        workbook_path=workbook_path,
        sheet_name=sheet.title,
        rows_seen=max(sheet.max_row - 1, 0),
        rows_updated=rows_updated,
        messages=_unique(messages),
        dry_run=dry_run,
    )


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
        applications_cache[resolved_company] = _applications_from_capture_payload(
            capture=load_capture(capture_file),
            company=resolved_company,
            provider=provider,
            capture_rules=capture_rules,
        )
        capture_backed_companies.add(resolved_company)
    except Exception as exc:
        adapter_errors[resolved_company] = SyncIssue(
            code="CAPTURE_FAILED",
            message=f"抓包结果不可用：{exc}",
        )


def _capture_file_for_company(
    captures_dir: Path,
    *,
    resolved_company: str,
    company_name: str,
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
    return direct if direct.exists() else None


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
) -> None:
    try:
        applications = _applications_from_capture_payload(
            capture=load_capture(capture_file),
            company=resolved_company,
            provider=None,
            capture_rules=capture_rules,
        )
    except Exception:
        return

    if applications:
        applications_cache[resolved_company] = applications
        capture_backed_companies.add(resolved_company)


def _applications_from_capture_payload(
    *,
    capture: dict[str, object],
    company: str,
    provider: str | None,
    capture_rules: list[CaptureRule],
) -> list[RawApplication]:
    applications, _ = applications_from_rules(capture, company=company, rules=capture_rules)
    if applications:
        return applications
    return applications_from_capture(capture, company=company, provider=provider)


def _sessions_by_label(sessions: dict[str, SessionConfig]) -> dict[str, str]:
    labels: dict[str, str] = {}
    for key, session in sessions.items():
        labels[normalize_company_key(key)] = key
        labels[normalize_company_key(session.company)] = key
        if session.company_label:
            labels[normalize_company_key(session.company_label)] = key
    return labels


def _load_from_session_endpoint(
    *,
    resolved_company: str,
    session: SessionConfig,
    applications_cache: dict[str, list[RawApplication]],
    adapter_errors: dict[str, SyncIssue],
) -> None:
    try:
        applications_cache[resolved_company] = fetch_rule_based_applications(session)
    except AdapterSessionError as exc:
        adapter_errors[resolved_company] = SyncIssue(
            code="LOGIN_REQUIRED",
            message=str(exc),
        )
    except Exception as exc:
        adapter_errors[resolved_company] = SyncIssue(
            code="FETCH_FAILED",
            message=f"同步失败：{exc}",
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
        adapter_errors[resolved_company] = SyncIssue(
            code="NO_ADAPTER",
            message=f"暂不支持同步：{company_name} 还没有适配器",
        )
        return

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


def _sync_status_for(session: SessionConfig | None, *, capture_backed: bool = False) -> str:
    if capture_backed or (session is not None and session.mode == "manual_query"):
        return "已同步"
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



