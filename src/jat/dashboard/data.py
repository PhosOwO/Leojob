from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from openpyxl import load_workbook

from jat.company import default_catalog, normalize_company_key
from jat.progress.site_status import UI_STATUS
from jat.core.config import load_session_configs
from jat.sync import SyncSummary, sync_workbook
from jat.jd.categories import category_payload, read_jd_categories
from jat.core.models import ExcelColumns
from jat.progress import build_default_registry
from jat.resume.job_digest import read_job_digests
from jat.storage import database_session, export_workbook, list_applications

def read_database_table(database_path: Path, sessions_path: Path | None = None) -> dict[str, object]:
    records = list_applications(database_path)
    headers = ["公司", "岗位", "官网进度", "上次查询", "同步状态"]
    try:
        sessions = load_session_configs(sessions_path) if sessions_path else {}
    except (OSError, ValueError):
        sessions = {}
    catalog = default_catalog()
    rows: list[list[str]] = []
    site_urls: list[str] = []
    company_keys: list[str] = []
    row_uuids: list[str] = []
    query_enabled: list[bool] = []
    for record in records:
        company_key = str(record.get("company_key") or "")
        company = str(record.get("company") or "")
        session = _session_for_company(company_key, company, sessions, catalog)
        sync_status = "manual_required" if session is not None and getattr(session, "mode", "auto") == "manual_query" else str(record.get("sync_status") or "not_integrated")
        rows.append([
            company, str(record.get("job_title") or ""), str(record.get("official_progress") or ""),
            str(record.get("last_queried_at") or ""), UI_STATUS.get(sync_status, sync_status),
        ])
        company_keys.append(company_key)
        row_uuids.append(str(record.get("record_uuid") or ""))
        site_urls.append(_site_url(company_key, "", company))
        query_enabled.append(bool(
            session is not None and getattr(session, "enabled", False)
            and getattr(session, "mode", "auto") != "manual_query"
            and getattr(session, "applications", None) is not None
        ))
    return {
        "exists": True, "sheet": "applications", "headers": headers, "rows": rows,
        "site_urls": site_urls, "company_keys": company_keys, "row_uuids": row_uuids,
        "query_enabled": query_enabled,
    }


