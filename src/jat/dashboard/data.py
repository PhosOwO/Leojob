from __future__ import annotations

import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from openpyxl import load_workbook

from jat.capture.rules import load_builtin_rules
from jat.company import default_catalog, normalize_company_key
from jat.progress import build_default_registry
from jat.progress.site_status import UI_STATUS, read_site_statuses, write_site_statuses
from jat.core.config import load_session_configs
from jat.sync import SyncSummary, sync_workbook
from jat.jd.categories import category_payload, read_jd_categories
from jat.core.models import ExcelColumns
from jat.resume.job_digest import read_job_digests
from jat.executor import operation, record_exception, stage
from jat.executor.diagnostics.store import default_directory
from jat.capture.diagnostics import display_status
from jat.sync.diagnostics import ISSUES as SYNC_ISSUES

DEFAULT_HEADERS = ["公司", "岗位", "官网进度", "上次查询", "同步状态"]
INTERNAL_HEADERS = {"__row_uuid", "__capture_uuid", "__company_key", "__capture_host"}


def run_sync(
    *,
    excel_path: Path,
    sheet_name: str | None,
    sessions_path: Path,
    captures_dir: Path,
    columns: ExcelColumns,
    record_uuid: str | None = None,
) -> SyncSummary:
    from dataclasses import replace

    with operation(feature="sync", name="official_sync", directory=default_directory(captures_dir.parent)) as run:
        with stage("query_configuration"):
            sessions = load_session_configs(sessions_path)
        summary = sync_workbook(
            excel_path, sheet_name=sheet_name, registry=build_default_registry(),
            sessions=sessions, columns=columns, captures_dir=captures_dir, active_query=True,
            record_uuid=record_uuid,
        )
        run.completed = summary.rows_updated
        if summary.site_statuses:
            try:
                with stage("site_status_write"):
                    write_site_statuses(_site_status_path(excel_path), summary.site_statuses, run.id)
            except Exception as exc:
                record_exception(exc, issue=SYNC_ISSUES["SITE_STATUS_WRITE_FAILED"])
    return replace(summary, diagnostics_id=run.id, diagnostics_status=run.status, diagnostics_saved=run.saved)


def read_table(
    excel_path: Path,
    sheet_name: str | None,
    sessions_path: Path | None = None,
) -> dict[str, object]:
    if not excel_path.exists():
        return {"exists": False, "sheet": sheet_name or "", "headers": DEFAULT_HEADERS, "rows": []}

    workbook = load_workbook(excel_path, data_only=True)
    sheet = workbook[sheet_name] if sheet_name else workbook.active

    all_headers = [_cell_value(cell.value).strip() for cell in sheet[1]]
    visible_indexes = [index for index, header in enumerate(all_headers) if not _is_internal_header(header)]
    headers = [all_headers[index] for index in visible_indexes]
    headers = ["上次查询" if header == "上次同步" else header for header in headers]
    company_key_column = all_headers.index("__company_key") if "__company_key" in all_headers else None
    capture_host_column = all_headers.index("__capture_host") if "__capture_host" in all_headers else None
    row_uuid_column = all_headers.index("__row_uuid") if "__row_uuid" in all_headers else None
    rows: list[list[str]] = []
    site_urls: list[str] = []
    company_keys: list[str] = []
    row_uuids: list[str] = []
    query_enabled: list[bool] = []
    try:
        sessions = load_session_configs(sessions_path) if sessions_path else {}
    except (OSError, ValueError):
        sessions = {}
    catalog = default_catalog()
    site_statuses = read_site_statuses(_site_status_path(excel_path))
    for row in sheet.iter_rows(min_row=2, values_only=True):
        values = [_cell_value(row[index] if index < len(row) else "") for index in visible_indexes]
        if any(values):
            _normalize_status_values(headers, values)
            company_key = _cell_value(row[company_key_column]).strip() if company_key_column is not None and company_key_column < len(row) else ""
            _apply_site_status(headers, values, site_statuses, company_key=company_key)
            rows.append(values)
            capture_host = _cell_value(row[capture_host_column]).strip() if capture_host_column is not None and capture_host_column < len(row) else ""
            company_label = values[headers.index("公司")] if "公司" in headers else ""
            site_urls.append(_site_url(company_key, capture_host, company_label))
            resolved_key = company_key or _resolve_company_key(company_label) or ""
            company_keys.append(resolved_key)
            row_uuids.append(_cell_value(row[row_uuid_column]).strip() if row_uuid_column is not None and row_uuid_column < len(row) else "")
            query_enabled.append(_company_query_enabled(resolved_key, sessions, catalog))

    return {
        "exists": True,
        "sheet": sheet.title,
        "headers": headers,
        "rows": rows,
        "site_urls": site_urls,
        "company_keys": company_keys,
        "row_uuids": row_uuids,
        "query_enabled": query_enabled,
    }


