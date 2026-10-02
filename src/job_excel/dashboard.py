from __future__ import annotations

import argparse
import re
from collections import Counter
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
    opportunities_path = args.opportunities_excel.resolve() if args.opportunities_excel else None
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
        opportunities_path=opportunities_path,
        opportunities_sheet=args.opportunities_sheet,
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
    opportunities_path: Path | None,
    opportunities_sheet: str | None,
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
            if route == "/api/opportunities":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "opportunities": read_opportunities(opportunities_path, opportunities_sheet),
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


def _html_page() -> str:
    return """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>校招进度</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@picocss/pico@2/css/pico.min.css">
  <style>
    :root {
      color-scheme: light;
      --pico-font-family: Arial, "Microsoft YaHei", sans-serif;
      --pico-primary: #155e75;
      --pico-primary-hover: #164e63;
      --pico-primary-focus: rgba(21, 94, 117, 0.18);
      --pico-border-radius: 0.5rem;
      --page-bg: #f6f8fb;
      --panel-bg: #ffffff;
      --panel-border: #dde5ee;
      --muted-text: #5b6975;
      --soft-bg: #f2f6f9;
      --row-hover: #f8fbfc;
      --success-bg: #e7f6ee;
      --success-text: #116a3d;
      --warning-bg: #fff7e6;
      --warning-text: #8a5a00;
      --danger-bg: #fdecec;
      --danger-text: #9f1d1d;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--page-bg);
      color: #182026;
    }
    .app-shell {
      width: min(1180px, calc(100% - 40px));
      margin: 0 auto;
      padding: 28px 0 36px;
    }
    .app-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 18px;
    }
    .title-block {
      min-width: 0;
    }
    .eyebrow {
      margin: 0 0 4px;
      color: var(--muted-text);
      font-size: 13px;
    }
    h1 {
      margin: 0;
      font-size: 24px;
      font-weight: 700;
    }
    #syncButton {
      width: auto;
      min-width: 108px;
      margin: 0;
      font-size: 14px;
    }
    .status-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      min-height: 42px;
      margin-bottom: 14px;
      padding: 10px 14px;
      border: 1px solid var(--panel-border);
      border-radius: var(--pico-border-radius);
      background: var(--panel-bg);
    }
    #status {
      margin: 0;
      color: var(--muted-text);
      font-size: 14px;
    }
    .status-pill {
      flex: 0 0 auto;
      border-radius: 999px;
      padding: 4px 9px;
      background: var(--soft-bg);
      color: #39515e;
      font-size: 12px;
      font-weight: 700;
    }
    .dashboard-panel {
      margin: 0;
      padding: 0;
      overflow: hidden;
      border: 1px solid var(--panel-border);
      border-radius: var(--pico-border-radius);
      background: var(--panel-bg);
      box-shadow: none;
    }
    .view-tabs {
      display: inline-flex;
      align-items: flex-end;
      gap: 0;
      max-width: 100%;
      margin: 0 0 -1px 12px;
      padding: 0;
      overflow-x: auto;
      position: relative;
      z-index: 2;
    }
    .view-tab {
      width: auto;
      margin: 0;
      min-height: 38px;
      padding: 0 16px;
      border: 1px solid var(--panel-border);
      border-radius: 8px 8px 0 0;
      background: #edf3f7;
      color: #40535f;
      font-size: 14px;
      box-shadow: none;
    }
    .view-tab + .view-tab {
      margin-left: -1px;
    }
    .view-tab[aria-selected="true"] {
      border-bottom-color: var(--panel-bg);
      background: var(--panel-bg);
      color: #155e75;
      font-weight: 700;
    }
    .tab-panel[hidden] {
      display: none;
    }
    .panel-header {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 14px;
      padding: 16px 18px;
      border-bottom: 1px solid var(--panel-border);
      background: #fbfcfd;
    }
    .panel-header h2 {
      margin: 0 0 4px;
      font-size: 18px;
      line-height: 1.35;
    }
    .panel-header p {
      margin: 0;
      color: var(--muted-text);
      font-size: 13px;
    }
    .opportunity-body {
      display: grid;
      gap: 14px;
      padding: 16px 18px 18px;
    }
    .opportunity-toolbar {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 12px;
      align-items: center;
    }
    #opportunitySearch {
      margin: 0;
      min-height: 38px;
      font-size: 14px;
    }
    .industry-tabs {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    .filter-row {
      display: grid;
      gap: 8px;
    }
    .filter-label {
      margin: 0;
      color: var(--muted-text);
      font-size: 13px;
      font-weight: 700;
    }
    .industry-chip {
      width: auto;
      min-height: 32px;
      margin: 0;
      padding: 0 11px;
      border: 1px solid #d5e0e8;
      border-radius: 999px;
      background: #fff;
      color: #40535f;
      font-size: 13px;
      box-shadow: none;
    }
    .industry-chip[aria-pressed="true"] {
      border-color: #9cc7d4;
      background: #e7f1f4;
      color: #155e75;
    }
    .opportunity-summary {
      color: var(--muted-text);
      font-size: 13px;
    }
    .opportunity-list {
      display: grid;
      gap: 10px;
    }
    .opportunity-item {
      margin: 0;
      padding: 12px;
      border: 1px solid #e1e8ef;
      border-radius: var(--pico-border-radius);
      background: #fff;
    }
    .opportunity-title {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      margin-bottom: 6px;
    }
    .opportunity-company {
      color: #155e75;
      font-weight: 700;
      line-height: 1.4;
      text-decoration: none;
    }
    .opportunity-company:hover {
      text-decoration: underline;
    }
    .capture-state {
      border-radius: 999px;
      padding: 3px 8px;
      font-size: 12px;
      font-weight: 700;
      line-height: 1.4;
    }
    .opportunity-location {
      margin: 0;
      color: var(--muted-text);
      font-size: 14px;
      line-height: 1.55;
    }
    .table-count {
      flex: 0 0 auto;
      color: var(--muted-text);
      font-size: 13px;
    }
    .table-wrap {
      overflow: auto;
      background: #fff;
    }
    table {
      width: 100%;
      min-width: 720px;
      border-collapse: collapse;
      table-layout: fixed;
      margin: 0;
    }
    th, td {
      border-bottom: 1px solid #edf1f5;
      padding: 10px 12px;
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
    tbody tr:hover td {
      background: var(--row-hover);
    }
    tr:last-child td { border-bottom: 0; }
    tr.is-selected td {
      background: var(--row-hover);
    }
    .jd-toggle {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      border: 0;
      background: var(--soft-bg);
      color: var(--muted-text);
      width: 28px;
      min-width: 28px;
      height: 28px;
      min-height: 28px;
      margin: 0;
      padding: 0;
      border-radius: 999px;
      font-weight: 700;
      font-size: 15px;
      line-height: 28px;
      box-shadow: none;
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
      line-height: 1.45;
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
      background: #fbfcfd;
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
      display: inline-flex;
      align-items: center;
      min-height: 34px;
      padding: 0 12px;
      border: 1px solid #b8d5df;
      border-radius: 999px;
      color: #155e75;
      font-size: 14px;
      text-decoration: none;
      font-weight: 700;
      background: #f3fafc;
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
    .is-success {
      background: var(--success-bg);
      color: var(--success-text);
    }
    .is-warning {
      background: var(--warning-bg);
      color: var(--warning-text);
    }
    .is-error {
      background: var(--danger-bg);
      color: var(--danger-text);
    }
    @media (max-width: 640px) {
      .app-shell {
        width: min(100% - 24px, 1180px);
        padding: 16px 0 28px;
      }
      .app-header {
        align-items: stretch;
        flex-direction: column;
      }
      #syncButton { width: 100%; }
      .status-bar {
        align-items: flex-start;
        flex-direction: column;
      }
      .panel-header {
        flex-direction: column;
      }
      .opportunity-toolbar {
        grid-template-columns: 1fr;
      }
      .job-cell .jd-toggle { width: 28px; }
      .jd-grid { grid-template-columns: 1fr; }
      .jd-panel-header { flex-direction: column; }
      .jd-link { align-self: flex-start; }
    }
  </style>
</head>
<body data-theme="light">
  <main class="app-shell">
    <header class="app-header">
      <div class="title-block">
        <h1>校招进度</h1>
      </div>
      <button id="syncButton" type="button">同步</button>
    </header>
    <section class="status-bar" aria-live="polite">
      <p id="status">正在读取表格...</p>
      <span id="statusPill" class="status-pill">读取中</span>
    </section>
    <nav class="view-tabs" role="tablist" aria-label="Dashboard 视图">
      <button id="progressTab" class="view-tab" type="button" role="tab" aria-selected="true" aria-controls="progressPanel">投递进度</button>
      <button id="opportunitiesTab" class="view-tab" type="button" role="tab" aria-selected="false" aria-controls="opportunitiesPanel">行业机会</button>
    </nav>
    <section id="progressPanel" class="dashboard-panel tab-panel" aria-labelledby="progressTab" role="tabpanel">
      <div class="panel-header">
        <div>
          <h2 id="progressTitle">投递进度</h2>
        </div>
        <span id="tableCount" class="table-count">0 行</span>
      </div>
      <div class="table-wrap">
        <table>
          <thead id="tableHead"></thead>
          <tbody id="tableBody"></tbody>
        </table>
      </div>
    </section>
    <section id="opportunitiesPanel" class="dashboard-panel tab-panel" aria-labelledby="opportunitiesTab" role="tabpanel" hidden>
        <div class="panel-header">
          <div>
            <h2 id="opportunitiesTitle">行业机会</h2>
          </div>
          <span id="opportunityCount" class="table-count">0 条</span>
        </div>
        <div class="opportunity-body">
          <div class="opportunity-toolbar">
            <input id="opportunitySearch" type="search" placeholder="搜索公司、岗位、地点">
            <span id="opportunitySummary" class="opportunity-summary">正在读取机会表...</span>
          </div>
          <div class="filter-row">
            <p class="filter-label">行业</p>
            <div id="industryTabs" class="industry-tabs" aria-label="行业筛选"></div>
          </div>
          <div class="filter-row">
            <p class="filter-label">批次</p>
            <div id="batchTabs" class="industry-tabs" aria-label="批次筛选"></div>
          </div>
          <div id="opportunityList" class="opportunity-list"></div>
        </div>
      </section>
  </main>
  <script>
    const statusEl = document.querySelector("#status");
    const statusPill = document.querySelector("#statusPill");
    const button = document.querySelector("#syncButton");
    const progressTab = document.querySelector("#progressTab");
    const opportunitiesTab = document.querySelector("#opportunitiesTab");
    const progressPanel = document.querySelector("#progressPanel");
    const opportunitiesPanel = document.querySelector("#opportunitiesPanel");
    const opportunityCount = document.querySelector("#opportunityCount");
    const opportunitySummary = document.querySelector("#opportunitySummary");
    const opportunitySearch = document.querySelector("#opportunitySearch");
    const industryTabs = document.querySelector("#industryTabs");
    const batchTabs = document.querySelector("#batchTabs");
    const opportunityList = document.querySelector("#opportunityList");
    const tableCount = document.querySelector("#tableCount");
    const tableHead = document.querySelector("#tableHead");
    const tableBody = document.querySelector("#tableBody");
    let jdMatches = [];
    let opportunities = [];
    let industryCounts = [];
    let activeIndustry = "全部";
    let batchTypes = [];
    let activeBatch = "全部批次";
    let currentTable = { headers: [], rows: [] };
    let expandedKey = "";

    function showTab(name) {
      const showingProgress = name === "progress";
      progressTab.setAttribute("aria-selected", String(showingProgress));
      opportunitiesTab.setAttribute("aria-selected", String(!showingProgress));
      progressPanel.hidden = !showingProgress;
      opportunitiesPanel.hidden = showingProgress;
    }

    async function loadDashboard() {
      const [tableResponse, opportunityResponse] = await Promise.all([
        fetch("/api/table"),
        fetch("/api/opportunities"),
      ]);
      const tableResult = await tableResponse.json();
      const opportunityResult = await opportunityResponse.json();
      if (!tableResult.ok) throw new Error(tableResult.error || "读取失败");
      if (!opportunityResult.ok) throw new Error(opportunityResult.error || "机会表读取失败");
      jdMatches = tableResult.jd_matches.matches || [];
      currentTable = tableResult.table;
      renderTable(currentTable);
      renderOpportunityState(opportunityResult.opportunities);
      if (tableResult.table.exists) {
        setStatus("表格已加载", "就绪", "is-success");
      } else {
        setStatus("还没有 progress.xlsx，点击同步后会自动创建表头", "待创建", "is-warning");
      }
    }

    async function syncNow() {
      button.disabled = true;
      setStatus("同步中...", "同步中", "");
      try {
        const response = await fetch("/api/sync", { method: "POST" });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "同步失败");
        jdMatches = result.jd_matches.matches || [];
        currentTable = result.table;
        renderTable(currentTable);
        renderOpportunities();
        const summary = result.summary;
        setStatus(`已同步`, "已同步", "is-success");
      } catch (error) {
        setStatus(error.message, "失败", "is-error");
      } finally {
        button.disabled = false;
      }
    }

    function renderOpportunityState(payload) {
      if (!payload.configured) {
        opportunities = [];
        industryCounts = [];
        batchTypes = [];
        opportunityCount.textContent = "未配置";
        opportunitySummary.textContent = "启动 dashboard 时传入 --opportunities-excel 后展示行业机会。";
        industryTabs.replaceChildren();
        batchTabs.replaceChildren();
        opportunityList.replaceChildren(renderOpportunityEmpty("未配置机会表"));
        return;
      }
      if (!payload.exists) {
        opportunities = [];
        industryCounts = [];
        batchTypes = [];
        opportunityCount.textContent = "0 条";
        opportunitySummary.textContent = "机会表不存在，请检查 --opportunities-excel 路径。";
        industryTabs.replaceChildren();
        batchTabs.replaceChildren();
        opportunityList.replaceChildren(renderOpportunityEmpty("没有读取到机会表"));
        return;
      }

      opportunities = payload.rows || [];
      industryCounts = payload.industry_counts || [];
      batchTypes = [...new Set(opportunities.map(item => item.batch_type).filter(Boolean))].sort();
      renderIndustryTabs();
      renderBatchTabs();
      renderOpportunities();
    }

    function renderIndustryTabs() {
      industryTabs.replaceChildren();
      const allItems = [{ industry: "全部" }, ...industryCounts];
      for (const item of allItems) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "industry-chip";
        chip.textContent = item.industry;
        chip.setAttribute("aria-pressed", String(activeIndustry === item.industry));
        chip.addEventListener("click", () => {
          activeIndustry = item.industry;
          renderIndustryTabs();
          renderOpportunities();
        });
        industryTabs.appendChild(chip);
      }
    }

    function renderBatchTabs() {
      batchTabs.replaceChildren();
      const allItems = ["全部批次", ...batchTypes];
      for (const item of allItems) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "industry-chip";
        chip.textContent = item;
        chip.setAttribute("aria-pressed", String(activeBatch === item));
        chip.addEventListener("click", () => {
          activeBatch = item;
          renderBatchTabs();
          renderOpportunities();
        });
        batchTabs.appendChild(chip);
      }
    }

    function renderOpportunities() {
      const query = normalize(opportunitySearch.value);
      const filtered = opportunities.filter(item => {
        const industryMatched = activeIndustry === "全部" || (item.industries || []).includes(activeIndustry);
        if (!industryMatched) return false;
        const batchMatched = activeBatch === "全部批次" || item.batch_type === activeBatch;
        if (!batchMatched) return false;
        if (!query) return true;
        return normalize(`${item.company} ${item.jobs} ${item.location} ${item.batch_type} ${(item.industries || []).join(" ")}`).includes(query);
      });
      const visible = filtered.slice(0, 120);
      opportunityCount.textContent = `${filtered.length} 条`;
      opportunitySummary.textContent = filtered.length > visible.length
        ? `显示前 ${visible.length} 条，共 ${filtered.length} 条`
        : `显示 ${filtered.length} 条`;
      opportunityList.replaceChildren();
      if (!visible.length) {
        opportunityList.appendChild(renderOpportunityEmpty("没有匹配的机会"));
        return;
      }
      for (const item of visible) {
        opportunityList.appendChild(renderOpportunityItem(item));
      }
    }

    function renderOpportunityItem(item) {
      const row = document.createElement("article");
      row.className = "opportunity-item";

      const content = document.createElement("div");
      const title = document.createElement("div");
      title.className = "opportunity-title";
      const company = document.createElement("a");
      company.className = "opportunity-company";
      company.href = item.apply_url;
      company.target = "_blank";
      company.rel = "noreferrer";
      company.textContent = item.company || "未命名公司";
      title.appendChild(company);
      const captured = isCapturedOpportunity(item);
      if (captured) {
        const state = document.createElement("span");
        state.className = "capture-state is-success";
        state.textContent = "已在进度表";
        title.appendChild(state);
      }
      content.appendChild(title);

      const location = document.createElement("p");
      location.className = "opportunity-location";
      location.textContent = item.location || "未填写城市";
      content.appendChild(location);
      row.appendChild(content);
      return row;
    }

    function renderOpportunityEmpty(message) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = message;
      return empty;
    }

    function renderTable(table) {
      tableHead.replaceChildren();
      tableBody.replaceChildren();
      tableCount.textContent = `${table.rows.length} 行`;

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

    function isCapturedOpportunity(item) {
      const company = normalize(item.company);
      if (!company || !currentTable.headers.length) return false;
      return currentTable.rows.some(values => normalize(valueByHeader(currentTable.headers, values, "公司")) === company);
    }

    function rowIdentity(headers, values, index) {
      return `${index}:${valueByHeader(headers, values, "公司")}:${valueByHeader(headers, values, "岗位")}`;
    }

    function normalize(value) {
      return String(value || "").toLowerCase().replace(/\\s+/g, "");
    }

    function setStatus(message, label, stateClass) {
      statusEl.textContent = message;
      statusPill.textContent = label;
      statusPill.className = "status-pill";
      if (stateClass) statusPill.classList.add(stateClass);
    }

    button.addEventListener("click", syncNow);
    progressTab.addEventListener("click", () => showTab("progress"));
    opportunitiesTab.addEventListener("click", () => showTab("opportunities"));
    opportunitySearch.addEventListener("input", renderOpportunities);
    loadDashboard().catch(error => {
      setStatus(error.message, "失败", "is-error");
    });
  </script>
</body>
</html>
"""