def sync_database(
    *, database_path: Path, sessions_path: Path, captures_dir: Path,
    record_uuid: str | None = None, dry_run: bool = False,
    progress_callback: Callable[[int, int, str], None] | None = None,
) -> SyncSummary:
    from tempfile import TemporaryDirectory
    from dataclasses import replace
    from jat.executor import operation, record_exception, record_step, stage
    from jat.executor.diagnostics.store import default_directory
    with operation(feature="sync", name="official_sync", directory=default_directory(captures_dir.parent)) as run:
        with TemporaryDirectory(prefix="jat-db-sync-") as temp:
            temporary_workbook = Path(temp) / "applications.xlsx"
            export_workbook(database_path, temporary_workbook)
            with stage("query_configuration"):
                sessions = load_session_configs(sessions_path)
            summary = sync_workbook(
                temporary_workbook, sheet_name=None, registry=build_default_registry(),
                sessions=sessions, columns=ExcelColumns(), captures_dir=captures_dir,
                active_query=True, record_uuid=record_uuid, dry_run=dry_run,
                progress_callback=progress_callback,
            )
            workbook = load_workbook(temporary_workbook, data_only=True, read_only=True)
            sheet = workbook.active
            header = [str(cell or "").strip() for cell in next(sheet.iter_rows(values_only=True))]
            index = {name: header.index(name) for name in header if name}
            if dry_run:
                workbook.close()
                return replace(summary, workbook_path=database_path, diagnostics_id=run.id, diagnostics_status=run.status, diagnostics_saved=run.saved)
            database_rows_written = 0
            try:
                with stage("database_write"):
                    with database_session(database_path) as connection:
                        for values in sheet.iter_rows(min_row=2, values_only=True):
                            row_id = str(values[index["__row_uuid"]] or "")
                            if not row_id:
                                continue
                            company_key = str(values[index["__company_key"]] or "")
                            company = str(values[index["公司"]] or "")
                            title = str(values[index["岗位"]] or "") if "岗位" in index else ""
                            raw_status = values[index["官网进度"]] if "官网进度" in index else None
                            synced_at = values[index["上次同步"]] if "上次同步" in index else None
                            status = values[index["同步状态"]] if "同步状态" in index else None
                            try:
                                connection.execute("SAVEPOINT jat_record_write")
                                cursor = connection.execute(
                                    "UPDATE applications SET company_key=?,company=?,job_title=?,official_progress=COALESCE(?,official_progress),last_queried_at=COALESCE(?,last_queried_at),sync_status=COALESCE(?,sync_status),updated_at=datetime('now') WHERE record_uuid=?",
                                    (company_key, company, title, raw_status, synced_at, status, row_id),
                                )
                                if cursor.rowcount != 1:
                                    raise ValueError("投递记录在同步期间已不存在")
                                database_rows_written += cursor.rowcount
                                connection.execute("RELEASE SAVEPOINT jat_record_write")
                            except Exception as exc:
                                connection.execute("ROLLBACK TO SAVEPOINT jat_record_write")
                                connection.execute("RELEASE SAVEPOINT jat_record_write")
                                record_exception(exc, issue=SYNC_ISSUES["WRITE_FAILED"], company=company_key, record_uuid=row_id)
                                run.failed += 1
                        for key, site in (summary.site_statuses or {}).items():
                            try:
                                connection.execute("SAVEPOINT jat_site_status_write")
                                cursor = connection.execute(
                                    "UPDATE applications SET sync_status=?,last_queried_at=COALESCE(?,last_queried_at),updated_at=datetime('now') WHERE company_key=?",
                                    (site.get("status"), site.get("queried_at") or None, key),
                                )
                                if cursor.rowcount == 0:
                                    raise ValueError("没有找到可更新的公司记录")
                                database_rows_written += cursor.rowcount
                                connection.execute("RELEASE SAVEPOINT jat_site_status_write")
                            except Exception as exc:
                                connection.execute("ROLLBACK TO SAVEPOINT jat_site_status_write")
                                connection.execute("RELEASE SAVEPOINT jat_site_status_write")
                                record_exception(exc, issue=SYNC_ISSUES["SITE_STATUS_WRITE_FAILED"], company=key)
                                run.failed += 1
                        record_step("SQLite 更新完成", evidence={"rows_updated": summary.rows_updated})
            except BaseException:
                workbook.close()
                raise
            workbook.close()
        run.completed = database_rows_written
    return replace(summary, workbook_path=database_path, diagnostics_id=run.id, diagnostics_status=run.status, diagnostics_saved=run.saved)


def update_database_company_label(database_path: Path, row_index: int, company_label: str) -> None:
    label = company_label.strip()
    if not label:
        raise ValueError("公司不能为空")
    records = list_applications(database_path)
    if row_index < 0 or row_index >= len(records):
        raise ValueError("行号无效")
    key = _resolve_company_key(label) or label.lower()
    with database_session(database_path) as connection:
        connection.execute("UPDATE applications SET company=?,company_key=?,updated_at=datetime('now') WHERE record_uuid=?", (label, key, records[row_index]["record_uuid"]))


def _session_for_company(company_key: str, company_label: str, sessions: dict[str, object], catalog: object) -> object | None:
    if not company_key:
        return None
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
    return session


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
        "database_path": str(summary.workbook_path),
        "sheet_name": summary.sheet_name,
        "rows_seen": summary.rows_seen,
        "rows_updated": summary.rows_updated,
        "dry_run": summary.dry_run,
        "diagnostics_id": summary.diagnostics_id,
        "diagnostics_saved": summary.diagnostics_saved,
        "result_status": summary.diagnostics_status or "success",
        "messages": summary.messages,
        "failure_details": summary.failure_details or [],
    }


def _site_url(company_key: str, capture_host: str, company_label: str) -> str:
    key = company_key or default_catalog().resolve_company_key(company_label)
    if key == "dji":
        return "https://apply.careers.dji.com/candidate/applications/deliver-query/dji"
    if key == "xiaomi-jobs-f-mioffice-cn":
        return "https://xiaomi.jobs.f.mioffice.cn/index/position/application"
    host = capture_host.strip().lower()
    if not re.fullmatch(r"[a-z0-9.-]+", host) or ".." in host or host.startswith(".") or host.endswith("."):
        host = ""
    catalog = default_catalog()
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


def _cell_value(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _resolve_company_key(value: str) -> str | None:
    catalog = default_catalog()
    resolved = catalog.resolve_company_key(value)
    if resolved:
        return resolved

    host = value.strip().lower()
    if host:
        rule = catalog.company_for_host(host)
        if rule is not None:
            return rule.key
    return None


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





