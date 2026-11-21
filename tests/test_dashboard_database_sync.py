from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from openpyxl import load_workbook

from jat.dashboard import data as dashboard_data
from jat.dashboard.page import html_page
from jat.core.models import RawApplication
from jat.storage import connect_database, database_session, list_applications, upsert_capture_applications
from jat.sync.workbook import SyncSummary, _query_status_for_issue
from jat.progress.site_status import UI_STATUS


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

    def fake_sync_workbook(workbook_path: Path, **_kwargs) -> SyncSummary:
        workbook = load_workbook(workbook_path)
        sheet = workbook.active
        header = {cell.value: cell.column for cell in sheet[1]}
        sheet.cell(2, header["公司"], "更新后展示甲")
        sheet.cell(2, header["岗位"], "更新后岗位甲")
        sheet.cell(2, header["官网进度"], "新进度甲")
        sheet.cell(2, header["同步状态"], "已同步")
        sheet.cell(3, header["公司"], "更新后展示乙")
        sheet.cell(3, header["岗位"], "更新后岗位乙")
        sheet.cell(3, header["官网进度"], "新进度乙")
        sheet.cell(3, header["同步状态"], "已同步")
        workbook.save(workbook_path)
        workbook.close()
        return SyncSummary(workbook_path, "投递进度", 2, 2, [], False)

    monkeypatch.setattr(dashboard_data, "sync_workbook", fake_sync_workbook)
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
