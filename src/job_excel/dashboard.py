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
    jd_matches_path = args.jd_matches.resolve()
    columns = ExcelColumns(
        company=args.company_column,
        job_title=args.job_column,
    )

    handler_type = _build_handler(
        excel_path=excel_path,
        sheet_name=args.sheet,
        sessions_path=sessions_path,
        captures_dir=captures_dir,
        jd_matches_path=jd_matches_path,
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
    jd_matches_path: Path,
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
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "table": read_table(excel_path, sheet_name),
                        "jd_matches": read_jd_matches(jd_matches_path),
                    },
                )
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
                        "jd_matches": read_jd_matches(jd_matches_path),
                    },
                )
            except Exception as exc:
                self._send_json(
                    500,
                    {
                        "ok": False,
                        "error": str(exc),
                        "table": read_table(excel_path, sheet_name),
                        "jd_matches": read_jd_matches(jd_matches_path),
                    },
                )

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


def read_jd_matches(path: Path) -> dict[str, object]:
    if not path.exists():
        return {"exists": False, "matches": []}

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return {"exists": True, "matches": []}

    matches = [item for item in data if isinstance(item, dict)]
    return {"exists": True, "matches": matches}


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
    tr.is-selected td {
      background: #f8fbfc;
    }
    .jd-toggle {
      border: 0;
      background: transparent;
      color: #52616b;
      width: 24px;
      min-height: 24px;
      padding: 0;
      border-radius: 4px;
      font-weight: 700;
      font-size: 15px;
      line-height: 1;
    }
    .jd-toggle.has-match {
      color: #155e75;
    }
    .jd-toggle[aria-expanded="true"] {
      background: #e7f1f4;
      color: #155e75;
    }
    .job-cell {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .job-title {
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .job-cell .jd-toggle {
      flex: 0 0 auto;
    }
    .jd-panel-cell {
      padding: 0;
      background: #fbfcfd;
    }
    .jd-panel {
      display: grid;
      gap: 14px;
      padding: 18px 20px 20px;
      border-top: 1px solid #dfe7ee;
    }
    .jd-panel-header {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 16px;
    }
    .jd-title {
      margin: 0 0 6px;
      font-size: 18px;
      line-height: 1.35;
    }
    .jd-meta {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      color: #50616d;
      font-size: 13px;
    }
    .jd-meta span {
      border: 1px solid #d9e2ea;
      border-radius: 999px;
      padding: 3px 8px;
      background: #fff;
    }
    .jd-link {
      flex: 0 0 auto;
      color: #155e75;
      font-size: 14px;
      text-decoration: none;
      font-weight: 700;
    }
    .jd-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 14px;
    }
    .jd-section {
      min-width: 0;
    }
    .jd-section h3 {
      margin: 0 0 8px;
      color: #22313b;
      font-size: 14px;
    }
    .jd-text {
      margin: 0;
      color: #2f3f4a;
      font-size: 14px;
      line-height: 1.65;
      white-space: pre-wrap;
    }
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
      .job-cell .jd-toggle { width: 24px; }
      .jd-grid { grid-template-columns: 1fr; }
      .jd-panel-header { flex-direction: column; }
      .jd-link { align-self: flex-start; }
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
    let jdMatches = [];
    let expandedKey = "";

    async function loadTable() {
      const response = await fetch("/api/table");
      const result = await response.json();
      if (!result.ok) throw new Error(result.error || "读取失败");
      jdMatches = result.jd_matches.matches || [];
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
        jdMatches = result.jd_matches.matches || [];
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

      table.rows.forEach((values, index) => {
        const rowKey = rowIdentity(table.headers, values, index);
        const match = findMatch(table.headers, values);
        const row = document.createElement("tr");
        if (expandedKey === rowKey) row.classList.add("is-selected");

        values.forEach((value, valueIndex) => {
          const td = document.createElement("td");
          if (table.headers[valueIndex] === "岗位") {
            td.appendChild(renderJobCell(value, table, rowKey, match));
          } else {
            td.textContent = value;
          }
          row.appendChild(td);
        });
        tableBody.appendChild(row);

        if (expandedKey === rowKey) {
          tableBody.appendChild(renderJdRow(table.headers.length, match));
        }
      });
    }

    function renderJobCell(value, table, rowKey, match) {
      const wrap = document.createElement("div");
      wrap.className = "job-cell";
      const title = document.createElement("span");
      title.className = "job-title";
      title.textContent = value;

      const toggle = document.createElement("button");
      toggle.className = "jd-toggle";
      if (match) toggle.classList.add("has-match");
      toggle.type = "button";
      const isExpanded = expandedKey === rowKey;
      toggle.textContent = isExpanded ? "▾" : "▸";
      toggle.setAttribute("aria-expanded", String(isExpanded));
      toggle.title = match ? "查看 JD" : "暂无 JD 匹配";
      toggle.addEventListener("click", () => {
        expandedKey = expandedKey === rowKey ? "" : rowKey;
        renderTable(table);
      });
      wrap.appendChild(toggle);
      wrap.appendChild(title);
      return wrap;
    }

    function renderJdRow(colSpan, match) {
      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.className = "jd-panel-cell";
      cell.colSpan = colSpan;
      cell.appendChild(renderJdPanel(match));
      row.appendChild(cell);
      return row;
    }

    function renderJdPanel(match) {
      const panel = document.createElement("section");
      panel.className = "jd-panel";

      if (!match) {
        const empty = document.createElement("p");
        empty.className = "jd-text";
        empty.textContent = "还没有 JD 匹配结果。可以先运行 collect-jds 生成 config/jd_matches.json。";
        panel.appendChild(empty);
        return panel;
      }

      const header = document.createElement("div");
      header.className = "jd-panel-header";
      const titleWrap = document.createElement("div");
      const title = document.createElement("h2");
      title.className = "jd-title";
      title.textContent = match.matched_title || match.applied_title || "未命名岗位";
      titleWrap.appendChild(title);
      titleWrap.appendChild(renderMeta(match));
      header.appendChild(titleWrap);
      if (match.job_url) {
        const link = document.createElement("a");
        link.className = "jd-link";
        link.href = match.job_url;
        link.target = "_blank";
        link.rel = "noreferrer";
        link.textContent = "打开官网";
        header.appendChild(link);
      }
      panel.appendChild(header);

      const grid = document.createElement("div");
      grid.className = "jd-grid";
      appendSection(grid, "职责", match.responsibilities || match.description);
      appendSection(grid, "要求", match.requirements);
      if (match.bonus) appendSection(grid, "加分项", match.bonus);
      panel.appendChild(grid);

      return panel;
    }

    function renderMeta(match) {
      const meta = document.createElement("div");
      meta.className = "jd-meta";
      const items = [
        match.project || "",
        match.location || "",
        match.department || "",
      ].filter(Boolean);
      for (const item of items) {
        const span = document.createElement("span");
        span.textContent = item;
        meta.appendChild(span);
      }
      return meta;
    }

    function appendSection(parent, headingText, bodyText) {
      if (!bodyText) return;
      const section = document.createElement("div");
      section.className = "jd-section";
      const heading = document.createElement("h3");
      heading.textContent = headingText;
      const body = document.createElement("p");
      body.className = "jd-text";
      body.textContent = bodyText;
      section.appendChild(heading);
      section.appendChild(body);
      parent.appendChild(section);
    }

    function findMatch(headers, values) {
      const company = valueByHeader(headers, values, "公司");
      const title = valueByHeader(headers, values, "岗位");
      const key = normalize(`${company}|${title}`);
      return jdMatches.find(match => normalize(`${match.company_label || match.company}|${match.applied_title}`) === key)
        || jdMatches.find(match => normalize(`${match.company_label || match.company}|${match.matched_title || ""}`) === key);
    }

    function valueByHeader(headers, values, name) {
      const index = headers.indexOf(name);
      return index >= 0 ? values[index] || "" : "";
    }

    function rowIdentity(headers, values, index) {
      return `${index}:${valueByHeader(headers, values, "公司")}:${valueByHeader(headers, values, "岗位")}`;
    }

    function normalize(value) {
      return String(value || "").toLowerCase().replace(/\\s+/g, "");
    }

    button.addEventListener("click", syncNow);
    loadTable().catch(error => {
      statusEl.textContent = error.message;
    });
  </script>
</body>
</html>
"""
