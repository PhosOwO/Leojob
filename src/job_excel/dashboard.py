from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from openpyxl import load_workbook

from job_excel.adapters import build_default_registry
from job_excel.config import load_session_configs
from job_excel.excel_sync import SyncSummary, sync_workbook
from job_excel.models import ExcelColumns


DEFAULT_HEADERS = ["公司", "岗位", "官网进度", "上次同步", "同步状态"]


def run_dashboard_from_args(args: argparse.Namespace) -> None:
    excel_path = args.excel.resolve()
    sessions_path = args.sessions.resolve()
    captures_dir = args.captures_dir.resolve()
    columns = ExcelColumns(
        company=args.company_column,
        job_title=args.job_column,
    )

    handler_type = _build_handler(
        excel_path=excel_path,
        sheet_name=args.sheet,
        sessions_path=sessions_path,
        captures_dir=captures_dir,
        columns=columns,
    )
    server = ThreadingHTTPServer((args.host, args.port), handler_type)

    print("Dashboard running")
    print(f"URL: http://{args.host}:{args.port}")
    print(f"Excel: {excel_path}")
    print("Press Ctrl+C to stop.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
    finally:
        server.server_close()


def _build_handler(
    *,
    excel_path: Path,
    sheet_name: str | None,
    sessions_path: Path,
    captures_dir: Path,
    columns: ExcelColumns,
) -> type[BaseHTTPRequestHandler]:
    class DashboardHandler(BaseHTTPRequestHandler):
        server_version = "JobExcelDashboard/0.1"

        def do_GET(self) -> None:
            route = urlparse(self.path).path
            if route == "/":
                self._send_html(200, _html_page())
                return
            if route == "/api/table":
                self._send_json(200, {"ok": True, "table": read_table(excel_path, sheet_name)})
                return
            if route == "/health":
                self._send_json(200, {"ok": True})
                return
            self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self) -> None:
            route = urlparse(self.path).path
            if route != "/api/sync":
                self._send_json(404, {"ok": False, "error": "not found"})
                return

            if self.client_address[0] not in {"127.0.0.1", "::1"}:
                self._send_json(403, {"ok": False, "error": "local requests only"})
                return

            try:
                summary = run_sync(
                    excel_path=excel_path,
                    sheet_name=sheet_name,
                    sessions_path=sessions_path,
                    captures_dir=captures_dir,
                    columns=columns,
                )
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "summary": summary_to_payload(summary),
                        "table": read_table(excel_path, sheet_name),
                    },
                )
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc), "table": read_table(excel_path, sheet_name)})

        def log_message(self, format: str, *args: object) -> None:
            print(f"{self.address_string()} - {format % args}")

        def _send_json(self, status: int, payload: dict[str, object]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status: int, body: str) -> None:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return DashboardHandler


def run_sync(
    *,
    excel_path: Path,
    sheet_name: str | None,
    sessions_path: Path,
    captures_dir: Path,
    columns: ExcelColumns,
) -> SyncSummary:
    return sync_workbook(
        excel_path,
        sheet_name=sheet_name,
        registry=build_default_registry(),
        sessions=load_session_configs(sessions_path),
        columns=columns,
        captures_dir=captures_dir,
    )


def read_table(excel_path: Path, sheet_name: str | None) -> dict[str, object]:
    if not excel_path.exists():
        return {"exists": False, "sheet": sheet_name or "", "headers": DEFAULT_HEADERS, "rows": []}

    workbook = load_workbook(excel_path, data_only=True)
    sheet = workbook[sheet_name] if sheet_name else workbook.active

    headers = [_cell_value(cell.value) for cell in sheet[1]]
    rows: list[list[str]] = []
    for row in sheet.iter_rows(min_row=2, values_only=True):
        values = [_cell_value(value) for value in row[: len(headers)]]
        if any(values):
            rows.append(values)

    return {
        "exists": True,
        "sheet": sheet.title,
        "headers": headers,
        "rows": rows,
    }


def summary_to_payload(summary: SyncSummary) -> dict[str, object]:
    return {
        "workbook_path": str(summary.workbook_path),
        "sheet_name": summary.sheet_name,
        "rows_seen": summary.rows_seen,
        "rows_updated": summary.rows_updated,
        "messages": summary.messages,
        "dry_run": summary.dry_run,
    }


