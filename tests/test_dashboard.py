from __future__ import annotations

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from openpyxl import Workbook, load_workbook

from jat.dashboard import _build_handler, _is_local_client_address, read_opportunities
from jat.dashboard.page import html_page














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

    assert '尚无本地快照，请点击“同步岗位表”。' in page
    assert "function renderOpportunityError(message)" in page
    assert "loadOpportunities()" in page
    assert 'jobCatalog: "/api/job-catalog"' in page


def test_dashboard_progress_table_is_paginated() -> None:
    page = html_page()

    assert "const TABLE_PAGE_SIZE = 10;" in page
    assert 'id="tablePagination"' in page
    assert "const visibleRows = table.rows.slice(start, start + TABLE_PAGE_SIZE);" in page
    assert "const originalIndex = table.rowIndexes[start + pageIndex];" in page
    assert "renderCompanyCell(value, originalIndex, table.row_uuids?.[originalIndex] || \"\")" in page
    assert "function renderTablePagination(total, totalPages)" in page


def test_dashboard_serves_split_frontend_assets_without_changing_api(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    handler = _build_handler(
        database_path=tmp_path / "applications.sqlite3",
        sessions_path=config_dir / "sessions.toml",
        captures_dir=config_dir / "captures",
        jd_categories_path=config_dir / "jd_categories.json",
        llm_config_path=config_dir / "llm.toml",
        opportunities_path=None,
        opportunities_sheet=None,
        job_catalog_path=config_dir / "job_catalog.json",
        job_marks_path=config_dir / "job_marks.json",
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        origin = f"http://127.0.0.1:{server.server_port}"
        with urllib.request.urlopen(f"{origin}/") as response:
            page = response.read().decode("utf-8")
        assert 'href="/static/css/tokens.css"' in page
        assert 'src="/static/js/views/applications.js"' in page

        with urllib.request.urlopen(f"{origin}/static/css/workspace.css") as response:
            assert response.headers.get_content_type() == "text/css"
            assert ".progress-dashboard" in response.read().decode("utf-8")
        with urllib.request.urlopen(f"{origin}/static/js/views/applications.js") as response:
            assert response.headers.get_content_type() in {"text/javascript", "application/javascript"}
            assert "function renderApplicationFeed(table)" in response.read().decode("utf-8")

        with urllib.request.urlopen(f"{origin}/api/config") as response:
            result = json.loads(response.read().decode("utf-8"))
        assert result["ok"] is True
        assert result["database"] == str((tmp_path / "applications.sqlite3").resolve())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)




def test_dashboard_opportunities_endpoint_returns_empty_when_unconfigured(tmp_path: Path) -> None:
    handler = _build_handler(
        database_path=tmp_path / "applications.sqlite3",
        sessions_path=tmp_path / "config" / "sessions.toml",
        captures_dir=tmp_path / "config" / "captures",
        jd_categories_path=tmp_path / "config" / "jd_categories.json",
        llm_config_path=tmp_path / "config" / "llm.toml",
        opportunities_path=None,
        opportunities_sheet=None,
        job_catalog_path=tmp_path / "config" / "job_catalog.json",
        job_marks_path=tmp_path / "config" / "job_marks.json",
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
        database_path=tmp_path / "applications.sqlite3",
        sessions_path=config_dir / "sessions.toml",
        captures_dir=config_dir / "captures",
        jd_categories_path=config_dir / "jd_categories.json",
        llm_config_path=config_dir / "llm.toml",
        opportunities_path=None,
        opportunities_sheet=None,
        job_catalog_path=config_dir / "job_catalog.json",
        job_marks_path=config_dir / "job_marks.json",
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


