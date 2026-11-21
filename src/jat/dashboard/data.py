from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from openpyxl import load_workbook

from jat.company import default_catalog, normalize_company_key
from jat.company.display_name import (
    company_display_context_hash,
    opportunity_company_names,
    suggest_company_display_names,
)
from jat.progress.site_status import UI_STATUS
from jat.core.config import load_session_configs
from jat.resume.llm import load_llm_config
from jat.sync import SyncSummary, sync_workbook
from jat.sync.cancellation import SyncCancellationToken
from jat.sync.diagnostics import ISSUES as SYNC_ISSUES
from jat.jd.categories import category_payload, read_jd_categories
from jat.core.models import ExcelColumns
from jat.progress import build_default_registry
from jat.resume.job_digest import read_job_digests
from jat.storage import (
    company_uuid_for_key, database_session, export_workbook, list_applications,
    reconcile_invalid_capture_titles,
)
from jat.capture.title_validation import is_valid_job_title

def read_database_table(
    database_path: Path,
    sessions_path: Path | None = None,
    *,
    opportunity_catalog_path: Path | None = None,
    llm_config_path: Path | None = None,
) -> dict[str, object]:
    reconcile_invalid_capture_titles(database_path)
    _resolve_company_display_names(
        database_path, opportunity_catalog_path=opportunity_catalog_path, llm_config_path=llm_config_path,
    )
    all_records = list_applications(database_path)
    records = _latest_application_per_company(all_records)
    headers = ["公司", "岗位", "官网进度", "上次查询", "同步状态"]
    try:
        sessions = load_session_configs(sessions_path) if sessions_path else {}
    except (OSError, ValueError):
        sessions = {}
    catalog = default_catalog()
    rows: list[list[str]] = []
    site_urls: list[str] = []
    applied_dates: list[str] = []
    company_keys: list[str] = []
    company_uuids: list[str] = []
    row_uuids: list[str] = []
    query_enabled: list[bool] = []
    history_counts: list[int] = []
    counts: dict[str, int] = {}
    for item in all_records:
        key = str(item.get("company_uuid") or "").strip()
        if not key:
            key = normalize_company_key(str(item.get("company_key") or ""))
        key = key or f"record:{item.get('record_uuid')}"
        counts[key] = counts.get(key, 0) + 1
    for record in records:
        company_key = str(record.get("company_key") or "")
        company = str(record.get("company") or "")
        session = _session_for_company(company_key, company, sessions, catalog)
        configured = bool(
            session is not None and getattr(session, "enabled", False)
            and getattr(session, "mode", "auto") != "manual_query"
            and getattr(session, "applications", None) is not None
        )
        stored_status = str(record.get("sync_status") or "")
        if session is not None and getattr(session, "mode", "auto") == "manual_query":
            sync_status = "manual_required"
        elif configured and stored_status in {"", "not_integrated"}:
            # A newly imported session can make a formerly unavailable company queryable
            # before its first successful sync refreshes the persisted status.
            sync_status = "queryable"
        elif not configured and stored_status in {"", "queryable"}:
            sync_status = "not_integrated"
        else:
            sync_status = stored_status or "not_integrated"
        rows.append([
            company, _display_job_title(record), _display_official_progress(record.get("official_progress")),
            str(record.get("last_queried_at") or ""), UI_STATUS.get(sync_status, sync_status),
        ])
        company_keys.append(company_key)
        company_uuids.append(str(record.get("company_uuid") or ""))
        row_uuids.append(str(record.get("record_uuid") or ""))
        applied_dates.append(str(record.get("applied_at") or "NONE"))
        site_url = _session_login_url(session) or _site_url(
            company_key, str(record.get("source_system") or ""), company
        )
        site_urls.append(site_url)
        query_enabled.append(configured)
        history_key = str(record.get("company_uuid") or "") or normalize_company_key(company_key) or f"record:{record.get('record_uuid')}"
        history_counts.append(counts.get(history_key, 1))
    histories: dict[str, list[dict[str, str]]] = {}
    for item in all_records:
        key = str(item.get("company_uuid") or "").strip()
        key = key or normalize_company_key(str(item.get("company_key") or ""))
        key = key or f"record:{item.get('record_uuid')}"
        histories.setdefault(key, []).append({
            "company": str(item.get("company") or ""),
            "job_title": _display_job_title(item),
            "official_progress": _display_official_progress(item.get("official_progress")),
            "applied_at": str(item.get("applied_at") or "NONE"),
            "record_uuid": str(item.get("record_uuid") or ""),
            "company_key": str(item.get("company_key") or ""),
        })
    return {
        "exists": True, "sheet": "applications", "headers": headers, "rows": rows,
        "site_urls": site_urls, "company_keys": company_keys, "company_uuids": company_uuids, "row_uuids": row_uuids,
        "applied_dates": applied_dates,
        "query_enabled": query_enabled, "history_counts": history_counts, "histories": histories,
    }


