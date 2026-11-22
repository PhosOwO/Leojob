from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from jat.dashboard import data as dashboard_data
from jat.dashboard.page import html_page
from jat.core.models import RawApplication
from jat.storage import company_uuid_for_key, connect_database, database_session, list_applications, upsert_capture_applications
from jat.sync.core import SyncSummary, _query_status_for_issue
from jat.sync import records as sync_records_module
from jat.sync import core as sync_workbook_module
from jat.sync import SyncRecord, sync_records
from jat.sync.records import records_from_database
from jat.progress import build_default_registry
from jat.core.models import ApplicationEndpointConfig, SessionConfig
from jat.progress.site_status import UI_STATUS


def test_sync_records_matches_each_company_result_by_source_application_id(monkeypatch) -> None:
    sessions = {
        "kuaishou": SessionConfig(
            company="kuaishou", enabled=True, base_url="https://jobs.example.test", headers={},
            company_label="快手", applications=ApplicationEndpointConfig(method="GET", url="/applications"),
        ),
    }
    applications = [
        RawApplication("kuaishou", "AI应用服务端开发工程师", "HR初筛", source_id="apply-1"),
        RawApplication("kuaishou", "AI应用开发工程师", "用人部门筛选", source_id="apply-2"),
    ]
    monkeypatch.setattr(sync_workbook_module, "_fetch_company_applications", lambda *_args, **_kwargs: applications)
    records = [
        SyncRecord(record_uuid=f"row-{n}", company="快手", job_title="AI全栈开发工程师",
                   official_progress="旧状态", sync_status="queryable", company_key="kuaishou",
                   source_application_id=f"apply-{n}")
        for n in (1, 2)
    ]

    summary, updated = sync_records(
        records, registry=build_default_registry(), sessions=sessions, active_query=True,
    )

    assert summary.rows_updated == 2
    assert [(row.record_uuid, row.job_title, row.official_progress) for row in updated] == [
        ("row-1", "AI应用服务端开发工程师", "HR初筛"),
        ("row-2", "AI应用开发工程师", "用人部门筛选"),
    ]


def test_database_rows_map_to_explicit_sync_record_fields() -> None:
    record = records_from_database([{
        "record_uuid": "row-1", "company": "快手", "job_title": "工程师",
        "application_status": "已投递", "official_progress": "HR初筛",
        "sync_status": "已同步", "last_queried_at": "2026-11-22 10:00:00",
        "company_key": "kuaishou", "source_application_id": "apply-1",
        "extra_data": '{"capture_uuid":"capture-1","capture_host":"jobs.example.test"}',
    }])[0]

    assert record == SyncRecord(
        record_uuid="row-1", company="快手", job_title="工程师",
        application_status="已投递", official_progress="HR初筛", sync_status="已同步",
        last_queried_at="2026-11-22 10:00:00", company_key="kuaishou",
        capture_uuid="capture-1", capture_host="jobs.example.test",
        source_application_id="apply-1",
    )


def test_query_failure_state_distinguishes_auth_from_unrecognized_responses() -> None:
    assert _query_status_for_issue("progress.AUTH_REJECTED") == "auth_failed"
    assert _query_status_for_issue("progress.SESSION_MISSING") == "auth_failed"
    assert _query_status_for_issue("capture.RESPONSE_NOT_JSON") == "manual_required"
    assert _query_status_for_issue("capture.ITEMS_PATH_MISMATCH") == "manual_required"
    assert _query_status_for_issue("progress.METHOD_NOT_ALLOWED") == "manual_required"
    assert _query_status_for_issue("progress.CONNECTION_FAILED") == "unavailable"
    assert UI_STATUS["auth_failed"] == "认证失败"
    assert UI_STATUS["manual_required"] == "需手动更新"
    assert UI_STATUS["unavailable"] == "暂不可查询"


def test_manual_refresh_state_offers_browser_capture_in_dashboard() -> None:
    page = html_page()
    assert 'syncState === "认证失败" || syncState === "需手动更新" || !queryEnabled' in page
    assert 'const isNotIntegrated = syncState === "未接入"' in page
    assert "const integrationSiteUrl = siteUrl || companyWebsiteFromLabel(companyLabel)" in page
    assert "function companyWebsiteFromLabel(companyLabel)" in page
    assert 'login.textContent = "接入"' in page
    assert 'login.className = "integrate-company"' in page
    assert 'integrateSavedCapture(companyKey, companyLabel, login)' in page
    assert 'startLoginCapture(integrationSiteUrl, companyKey, login)' in page
    assert 'tableIntegrate: "/api/table/integrate"' in page
    assert ".row-actions button.integrate-company" in page
    assert '重新捕获当前官网响应并更新' in page