def _company_query_enabled(company_key: str, sessions: dict[str, object], catalog: object) -> bool:
    if not company_key:
        return False
    session = sessions.get(company_key)
    if session is None:
        rule = getattr(catalog, "companies_by_key", {}).get(company_key)
        domains = [domain.removeprefix("*.") for domain in getattr(rule, "domains", ())]
        for candidate in sessions.values():
            hosts = [urlparse(str(getattr(candidate, "base_url", "") or "")).hostname or ""]
            label = str(getattr(candidate, "company_label", "") or "")
            if "." in label:
                hosts.append(label)
            if any(
                host == domain or host.endswith(f".{domain}")
                for host in hosts if host
                for domain in domains
            ):
                session = candidate
                break
    return bool(
        session is not None
        and getattr(session, "enabled", False)
        and getattr(session, "applications", None) is not None
    )


def update_company_label(
    *,
    excel_path: Path,
    sheet_name: str | None,
    row_index: int,
    company_label: str,
    columns: ExcelColumns,
) -> None:
    label = company_label.strip()
    if not label:
        raise ValueError("公司不能为空")
    if row_index < 0:
        raise ValueError("行号无效")
    if not excel_path.exists():
        raise ValueError("进度表不存在")

    workbook = load_workbook(excel_path)
    sheet = workbook[sheet_name] if sheet_name else workbook.active
    headers = [_cell_value(cell.value).strip() for cell in sheet[1]]
    try:
        company_col = headers.index(columns.company) + 1
    except ValueError as exc:
        raise ValueError(f"进度表缺少列：{columns.company}") from exc

    visible_index = -1
    for row_number in range(2, sheet.max_row + 1):
        values = [_cell_value(sheet.cell(row=row_number, column=col).value) for col in range(1, len(headers) + 1)]
        if not any(values):
            continue
        visible_index += 1
        if visible_index == row_index:
            old_label = _cell_value(sheet.cell(row=row_number, column=company_col).value)
            company_key_col = headers.index("__company_key") + 1 if "__company_key" in headers else None
            resolved_company = _resolve_company_key(old_label)
            if company_key_col is None and resolved_company:
                company_key_col = len(headers) + 1
                sheet.cell(row=1, column=company_key_col).value = "__company_key"
            if company_key_col is not None:
                if not _cell_value(sheet.cell(row=row_number, column=company_key_col).value).strip() and resolved_company:
                    sheet.cell(row=row_number, column=company_key_col).value = resolved_company
                sheet.column_dimensions[sheet.cell(row=1, column=company_key_col).column_letter].hidden = True
            sheet.cell(row=row_number, column=company_col).value = label
            workbook.save(excel_path)
            return

    raise ValueError("行号无效")


def read_jd_matches(path: Path) -> dict[str, object]:
    if not path.exists():
        return {"exists": False, "matches": []}

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return {"exists": True, "matches": []}

    matches = [item for item in data if isinstance(item, dict)]
    return {"exists": True, "matches": matches}


def read_opportunities(path: Path | None, sheet_name: str | None) -> dict[str, object]:
    if path is None:
        return {
            "configured": False,
            "exists": False,
            "sheet": sheet_name or "",
            "rows": [],
            "industry_counts": [],
        }
    if not path.exists():
        return {
            "configured": True,
            "exists": False,
            "sheet": sheet_name or "",
            "rows": [],
            "industry_counts": [],
        }

    workbook = load_workbook(path, data_only=True, read_only=True)
    sheet = workbook[sheet_name] if sheet_name else workbook.active
    header_row_index, headers = _find_opportunity_headers(sheet)
    if header_row_index is None:
        return {
            "configured": True,
            "exists": True,
            "sheet": sheet.title,
            "rows": [],
            "industry_counts": [],
        }

    column_map = _opportunity_column_map(headers)
    rows: list[dict[str, object]] = []
    industry_counter: Counter[str] = Counter()
    for row in sheet.iter_rows(min_row=header_row_index + 1, values_only=True):
        values = list(row)
        company = _value_by_column(values, column_map.get("company"))
        jobs = _value_by_column(values, column_map.get("jobs"))
        apply_url = _value_by_column(values, column_map.get("apply_url"))
        if not company or not apply_url:
            continue

        industries = _split_industries(_value_by_column(values, column_map.get("industry")))
        for industry in industries:
            industry_counter[industry] += 1
        rows.append(
            {
                "company": company,
                "open_date": _value_by_column(values, column_map.get("open_date")),
                "industries": industries,
                "batch_type": _value_by_column(values, column_map.get("batch_type")),
                "jobs": jobs,
                "location": _value_by_column(values, column_map.get("location")),
                "apply_url": apply_url,
            }
        )

    industry_counts = [
        {"industry": industry, "count": count}
        for industry, count in sorted(industry_counter.items(), key=lambda item: (-item[1], item[0]))
    ]
    return {
        "configured": True,
        "exists": True,
        "sheet": sheet.title,
        "rows": rows,
        "industry_counts": industry_counts,
    }


def read_categories(jd_matches_path: Path, jd_categories_path: Path) -> list[dict[str, object]]:
    jobs = read_job_digests(jd_matches_path)
    categories = read_jd_categories(jd_categories_path)
    return [category_payload(category, jobs) for category in categories]