def _display_job_title(record: dict[str, object]) -> str:
    title = str(record.get("job_title") or "")
    extra = record.get("extra_data")
    if isinstance(extra, str):
        try:
            extra = json.loads(extra)
        except (TypeError, ValueError):
            extra = {}
    evidence = extra.get("_capture_evidence") if isinstance(extra, dict) else None
    evidence = evidence if isinstance(evidence, dict) else {}
    return title if is_valid_job_title(
        title, field_path=str(evidence.get("job_title_path") or ""),
        raw_status=str(record.get("official_progress") or record.get("application_status") or ""),
    ) else "岗位名未识别"


def _resolve_company_display_names(
    database_path: Path,
    *,
    opportunity_catalog_path: Path | None,
    llm_config_path: Path | None,
) -> None:
    names = opportunity_company_names(opportunity_catalog_path)
    try:
        llm_config = load_llm_config(llm_config_path)
        model_key = f"{llm_config.base_url}/{llm_config.model}"
    except Exception:
        model_key = "unconfigured"

    from jat.storage import database_session

    pending: list[dict[str, str]] = []
    hashes: dict[str, str] = {}
    with database_session(database_path) as connection:
        companies = connection.execute(
            "SELECT company_uuid,display_name,user_display_name,display_name_context_hash "
            "FROM companies WHERE is_archived=0 ORDER BY company_uuid"
        ).fetchall()
        for row in companies:
            if row["user_display_name"]:
                continue
            source_rows = connection.execute(
                "SELECT source_system,company_key FROM applications WHERE company_uuid=? "
                "ORDER BY updated_at DESC,rowid DESC LIMIT 20", (row["company_uuid"],),
            ).fetchall()
            host = next((str(item[0] or "").strip().lower() for item in source_rows
                         if "." in str(item[0] or "") and not str(item[0] or "").startswith("legacy:")), "")
            if not host:
                host = next((str(item[1] or "").strip().lower() for item in source_rows
                             if "." in str(item[1] or "")), "")
            context_hash = company_display_context_hash(host, names, model_key)
            # Resolve system names once. A catalog/model change must not rename
            # an existing company behind the user's back; explicit user names
            # are already excluded above.
            if not host or str(row["display_name_context_hash"] or ""):
                continue
            company_uuid = str(row["company_uuid"])
            pending.append({"company_uuid": company_uuid, "host": host})
            hashes[company_uuid] = context_hash

    if not pending:
        return
    suggestions = suggest_company_display_names(pending, names, config_path=llm_config_path)
    with database_session(database_path) as connection:
        now = datetime.now().isoformat(timespec="seconds")
        for company in pending:
            company_uuid = company["company_uuid"]
            label, source = suggestions.get(company_uuid, ("", "domain"))
            if not label:
                continue
            connection.execute(
                "UPDATE companies SET display_name=?,display_name_source=?,display_name_context_hash=?,updated_at=? "
                "WHERE company_uuid=? AND user_display_name IS NULL",
                (label, source, hashes[company_uuid], now, company_uuid),
            )
            connection.execute("UPDATE applications SET company=? WHERE company_uuid=?", (label, company_uuid))