def test_unregistered_captured_company_has_site_url_for_integration_action(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    upsert_capture_applications(
        database,
        [RawApplication(company="campus-talent-alibaba-com", job_title="synthetic role", raw_status="官网查看",
                        source_id="synthetic-application-id")],
        company_label="Alibaba", capture_uuid="synthetic-capture", capture_host="campus-talent.alibaba.com",
    )

    table = dashboard_data.read_database_table(database, tmp_path / "sessions.toml")

    assert table["rows"][0][4] == "未接入"
    assert table["query_enabled"] == [False]
    assert table["site_urls"] == ["https://campus-talent.alibaba.com/"]


def test_dashboard_refreshes_progress_after_returning_to_tab() -> None:
    page = html_page()
    assert 'else if (activeDashboardTab === "progress")' in page
    assert 'loadProgressTable().catch(error => setStatus(error.message || "投递进度刷新失败"' in page


def test_sync_database_records_original_row_write_error_and_continues(tmp_path: Path, monkeypatch) -> None:
    database_path = tmp_path / "applications.sqlite"
    connection = connect_database(database_path)
    try:
        for record_id, key, label, title in (
            ("row-fails", "stable-co-key", "展示名称甲", "岗位甲"),
            ("row-succeeds", "other-key", "展示名称乙", "岗位乙"),
        ):
            connection.execute(
                "INSERT INTO applications(record_uuid,company_key,company,job_title,application_status,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (record_id, key, label, title, "已投", "2026-01-01", "2026-01-01"),
            )
        connection.commit()
    finally:
        connection.close()

    # Run schema backfills before installing the row-write failure trigger.
    connection = connect_database(database_path)
    try:
        connection.execute(
            "CREATE TRIGGER fail_first_dashboard_update BEFORE UPDATE ON applications "
            "WHEN OLD.record_uuid='row-fails' BEGIN SELECT RAISE(ABORT, 'simulated sqlite write failure'); END"
        )
        connection.commit()
    finally:
        connection.close()

    def fake_sync_records(records, **_kwargs):
        records[0].company = "更新后展示甲"
        records[0].job_title = "更新后岗位甲"
        records[0].official_progress = "新进度甲"
        records[0].sync_status = "已同步"
        records[1].company = "更新后展示乙"
        records[1].job_title = "更新后岗位乙"
        records[1].official_progress = "新进度乙"
        records[1].sync_status = "已同步"
        return SyncSummary(Path(), "applications", 2, 2, [], False), records

    monkeypatch.setattr(sync_records_module, "sync_records", fake_sync_records)
    diagnostics_dir = tmp_path / "diagnostics"
    monkeypatch.setenv("JAT_DIAGNOSTICS_DIR", str(diagnostics_dir))

    summary = dashboard_data.sync_database(
        database_path=database_path,
        sessions_path=tmp_path / "sessions.toml",
        captures_dir=tmp_path / "captures",
    )

    rows = {row["record_uuid"]: row for row in list_applications(database_path)}
    assert rows["row-fails"]["company"] == "展示名称甲"
    assert rows["row-fails"]["official_progress"] is None
    assert rows["row-fails"]["sync_status"] is None
    assert rows["row-succeeds"]["company"] == "更新后展示乙"
    assert rows["row-succeeds"]["official_progress"] == "新进度乙"
    assert rows["row-succeeds"]["sync_status"] == "已同步"
    assert summary.rows_updated == 1
    assert summary.database_write_failures == 1

    logs = [json.loads(line) for path in diagnostics_dir.rglob("*.log") for line in path.read_text(encoding="utf-8").splitlines()]
    failure = next(event for event in logs if event["error_code"] == "sync.WRITE_FAILED")
    assert failure["company"] == "stable-co-key"
    assert failure["record_uuid"] == "row-fails"
    assert failure["evidence"]["exception_type"] == "IntegrityError"
    assert "simulated sqlite write failure" in failure["evidence"]["exception_message"]


def test_sync_database_runs_record_core_and_persists_matching_result(tmp_path: Path, monkeypatch) -> None:
    database_path = tmp_path / "applications.sqlite"
    connection = connect_database(database_path)
    try:
        connection.execute(
            "INSERT INTO applications(record_uuid,company_key,company,job_title,application_status,"
            "source_application_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            ("record-1", "kuaishou", "快手", "旧岗位", "已投", "application-1", "2026-01-01", "2026-01-01"),
        )
        connection.commit()
    finally:
        connection.close()
    sessions_path = tmp_path / "sessions.toml"
    sessions_path.write_text(
        "[kuaishou]\nenabled = true\nbase_url = 'https://jobs.example.test'\n"
        "company_label = '快手'\n[kuaishou.applications]\nurl = '/applications'\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("JAT_DIAGNOSTICS_DIR", str(tmp_path / "diagnostics"))
    monkeypatch.setattr(
        sync_workbook_module, "_fetch_company_applications",
        lambda *_args, **_kwargs: [RawApplication("kuaishou", "新岗位", "HR初筛", source_id="application-1")],
    )

    summary = dashboard_data.sync_database(
        database_path=database_path, sessions_path=sessions_path,
        captures_dir=tmp_path / "captures",
    )

    row = list_applications(database_path)[0]
    assert summary.rows_updated == 1
    assert row["job_title"] == "新岗位"
    assert row["official_progress"] == "HR初筛"
    assert row["sync_status"] == "已同步"


def _database_with_reconcilable_legacy_title(path: Path) -> str:
    company_uuid = company_uuid_for_key(path, "example", "jobs.example.test")
    with database_session(path) as connection:
        connection.execute(
            "UPDATE companies SET display_name='jobs.example.test',display_name_context_hash=NULL "
            "WHERE company_uuid=?",
            (company_uuid,),
        )
        for record_uuid, title, source_id in (
            ("source-record", "软件工程师", "source-application-1"),
            ("legacy-record", "已投", None),
        ):
            extra = {"_capture_evidence": {"job_title_path": "status"}} if source_id is None else {}
            connection.execute(
                "INSERT INTO applications(record_uuid,company_key,company,job_title,application_status,"
                "official_progress,extra_data,created_at,updated_at,applied_at,company_uuid,source_system,"
                "source_application_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    record_uuid,
                    "example",
                    "jobs.example.test",
                    title,
                    "已投",
                    "已投",
                    json.dumps(extra, ensure_ascii=False),
                    "2026-11-01T09:00:00",
                    "2026-11-01T09:00:00",
                    "2026-11-01T09:00:00",
                    company_uuid,
                    "jobs.example.test",
                    source_id,
                ),
            )
    return company_uuid


def test_read_database_table_does_not_reconcile_or_infer(tmp_path: Path, monkeypatch) -> None:
    database = tmp_path / "applications.sqlite3"
    company_uuid = _database_with_reconcilable_legacy_title(database)

    def unexpected_inference(*_args, **_kwargs):
        raise AssertionError("table reads must not infer company names")

    monkeypatch.setattr(dashboard_data, "suggest_company_display_names", unexpected_inference)
    with database_session(database) as connection:
        initial_events = connection.execute("SELECT COUNT(*) FROM application_change_events").fetchone()[0]

    table = dashboard_data.read_database_table(database)

    with database_session(database) as connection:
        legacy = connection.execute(
            "SELECT is_archived FROM applications WHERE record_uuid='legacy-record'"
        ).fetchone()
        archived = connection.execute(
            "SELECT COUNT(*) FROM archived_applications WHERE record_uuid='legacy-record'"
        ).fetchone()[0]
        company = connection.execute(
            "SELECT display_name,display_name_context_hash FROM companies WHERE company_uuid=?",
            (company_uuid,),
        ).fetchone()
        final_events = connection.execute("SELECT COUNT(*) FROM application_change_events").fetchone()[0]

    assert table["exists"] is True
    assert legacy["is_archived"] == 0
    assert archived == 0
    assert company["display_name"] == "jobs.example.test"
    assert company["display_name_context_hash"] is None
    assert final_events == initial_events


def test_maintenance_explicitly_reconciles_titles_and_company_names(tmp_path: Path, monkeypatch) -> None:
    database = tmp_path / "applications.sqlite3"
    company_uuid = _database_with_reconcilable_legacy_title(database)
    monkeypatch.setattr(
        dashboard_data,
        "suggest_company_display_names",
        lambda *_args, **_kwargs: {company_uuid: ("Example Corporation", "test")},
    )

    result = dashboard_data.maintain_application_data(database)

    with database_session(database) as connection:
        legacy = connection.execute(
            "SELECT is_archived FROM applications WHERE record_uuid='legacy-record'"
        ).fetchone()
        archived = connection.execute(
            "SELECT COUNT(*) FROM archived_applications WHERE record_uuid='legacy-record'"
        ).fetchone()[0]
        company = connection.execute(
            "SELECT display_name FROM companies WHERE company_uuid=?", (company_uuid,),
        ).fetchone()

    assert result == {"invalid_titles_reconciled": 1, "company_names_resolved": 1}
    assert legacy["is_archived"] == 1
    assert archived == 1
    assert company["display_name"] == "Example Corporation"
