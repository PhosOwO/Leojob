from __future__ import annotations

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from openpyxl import load_workbook

from job_excel.dashboard import _build_handler, read_table
from job_excel.models import ExcelColumns


def test_dashboard_read_table_returns_default_headers_when_workbook_is_missing(tmp_path: Path) -> None:
    table = read_table(tmp_path / "progress.xlsx", sheet_name=None)

    assert table == {
        "exists": False,
        "sheet": "",
        "headers": ["公司", "岗位", "官网进度", "上次同步", "同步状态"],
        "rows": [],
    }


def test_dashboard_sync_endpoint_initializes_progress_workbook(tmp_path: Path) -> None:
    workbook_path = tmp_path / "progress.xlsx"
    handler = _build_handler(
        excel_path=workbook_path,
        sheet_name=None,
        sessions_path=tmp_path / "config" / "sessions.toml",
        captures_dir=tmp_path / "config" / "captures",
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
        assert workbook_path.exists()

        workbook = load_workbook(workbook_path)
        sheet = workbook.active
        assert [cell.value for cell in sheet[1]] == ["公司", "岗位", "官网进度", "上次同步", "同步状态"]
    finally:
        server.shutdown()
        server.server_close()
