from __future__ import annotations

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from openpyxl import Workbook, load_workbook

from jat.dashboard import _build_handler, _is_local_client_address, read_jd_matches, read_opportunities, read_table
from jat.dashboard.data import update_company_label
from jat.dashboard.page import html_page
from jat.core.models import ExcelColumns


def test_dashboard_read_table_returns_default_headers_when_workbook_is_missing(tmp_path: Path) -> None:
    table = read_table(tmp_path / "progress.xlsx", sheet_name=None)

    assert table == {
        "exists": False,
        "sheet": "",
        "headers": ["公司", "岗位", "官网进度", "上次同步", "同步状态"],
        "rows": [],
    }


def test_dashboard_read_jd_matches_returns_matches(tmp_path: Path) -> None:
    path = tmp_path / "jd_matches.json"
    path.write_text(
        json.dumps(
            [
                {
                    "company": "kuaishou",
                    "company_label": "快手",
                    "applied_title": "AI Agent 全栈工程师-音视频方向",
                    "status": "matched_exact",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = read_jd_matches(path)

    assert payload["exists"] is True
    assert payload["matches"][0]["company_label"] == "快手"


def test_dashboard_update_company_label_writes_progress_workbook(tmp_path: Path) -> None:
    workbook_path = tmp_path / "progress.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["jobs.bilibili.com", "研发工程师"])
    workbook.save(workbook_path)

    update_company_label(
        excel_path=workbook_path,
        sheet_name=None,
        row_index=0,
        company_label="哔哩哔哩",
        columns=ExcelColumns(job_title="岗位"),
    )

    updated = load_workbook(workbook_path)
    assert updated.active.cell(row=2, column=1).value == "哔哩哔哩"


def test_dashboard_read_table_maps_dewu_numeric_status(tmp_path: Path) -> None:
    workbook_path = tmp_path / "progress.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位", "官网进度", "上次同步", "同步状态"])
    sheet.append(["得物", "AI研发工程师", 0, "", "已同步"])
    workbook.save(workbook_path)

    table = read_table(workbook_path, sheet_name=None)

    assert table["rows"][0][2] == "已投递"


def test_dashboard_read_table_hides_internal_binding_columns(tmp_path: Path) -> None:
    workbook_path = tmp_path / "progress.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位", "官网进度", "__row_uuid", "__capture_uuid", "__company_key", "__capture_host"])
    sheet.append(["小米", "AI Agent", "未找到进度", "row-1", "capture-1", "xiaomi-jobs-f-mioffice-cn", "xiaomi.jobs.f.mioffice.cn"])
    workbook.save(workbook_path)

    table = read_table(workbook_path, sheet_name=None)

    assert table["headers"] == ["公司", "岗位", "官网进度"]
    assert table["rows"] == [["小米", "AI Agent", "未找到进度"]]


def test_dashboard_read_table_hides_future_internal_columns(tmp_path: Path) -> None:
    workbook_path = tmp_path / "progress.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位", "__capture_uuid", "__future_internal"])
    sheet.append(["小米", "AI Agent", "capture-1", "debug"])
    workbook.save(workbook_path)

    table = read_table(workbook_path, sheet_name=None)

    assert table["headers"] == ["公司", "岗位"]
    assert table["rows"] == [["小米", "AI Agent"]]


def test_dashboard_read_opportunities_splits_industries_and_counts(tmp_path: Path) -> None:
    path = tmp_path / "opportunities.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "27秋招正式批+提前批"
    sheet.append(["说明"])
    sheet.append(["公司名称", "开启时间", "所在行业", "类型", "招聘岗位", "工作地点", "投递链接"])
    sheet.append(["祝各位同学一切顺利", "", "", "", "", "", ""])
    sheet.append(["超研股份", "9.23", "互联网, 科技", "27秋招正式批", "软件研发类", "汕头", "https://example.com/a"])
    sheet.append(["中国商飞公司", "9.23", "央国企", "27秋招正式批", "硬件工程类", "全国", "https://example.com/b"])
    workbook.save(path)

    payload = read_opportunities(path, "27秋招正式批+提前批")

    assert payload["configured"] is True
    assert payload["exists"] is True
    assert payload["rows"][0]["company"] == "超研股份"
    assert payload["rows"][0]["industries"] == ["互联网", "科技"]
    assert {"industry": "科技", "count": 1} in payload["industry_counts"]
    assert {"industry": "互联网", "count": 1} in payload["industry_counts"]


def test_dashboard_opportunity_summary_does_not_stay_loading_when_unconfigured() -> None:
    page = html_page()

    assert 'opportunitySummary.textContent = "未配置机会表";' in page
    assert 'opportunitySummary.textContent = opportunities.length ? "" : "机会表中没有可展示的投递链接。";' in page
    assert "function renderOpportunityError(message)" in page
    assert "loadOpportunities()" in page
    assert "显示 ${start + 1}" not in page


