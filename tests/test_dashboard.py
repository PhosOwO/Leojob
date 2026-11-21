from __future__ import annotations

import json
import re
import threading
import urllib.request
from urllib.parse import urlsplit
from http.cookiejar import CookieJar
from http.server import ThreadingHTTPServer
from pathlib import Path

from openpyxl import Workbook, load_workbook

from jat.dashboard import _build_handler, _is_local_client_address, read_opportunities
from jat.dashboard.page import html_page
import jat.dashboard.server as dashboard_server
from jat.dashboard.server import _build_handler as server_build_handler
from jat.dashboard.server import _is_local_client_address as server_is_local_client_address
from jat.capture import applications_from_capture as public_applications_from_capture
from jat.capture.parsing import applications_from_capture as parsing_applications_from_capture
from jat.storage import upsert_jd_matches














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


def test_package_entry_points_preserve_public_imports() -> None:
    assert _build_handler is server_build_handler
    assert _is_local_client_address is server_is_local_client_address
    assert public_applications_from_capture is parsing_applications_from_capture


def test_index_is_the_single_source_for_inline_asset_order() -> None:
    static_dir = Path(__file__).parents[1] / "src" / "jat" / "dashboard" / "static"
    index = (static_dir / "index.html").read_text(encoding="utf-8")
    assets = re.findall(r'(href|src)="/static/(css|js)/([^"]+)"', index)
    bundled = html_page()

    assert assets
    assert not re.search(r'(?:href|src)="/static/(?:css|js)/', bundled)
    for _attribute, asset_kind, asset_name in assets:
        asset_text = (static_dir / asset_kind / urlsplit(asset_name).path).read_text(encoding="utf-8")
        assert asset_text in bundled
    assert bundled.index("--page-bg: #e8efe9") < bundled.index(".app-shell")
    assert bundled.index("window.DashboardApiRoutes") < bundled.index("function renderResumeReadyView")
    assert bundled.index("function renderResumeReadyView") < bundled.index("function renderApplicationFeed")
    assert bundled.index("function renderApplicationFeed") < bundled.index("async function loadResumeSkills")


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


def test_dashboard_integrate_endpoint_uses_saved_capture_workflow(tmp_path: Path, monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_integrate_saved_capture(**kwargs):
        captured.update(kwargs)
        return {"ok": True, "status": "enabled", "message": "接入完成"}

    monkeypatch.setattr(dashboard_server, "integrate_saved_capture", fake_integrate_saved_capture)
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
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/api/table/integrate",
            data=json.dumps({"company_key": "acmejobs"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))

        assert result["ok"] is True
        assert result["status"] == "enabled"
        assert captured["company_key"] == "acmejobs"
        assert captured["captures_dir"] == tmp_path / "config" / "captures"
        assert "table" in result and "jd_matches" in result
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


def test_demo_serves_sample_opportunities_and_agent_stream_without_disk_storage(tmp_path: Path) -> None:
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
        demo_mode=True,
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    origin = f"http://127.0.0.1:{server.server_port}"

    try:
        with opener.open(f"{origin}/api/opportunities", timeout=5) as response:
            opportunities = json.loads(response.read().decode("utf-8"))["opportunities"]
        assert len(opportunities["rows"]) == 12

        with opener.open(f"{origin}/api/agent/conversations", timeout=5) as response:
            loaded = json.loads(response.read().decode("utf-8"))
        assert loaded["ok"] is True
        conversation_id = loaded["conversation"]["conversation_id"]

        request = urllib.request.Request(
            f"{origin}/api/agent/v2/chat",
            data=json.dumps({"conversation_id": conversation_id, "message": "查一下我的投递进度"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
            method="POST",
        )
        with opener.open(request, timeout=5) as response:
            assert response.headers.get_content_type() == "text/event-stream"
            frames = response.read().decode("utf-8").strip().split("\n\n")
        events = [json.loads(frame.split("data:", 1)[1].strip()) for frame in frames]
        assert events[-1]["type"] == "run.completed"
        assert events[-1]["conversation_id"] == conversation_id

        with opener.open(f"{origin}/api/agent/conversations?conversation_id={conversation_id}", timeout=5) as response:
            loaded = json.loads(response.read().decode("utf-8"))
        assert [message["role"] for message in loaded["messages"]] == ["user", "assistant"]
        assert not (tmp_path / "agent-conversations").exists()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_dashboard_local_address_detection_allows_loopback_only() -> None:
    assert _is_local_client_address("127.0.0.1") is True
    assert _is_local_client_address("::1") is True
    assert _is_local_client_address("::ffff:127.0.0.1") is True
    assert _is_local_client_address("192.168.1.8") is False
    assert _is_local_client_address("10.0.0.5") is False


def test_dashboard_categories_endpoint_returns_cached_categories(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    database_path = tmp_path / "applications.sqlite3"
    upsert_jd_matches(database_path, [{
        "company": "tencent",
        "company_label": "腾讯",
        "applied_title": "AI全栈工程师",
        "description": "Agent 岗位",
    }])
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
        database_path=database_path,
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