def _cell_value(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _html_page() -> str:
    return """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>校招进度</title>
  <style>
    :root {
      color-scheme: light;
      font-family: Arial, "Microsoft YaHei", sans-serif;
      color: #182026;
      background: #f6f7f9;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 28px;
      background: #f6f7f9;
    }
    main {
      max-width: 1120px;
      margin: 0 auto;
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 18px;
    }
    h1 {
      margin: 0;
      font-size: 24px;
      font-weight: 700;
    }
    button {
      appearance: none;
      border: 1px solid #155e75;
      background: #155e75;
      color: #fff;
      min-height: 38px;
      padding: 0 16px;
      border-radius: 6px;
      font-size: 14px;
      cursor: pointer;
    }
    button:disabled {
      cursor: wait;
      opacity: 0.65;
    }
    #status {
      min-height: 24px;
      margin: 0 0 12px;
      color: #52616b;
      font-size: 14px;
    }
    .table-wrap {
      overflow: auto;
      border: 1px solid #dde3ea;
      border-radius: 8px;
      background: #fff;
    }
    table {
      width: 100%;
      min-width: 720px;
      border-collapse: collapse;
      table-layout: fixed;
    }
    th, td {
      border-bottom: 1px solid #edf1f5;
      padding: 11px 12px;
      text-align: left;
      vertical-align: middle;
      font-size: 14px;
      overflow-wrap: anywhere;
    }
    th {
      position: sticky;
      top: 0;
      background: #f0f4f7;
      color: #24313a;
      font-weight: 700;
      z-index: 1;
    }
    tr:last-child td { border-bottom: 0; }
    .empty {
      padding: 24px 12px;
      color: #6b7780;
      text-align: center;
    }
    @media (max-width: 640px) {
      body { padding: 16px; }
      header {
        align-items: stretch;
        flex-direction: column;
      }
      button { width: 100%; }
    }
  </style>
</head>
<body>
  <main>
    <header>
      <h1>校招进度</h1>
      <button id="syncButton" type="button">同步</button>
    </header>
    <p id="status">正在读取表格...</p>
    <div class="table-wrap">
      <table>
        <thead id="tableHead"></thead>
        <tbody id="tableBody"></tbody>
      </table>
    </div>
  </main>
  <script>
    const statusEl = document.querySelector("#status");
    const button = document.querySelector("#syncButton");
    const tableHead = document.querySelector("#tableHead");
    const tableBody = document.querySelector("#tableBody");

    async function loadTable() {
      const response = await fetch("/api/table");
      const result = await response.json();
      if (!result.ok) throw new Error(result.error || "读取失败");
      renderTable(result.table);
      statusEl.textContent = result.table.exists ? "表格已加载" : "还没有 progress.xlsx，点击同步后会自动创建表头";
    }

    async function syncNow() {
      button.disabled = true;
      statusEl.textContent = "同步中...";
      try {
        const response = await fetch("/api/sync", { method: "POST" });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "同步失败");
        renderTable(result.table);
        const summary = result.summary;
        statusEl.textContent = `已同步，看到 ${summary.rows_seen} 行，更新 ${summary.rows_updated} 行`;
      } catch (error) {
        statusEl.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    }

    function renderTable(table) {
      tableHead.replaceChildren();
      tableBody.replaceChildren();

      const headerRow = document.createElement("tr");
      for (const header of table.headers) {
        const th = document.createElement("th");
        th.textContent = header;
        headerRow.appendChild(th);
      }
      tableHead.appendChild(headerRow);

      if (!table.rows.length) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.className = "empty";
        cell.colSpan = Math.max(table.headers.length, 1);
        cell.textContent = "暂无投递行";
        row.appendChild(cell);
        tableBody.appendChild(row);
        return;
      }

      for (const values of table.rows) {
        const row = document.createElement("tr");
        for (const value of values) {
          const td = document.createElement("td");
          td.textContent = value;
          row.appendChild(td);
        }
        tableBody.appendChild(row);
      }
    }

    button.addEventListener("click", syncNow);
    loadTable().catch(error => {
      statusEl.textContent = error.message;
    });
  </script>
</body>
</html>
"""