def test_dashboard_progress_table_is_paginated() -> None:
    page = html_page()

    assert "const TABLE_PAGE_SIZE = 10;" in page
    assert 'id="tablePagination"' in page
    assert "每页 10 条" in page
    assert "const visibleRows = table.rows.slice(start, start + TABLE_PAGE_SIZE);" in page
    assert "const originalIndex = start + pageIndex;" in page
    assert "renderCompanyCell(value, originalIndex)" in page
    assert 'tablePageStatus.textContent = `第 ${Math.min(tablePage, Math.max(totalPages, 1))} / ${Math.max(totalPages, 1)} 页`;' in page


def test_dashboard_sync_endpoint_initializes_progress_workbook(tmp_path: Path) -> None:
    workbook_path = tmp_path / "progress.xlsx"
    handler = _build_handler(
        excel_path=workbook_path,
        sheet_name=None,
        sessions_path=tmp_path / "config" / "sessions.toml",
        captures_dir=tmp_path / "config" / "captures",
        jd_matches_path=tmp_path / "config" / "jd_matches.json",
        jd_categories_path=tmp_path / "config" / "jd_categories.json",
        llm_config_path=tmp_path / "config" / "llm.toml",
        opportunities_path=None,
        opportunities_sheet=None,
        columns=ExcelColumns(),
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/api/sync",
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))

        assert result["ok"] is True
        assert result["summary"]["rows_seen"] == 0
        assert result["table"]["headers"] == ["公司", "岗位", "官网进度", "上次同步", "同步状态"]
        assert result["jd_matches"] == {"exists": False, "matches": []}
        assert workbook_path.exists()

        workbook = load_workbook(workbook_path)
        sheet = workbook.active
        headers = [cell.value for cell in sheet[1]]
        assert headers[:5] == ["公司", "岗位", "官网进度", "上次同步", "同步状态"]
        assert "__row_uuid" in headers
        assert "__capture_uuid" in headers
        assert "__company_key" in headers
        assert "__capture_host" in headers
    finally:
        server.shutdown()
        server.server_close()


def test_dashboard_opportunities_endpoint_returns_empty_when_unconfigured(tmp_path: Path) -> None:
    handler = _build_handler(
        excel_path=tmp_path / "progress.xlsx",
        sheet_name=None,
        sessions_path=tmp_path / "config" / "sessions.toml",
        captures_dir=tmp_path / "config" / "captures",
        jd_matches_path=tmp_path / "config" / "jd_matches.json",
        jd_categories_path=tmp_path / "config" / "jd_categories.json",
        llm_config_path=tmp_path / "config" / "llm.toml",
        opportunities_path=None,
        opportunities_sheet=None,
        columns=ExcelColumns(),
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/api/opportunities", timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))

        assert result["ok"] is True
        assert result["opportunities"]["configured"] is False
        assert result["opportunities"]["rows"] == []
    finally:
        server.shutdown()
        server.server_close()


def test_dashboard_local_address_detection_allows_loopback_only() -> None:
    assert _is_local_client_address("127.0.0.1") is True
    assert _is_local_client_address("::1") is True
    assert _is_local_client_address("::ffff:127.0.0.1") is True
    assert _is_local_client_address("192.168.1.8") is False
    assert _is_local_client_address("10.0.0.5") is False


def test_dashboard_categories_endpoint_returns_cached_categories(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "jd_matches.json").write_text(
        json.dumps(
            [
                {
                    "company_label": "腾讯",
                    "applied_title": "AI全栈工程师",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (config_dir / "jd_categories.json").write_text(
        json.dumps(
            [
                {
                    "id": "ai_agent",
                    "label": "AI Agent",
                    "summary": "强调 Agent。",
                    "common_requirements": ["Agent"],
                    "representative_job_keys": ["腾讯|AI全栈工程师"],
                    "job_keys": ["腾讯|AI全栈工程师"],
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    handler = _build_handler(
        excel_path=tmp_path / "progress.xlsx",
        sheet_name=None,
        sessions_path=config_dir / "sessions.toml",
        captures_dir=config_dir / "captures",
        jd_matches_path=config_dir / "jd_matches.json",
        jd_categories_path=config_dir / "jd_categories.json",
        llm_config_path=config_dir / "llm.toml",
        opportunities_path=None,
        opportunities_sheet=None,
        columns=ExcelColumns(),
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/api/jd/categories", timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))

        assert result["ok"] is True
        assert result["categories"][0]["label"] == "AI Agent"
        assert result["categories"][0]["jd_count"] == 1
        assert result["categories"][0]["all_jds"][0]["job_key"] == "腾讯|AI全栈工程师"
    finally:
        server.shutdown()
        server.server_close()