def _display_official_progress(value: object) -> str:
    text = str(value or "").strip()
    if text.upper() == "UNKNOWN" or re.fullmatch(r"\d+", text):
        return "未能解析"
    return text


def _sync_database_unlocked(
    *, database_path: Path, sessions_path: Path, captures_dir: Path,
    record_uuid: str | None = None, dry_run: bool = False,
    opportunity_catalog_path: Path | None = None, llm_config_path: Path | None = None,
    progress_callback: Callable[[int, int, str], None] | None = None,
    cancellation_token: SyncCancellationToken | None = None,
) -> SyncSummary:
    from tempfile import TemporaryDirectory
    from dataclasses import replace
    from jat.executor import operation, record_exception, record_step, stage
    from jat.executor.diagnostics.store import default_directory
    _resolve_company_display_names(
        database_path, opportunity_catalog_path=opportunity_catalog_path, llm_config_path=llm_config_path,
    )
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
                cancellation_token=cancellation_token,
            )
            workbook = load_workbook(temporary_workbook, data_only=True, read_only=True)
            sheet = workbook.active
            header = [str(cell or "").strip() for cell in next(sheet.iter_rows(values_only=True))]
            index = {name: header.index(name) for name in header if name}
            if summary.cancelled:
                workbook.close()
                return replace(
                    summary, workbook_path=database_path, diagnostics_id=run.id,
                    diagnostics_status=run.status, diagnostics_saved=run.saved,
                )
            if dry_run:
                workbook.close()
                return replace(summary, workbook_path=database_path, diagnostics_id=run.id, diagnostics_status=run.status, diagnostics_saved=run.saved)
            database_rows_written = 0
            database_row_failures = 0
            database_write_failures = 0
            site_company_uuids = {
                key: company_uuid_for_key(database_path, key)
                for key in (summary.site_statuses or {})
            }
            try:
                with stage("database_write"):
                    with database_session(database_path) as connection:
                        for values in sheet.iter_rows(min_row=2, values_only=True):
                            row_id = str(values[index["__row_uuid"]] or "")
                            if not row_id:
                                continue
                            company = str(values[index["公司"]] or "")
                            company_key = str(values[index["__company_key"]] or "") if "__company_key" in index else ""
                            title = str(values[index["岗位"]] or "") if "岗位" in index else ""
                            raw_status = values[index["官网进度"]] if "官网进度" in index else None
                            synced_at = values[index["上次同步"]] if "上次同步" in index else None
                            status = values[index["同步状态"]] if "同步状态" in index else None
                            try:
                                connection.execute("SAVEPOINT jat_record_write")
                                cursor = connection.execute(
                                    "UPDATE applications SET company=?,job_title=?,official_progress=COALESCE(?,official_progress),last_queried_at=COALESCE(?,last_queried_at),sync_status=COALESCE(?,sync_status),updated_at=datetime('now') WHERE record_uuid=?",
                                    (company, title, raw_status, synced_at, status, row_id),
                                )
                                if cursor.rowcount != 1:
                                    raise ValueError("投递记录在同步期间已不存在")
                                company_row = connection.execute(
                                    "SELECT company_uuid FROM applications WHERE record_uuid=?", (row_id,),
                                ).fetchone()
                                if company_row and company_row[0]:
                                    connection.execute(
                                        "UPDATE companies SET display_name=CASE WHEN user_display_name IS NOT NULL THEN user_display_name ELSE ? END,updated_at=datetime('now') WHERE company_uuid=?",
                                        (company, company_row[0]),
                                    )
                                    company_display = connection.execute(
                                        "SELECT display_name FROM companies WHERE company_uuid=?", (company_row[0],),
                                    ).fetchone()
                                    connection.execute(
                                        "UPDATE applications SET company=? WHERE company_uuid=?",
                                        (str(company_display[0]) if company_display else company, company_row[0]),
                                    )
                                database_rows_written += cursor.rowcount
                                connection.execute("RELEASE SAVEPOINT jat_record_write")
                            except Exception as exc:
                                database_row_failures += 1
                                database_write_failures += 1
                                try:
                                    connection.execute("ROLLBACK TO SAVEPOINT jat_record_write")
                                except Exception:
                                    pass
                                try:
                                    connection.execute("RELEASE SAVEPOINT jat_record_write")
                                except Exception:
                                    pass
                                record_exception(
                                    exc, issue=SYNC_ISSUES["WRITE_FAILED"],
                                    company=company_key, record_uuid=row_id,
                                )
                                run.failed += 1
                        for key, site in (summary.site_statuses or {}).items():
                            try:
                                connection.execute("SAVEPOINT jat_site_status_write")
                                cursor = connection.execute(
                                    "UPDATE applications SET sync_status=?,last_queried_at=COALESCE(?,last_queried_at),updated_at=datetime('now') WHERE company_uuid=?",
                                    (site.get("status"), site.get("queried_at") or None, site_company_uuids[key]),
                                )
                                if cursor.rowcount == 0:
                                    raise ValueError("没有找到可更新的公司记录")
                                database_rows_written += cursor.rowcount
                                connection.execute("RELEASE SAVEPOINT jat_site_status_write")
                            except Exception as exc:
                                database_write_failures += 1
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
    return replace(
        summary, workbook_path=database_path,
        rows_updated=max(summary.rows_updated - database_row_failures, 0),
        database_write_failures=summary.database_write_failures + database_write_failures,
        diagnostics_id=run.id, diagnostics_status=run.status, diagnostics_saved=run.saved,
    )