def summary_to_payload(summary: SyncSummary) -> dict[str, object]:
    return {
        "workbook_path": str(summary.workbook_path),
        "sheet_name": summary.sheet_name,
        "rows_seen": summary.rows_seen,
        "rows_updated": summary.rows_updated,
        "dry_run": summary.dry_run,
        "diagnostics_id": summary.diagnostics_id,
        "diagnostics_saved": summary.diagnostics_saved,
    }


def _site_status_path(excel_path: Path) -> Path:
    return excel_path.with_suffix(".site_status.json")


def _site_url(company_key: str, capture_host: str, company_label: str) -> str:
    host = capture_host.strip().lower()
    if not re.fullmatch(r"[a-z0-9.-]+", host) or ".." in host or host.startswith(".") or host.endswith("."):
        host = ""
    catalog = default_catalog()
    key = company_key or catalog.resolve_company_key(company_label)
    rule = catalog.companies_by_key.get(key or "")
    if host and rule:
        host_company = catalog.company_for_host(host)
        # Captured API traffic may use a shared ATS or service domain. Open the
        # selected company's recruitment page in that case, not the API hostname.
        if host_company is None or host_company.key != key:
            host = ""
    if not host:
        host = next((domain for domain in rule.domains if not domain.startswith("*.")), "") if rule else ""
    return f"https://{host}/" if host else ""


def _apply_site_status(
    headers: list[str],
    values: list[str],
    site_statuses: dict[str, dict[str, str]],
    *,
    company_key: str = "",
) -> None:
    try:
        company_index = headers.index("公司")
        status_index = headers.index("同步状态")
        last_query_index = headers.index("上次查询")
    except ValueError:
        return
    if max(company_index, status_index, last_query_index) >= len(values):
        return
    company = company_key or _resolve_company_key(values[company_index])
    status = site_statuses.get(company or "")
    status_key = status["status"] if status else "not_integrated"
    if status_key == "reauth_required":
        status_key = "query_failed"
    values[status_index] = UI_STATUS[status_key]
    values[last_query_index] = status.get("queried_at", "") if status else ""


def _cell_value(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _is_internal_header(header: str) -> bool:
    return header in INTERNAL_HEADERS or header.startswith("__")


def _normalize_status_values(headers: list[str], values: list[str]) -> None:
    try:
        company_index = headers.index("公司")
        status_index = headers.index("官网进度")
    except ValueError:
        return
    if company_index >= len(values) or status_index >= len(values):
        return

    company = _resolve_company_key(values[company_index])
    status_maps = _builtin_status_maps()
    mapped = status_maps.get(company or "", {}).get(values[status_index])
    if mapped:
        values[status_index] = mapped
    if values[status_index]:
        values[status_index] = display_status(values[status_index])


def _resolve_company_key(value: str) -> str | None:
    catalog = default_catalog()
    resolved = catalog.resolve_company_key(value)
    if resolved:
        return resolved

    normalized = normalize_company_key(value)
    if normalized:
        for company_key in _builtin_status_maps():
            if normalized == normalize_company_key(company_key):
                return company_key

    host = value.strip().lower()
    if host:
        rule = catalog.company_for_host(host)
        if rule is not None:
            return rule.key
    return None


@lru_cache(maxsize=1)
def _builtin_status_maps() -> dict[str, dict[str, str]]:
    return {rule.company: dict(rule.status_map or {}) for rule in load_builtin_rules() if rule.status_map}


def _find_opportunity_headers(sheet: object) -> tuple[int | None, list[str]]:
    for row_index, row in enumerate(sheet.iter_rows(min_row=1, max_row=10, values_only=True), start=1):
        headers = [_cell_value(value).strip() for value in row]
        joined = "\t".join(headers)
        if "公司名称" in joined and "投递链接" in joined:
            return row_index, headers
    return None, []


def _opportunity_column_map(headers: list[str]) -> dict[str, int]:
    return {
        "company": _find_header_index(headers, ["公司名称", "公司"]),
        "open_date": _find_header_index(headers, ["开启时间"]),
        "industry": _find_header_index(headers, ["所在行业", "行业"]),
        "batch_type": _find_header_index(headers, ["类型"]),
        "jobs": _find_header_index(headers, ["招聘岗位", "岗位"]),
        "location": _find_header_index(headers, ["工作地点"]),
        "apply_url": _find_header_index(headers, ["投递链接", "链接"]),
    }


def _find_header_index(headers: list[str], candidates: list[str]) -> int | None:
    for candidate in candidates:
        for index, header in enumerate(headers):
            if candidate in header:
                return index
    return None


def _value_by_column(values: list[object], index: int | None) -> str:
    if index is None or index >= len(values):
        return ""
    return _cell_value(values[index]).strip()


def _split_industries(value: str) -> list[str]:
    industries = [item.strip() for item in re.split(r"[,，、/]", value) if item.strip()]
    return industries or ["未分类"]