def sync_database(
    *, database_path: Path, sessions_path: Path, captures_dir: Path,
    record_uuid: str | None = None, dry_run: bool = False,
    opportunity_catalog_path: Path | None = None, llm_config_path: Path | None = None,
    progress_callback: Callable[[int, int, str], None] | None = None,
    cancellation_token: SyncCancellationToken | None = None,
) -> SyncSummary:
    """Run every dashboard/CLI sync through one cross-process business lock."""
    from jat.sync.locking import sync_execution_lock

    resolved_database = database_path.resolve()
    lock_path = resolved_database.with_name(resolved_database.name + ".sync.lock")
    with sync_execution_lock(lock_path, wait=False):
        return _sync_database_unlocked(
            database_path=database_path,
            sessions_path=sessions_path,
            captures_dir=captures_dir,
            record_uuid=record_uuid,
            dry_run=dry_run,
            opportunity_catalog_path=opportunity_catalog_path,
            llm_config_path=llm_config_path,
            progress_callback=progress_callback,
            cancellation_token=cancellation_token,
        )


def update_database_company_label(
    database_path: Path, row_index: int, company_label: str, record_uuid: str | None = None,
) -> None:
    label = company_label.strip()
    if not label:
        raise ValueError("公司不能为空")
    records = list_applications(database_path) if not record_uuid else []
    if not record_uuid and (row_index < 0 or row_index >= len(records)):
        raise ValueError("行号无效")
    with database_session(database_path) as connection:
        if record_uuid:
            record = connection.execute("SELECT company_uuid FROM applications WHERE record_uuid=?", (record_uuid,)).fetchone()
            if record is None:
                raise ValueError("投递记录已不存在")
            company_uuid = str(record["company_uuid"] or "")
        else:
            company_uuid = str(records[row_index].get("company_uuid") or "")
        if not company_uuid:
            raise ValueError("公司身份尚未完成映射，请刷新后重试")
        now = datetime.now().isoformat(timespec="seconds")
        connection.execute(
            "UPDATE companies SET display_name=?,user_display_name=?,display_name_source='user',display_name_context_hash=NULL,updated_at=? WHERE company_uuid=?",
            (label, label, now, company_uuid),
        )
        connection.execute("UPDATE applications SET company=?,updated_at=? WHERE company_uuid=?", (label, now, company_uuid))


def _latest_application_per_company(records: list[dict[str, object]]) -> list[dict[str, object]]:
    """Show only the newest application record for each canonical company UUID."""
    latest: dict[str, tuple[float, int, dict[str, object]]] = {}
    for index, record in enumerate(records):
        company_key = str(record.get("company_uuid") or "").strip()
        if not company_key:
            raw_key = normalize_company_key(str(record.get("company_key") or ""))
            company_key = raw_key or f"record:{record.get('record_uuid') or index}"
        extra = record.get("extra_data")
        if isinstance(extra, str):
            try:
                extra = json.loads(extra)
            except (TypeError, ValueError):
                extra = {}
        applied_at = extra.get("applied_at") if isinstance(extra, dict) else None
        timestamp = _record_timestamp(applied_at)
        if timestamp is None:
            timestamp = _record_timestamp(record.get("created_at"))
        if timestamp is None:
            timestamp = _record_timestamp(record.get("updated_at"))
        rank = (timestamp if timestamp is not None else float("-inf"), index, record)
        if company_key not in latest or rank[:2] > latest[company_key][:2]:
            latest[company_key] = rank
    selected_ids = {id(item[2]) for item in latest.values()}
    selected = [record for record in records if id(record) in selected_ids]
    return sorted(
        selected,
        key=lambda record: (
            str(record.get("company_created_at") or record.get("created_at") or ""),
            str(record.get("company_uuid") or record.get("company_key") or ""),
        ),
    )


def _record_timestamp(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        numeric = float(value)
        return numeric / 1000 if numeric > 10_000_000_000 else numeric
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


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
    failures = summary.failure_details or []
    failed_companies = {str(item.get("company") or "") for item in failures if item.get("company")}
    user_failures = [
        {
            "company": str(item.get("company") or "未识别公司"),
            "card_status": UI_STATUS.get(str(item.get("status") or ""), str(item.get("status") or "")),
            "user_reason": str(item.get("user_reason") or "暂时无法查询官网进度"),
            "user_suggestion": str(item.get("user_suggestion") or "稍后重试；如果继续失败，请查看本地诊断日志。"),
        }
        for item in failures
    ]
    return {
        "database_path": str(summary.workbook_path),
        "sheet_name": summary.sheet_name,
        "rows_seen": summary.rows_seen,
        "rows_updated": summary.rows_updated,
        "database_write_failures": summary.database_write_failures,
        "dry_run": summary.dry_run,
        "diagnostics_id": summary.diagnostics_id,
        "diagnostics_saved": summary.diagnostics_saved,
        "result_status": summary.diagnostics_status or "success",
        "messages": [],
        "total_companies": len(summary.site_statuses or {}),
        "failed_companies": max(len(failed_companies), 1 if summary.database_write_failures else 0),
        "failure_details": user_failures,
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


def _session_login_url(session: object | None) -> str:
    """Return a safe browser destination, preferring the captured personal page."""
    if session is None:
        return ""
    endpoint = getattr(session, "applications", None)
    source_url = str(getattr(endpoint, "source_url", "") or "")
    base_url = str(getattr(session, "base_url", "") or "")
    for candidate in (source_url, base_url):
        parsed = urlparse(candidate)
        if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password:
            # Do not send API query parameters or fragments into a user-visible tab.
            return parsed._replace(query="", fragment="").geturl() if candidate == source_url else f"{parsed.scheme}://{parsed.netloc}/"
    return ""


def _cell_value(value: object) -> str:
    if value is None:
        return ""
    return str(value)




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





