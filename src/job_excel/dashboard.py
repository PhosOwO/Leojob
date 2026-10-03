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
from job_excel.jd_categories import category_payload, read_jd_categories, regenerate_jd_categories
from job_excel.models import ExcelColumns
from job_excel.resume_category_advice import generate_category_advice
from job_excel.resume_jd import read_job_digests
from job_excel.resume_llm import ResumeLlmError


DEFAULT_HEADERS = ["公司", "岗位", "官网进度", "上次同步", "同步状态"]


def run_dashboard_from_args(args: argparse.Namespace) -> None:
    excel_path = args.excel.resolve()
    sessions_path = args.sessions.resolve()
    captures_dir = args.captures_dir.resolve()
    jd_matches_path = args.jd_matches.resolve()
    jd_categories_path = args.jd_categories.resolve()
    llm_config_path = args.llm_config.resolve()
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
        jd_categories_path=jd_categories_path,
        llm_config_path=llm_config_path,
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
    jd_categories_path: Path,
    llm_config_path: Path,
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
            if route == "/api/jd/categories":
                self._send_json(200, {"ok": True, "categories": read_categories(jd_matches_path, jd_categories_path)})
                return
            if route == "/health":
                self._send_json(200, {"ok": True})
                return
            self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self) -> None:
            route = urlparse(self.path).path
            if route not in {"/api/sync", "/api/jd/categories/regenerate", "/api/resume/category-advice"}:
                self._send_json(404, {"ok": False, "error": "not found"})
                return

            if self.client_address[0] not in {"127.0.0.1", "::1"}:
                self._send_json(403, {"ok": False, "error": "local requests only"})
                return

            if route == "/api/jd/categories/regenerate":
                try:
                    categories = regenerate_jd_categories(
                        jd_matches_path=jd_matches_path,
                        categories_path=jd_categories_path,
                        llm_config_path=llm_config_path,
                    )
                    jobs = read_job_digests(jd_matches_path)
                    self._send_json(200, {"ok": True, "categories": [category_payload(item, jobs) for item in categories]})
                except ResumeLlmError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if route == "/api/resume/category-advice":
                try:
                    payload = self._read_json_body()
                    category_id = str(payload.get("category_id") or "").strip()
                    resume_text = str(payload.get("resume_text") or "").strip()
                    if not category_id:
                        self._send_json(400, {"ok": False, "error": "请选择岗位分类。"})
                        return
                    if not resume_text:
                        self._send_json(400, {"ok": False, "error": "请粘贴简历内容。"})
                        return
                    result = generate_category_advice(
                        category_id=category_id,
                        resume_text=resume_text,
                        jd_matches_path=jd_matches_path,
                        categories_path=jd_categories_path,
                        llm_config_path=llm_config_path,
                    )
                    self._send_json(200, {"ok": True, **result})
                except ResumeLlmError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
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

        def _read_json_body(self) -> dict[str, object]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}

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


def read_categories(jd_matches_path: Path, jd_categories_path: Path) -> list[dict[str, object]]:
    jobs = read_job_digests(jd_matches_path)
    categories = read_jd_categories(jd_categories_path)
    return [category_payload(category, jobs) for category in categories]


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
    #syncButton[hidden] {
      display: none;
    }
    .status-bar {
      position: fixed;
      left: 50%;
      top: 20px;
      z-index: 20;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 12px;
      width: fit-content;
      max-width: min(520px, calc(100vw - 32px));
      min-height: 38px;
      margin: 0;
      padding: 9px 14px;
      border: 1px solid var(--panel-border);
      border-radius: var(--pico-border-radius);
      background: var(--panel-bg);
      box-shadow: 0 10px 24px rgba(24, 32, 38, 0.12);
      opacity: 0;
      pointer-events: none;
      transform: translate(-50%, -8px);
      transition: opacity 0.18s ease, transform 0.18s ease;
    }
    .status-bar.is-visible {
      opacity: 1;
      transform: translate(-50%, 0);
    }
    #status {
      margin: 0;
      color: #24313a;
      font-size: 14px;
      line-height: 1.4;
    }
    .status-pill {
      display: none;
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
    .resume-body {
      display: grid;
      grid-template-columns: 300px minmax(0, 1fr);
      gap: 16px;
      padding: 16px 18px 18px;
    }
    .resume-sidebar,
    .resume-main {
      min-width: 0;
    }
    .resume-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      margin-bottom: 12px;
    }
    .resume-actions button,
    .resume-input-actions button,
    .resume-toolbar button {
      width: auto;
      min-height: 34px;
      margin: 0;
      padding: 0 12px;
      font-size: 13px;
    }
    .category-list,
    .advice-sections {
      display: grid;
      gap: 10px;
    }
    .category-item,
    .advice-item,
    .parsed-block {
      border: 1px solid #e1e8ef;
      border-radius: var(--pico-border-radius);
      background: #fff;
      padding: 12px;
    }
    .category-item {
      cursor: pointer;
    }
    .category-item[aria-selected="true"] {
      border-color: #9cc7d4;
      background: #f3fafc;
    }
    .category-item h3,
    .advice-item h3,
    .parsed-block h3 {
      margin: 0 0 6px;
      font-size: 14px;
      line-height: 1.4;
    }
    .category-item p,
    .advice-item p,
    .parsed-block p {
      margin: 0;
      color: var(--muted-text);
      font-size: 13px;
      line-height: 1.55;
    }
    .jd-mini-list {
      margin: 8px 0 0;
      padding-left: 18px;
      color: #40535f;
      font-size: 13px;
      line-height: 1.45;
    }
    .resume-toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }
    .resume-file-panel {
      display: grid;
      gap: 10px;
      padding: 14px;
      margin-bottom: 14px;
      border: 1px solid #e1e8ef;
      border-radius: var(--pico-border-radius);
      background: #fff;
    }
    .resume-file-name {
      margin: 0;
      color: var(--muted-text);
      font-size: 13px;
    }
    #resumeFile {
      display: none;
    }
    #deleteResumeButton {
      border-color: #e6b7b7;
      background: var(--danger-bg);
      color: var(--danger-text);
    }
    #deleteResumeButton:hover {
      border-color: #d78f8f;
      background: #f9dada;
    }
    .decision-pill {
      display: inline-flex;
      width: fit-content;
      border-radius: 999px;
      padding: 4px 9px;
      margin-bottom: 8px;
      font-size: 13px;
      font-weight: 700;
    }
    .decision-pill.recommend {
      background: var(--success-bg);
      color: var(--success-text);
    }
    .decision-pill.revise {
      background: var(--warning-bg);
      color: var(--warning-text);
    }
    .advice-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }
    .annotation-workspace {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 340px;
      gap: 18px;
      align-items: start;
    }
    .annotation-layout {
      display: grid;
      gap: 10px;
    }
    .annotation-toolbar {
      display: flex;
      align-items: center;
      justify-content: flex-end;
      gap: 4px;
    }
    .annotation-toolbar button {
      width: auto;
      min-width: 28px;
      height: 28px;
      min-height: 28px;
      margin: 0;
      padding: 0 8px;
      border-radius: 6px;
      border-color: #d8e0e7;
      background: #fff;
      color: #3f4f5b;
      font-size: 15px;
      font-weight: 700;
      line-height: 26px;
      box-shadow: none;
    }
    .annotation-toolbar button[aria-current="page"] {
      border-color: #2f80ed;
      background: #2f80ed;
      color: #fff;
    }
    .page-ellipsis {
      min-width: 18px;
      color: var(--muted-text);
      font-size: 13px;
      text-align: center;
    }
    .comment-list {
      display: grid;
      gap: 8px;
    }
    .resume-paper {
      display: block;
      border: 1px solid #e7ebf0;
      border-radius: 8px;
      background: #fff;
      padding: 24px 32px;
      min-height: 420px;
      box-shadow: 0 10px 28px rgba(31, 41, 55, 0.06);
    }
    .resume-page-header {
      display: flex;
      align-items: center;
      margin-bottom: 18px;
      padding-bottom: 12px;
      border-bottom: 1px solid #edf1f5;
    }
    .resume-page-title {
      display: grid;
      gap: 4px;
    }
    .resume-page-title h3 {
      margin: 0;
      color: #1f2933;
      font-size: 18px;
      line-height: 1.35;
      font-weight: 700;
    }
    .page-nav {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .page-nav button {
      width: 30px;
      min-width: 30px;
      min-height: 30px;
      margin: 0;
      padding: 0;
      border-color: #d8e0e7;
      background: #fff;
      color: #3f4f5b;
      border-radius: 999px;
      font-weight: 700;
      box-shadow: none;
    }
    .page-index {
      min-width: 36px;
      color: var(--muted-text);
      font-size: 13px;
      text-align: center;
    }
    .resume-doc-section {
      position: relative;
      padding: 4px 0 10px;
    }
    .comment-card {
      border: 1px solid #e5eaf0;
      border-radius: 8px;
      background: #fff;
      padding: 12px;
    }
    .comment-list .comment-card {
      cursor: pointer;
      transition: border-color 0.16s ease, box-shadow 0.16s ease;
    }
    .comment-list .comment-card:hover {
      border-color: #b8d5df;
      box-shadow: 0 6px 18px rgba(30, 44, 52, 0.08);
    }
    .resume-doc-section.is-active {
      background: transparent;
    }
    .comment-title-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .resume-doc-section h3,
    .comment-card h3 {
      margin: 0;
      font-size: 14px;
      line-height: 1.4;
    }
    .resume-doc-text {
      margin: 0;
      color: #26323b;
      font-size: 14px;
      line-height: 1.78;
    }
    .resume-doc-text p,
    .resume-doc-text ul,
    .resume-doc-text ol {
      margin: 8px 0;
    }
    .resume-doc-text ul,
    .resume-doc-text ol {
      padding-left: 20px;
    }
    .resume-doc-text li {
      margin: 5px 0;
    }
    .resume-doc-text strong,
    .quote-highlight strong {
      color: #1f2933;
      font-weight: 700;
    }
    .resume-doc-text h4 {
      margin: 16px 0 8px;
      color: #1f2933;
      font-size: 15px;
      line-height: 1.45;
    }
    .comment-panel {
      position: sticky;
      top: 76px;
      border: 0;
      background: transparent;
      padding: 0;
      box-shadow: none;
    }
    .section-subtitle,
    .comment-summary,
    .comment-detail {
      margin: 6px 0 0;
      color: var(--muted-text);
      font-size: 13px;
      line-height: 1.55;
    }
    .comment-count,
    .comment-badge {
      flex: 0 0 auto;
      border-radius: 999px;
      padding: 3px 8px;
      background: var(--soft-bg);
      color: #40535f;
      font-size: 12px;
      font-weight: 700;
    }
    .comment-marker {
      position: absolute;
      top: 8px;
      right: 0;
      width: 28px;
      min-width: 28px;
      height: 28px;
      min-height: 28px;
      margin: 0;
      padding: 0;
      border-radius: 999px;
      border: 1px solid #b8d5df;
      background: #f3fafc;
      color: #155e75;
      font-size: 12px;
      font-weight: 700;
      line-height: 26px;
      box-shadow: none;
    }
    .comment-marker.is-muted {
      border-color: #d7dde3;
      background: #f2f4f6;
      color: #7a8790;
    }
    .quote-highlight {
      background: #fff4c2;
      border-bottom: 2px solid #f3c84b;
      border-radius: 2px;
      padding: 1px 2px;
    }
    .comment-index {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 22px;
      min-width: 22px;
      height: 22px;
      border-radius: 999px;
      background: #2f80ed;
      color: #fff;
      font-size: 12px;
      font-weight: 700;
    }
    .comment-badge.must {
      background: var(--danger-bg);
      color: var(--danger-text);
    }
    .comment-badge.should {
      background: var(--warning-bg);
      color: var(--warning-text);
    }
    .comment-badge.optional {
      background: var(--soft-bg);
      color: #40535f;
    }
    .comment-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 10px;
    }
    .comment-actions button {
      width: auto;
      min-height: 30px;
      margin: 0;
      padding: 0 10px;
      font-size: 12px;
    }
    .comment-actions button.icon-action {
      width: 30px;
      min-width: 30px;
      padding: 0;
      font-weight: 700;
    }
    .comment-card.is-done,
    .comment-card.is-ignored {
      opacity: 0.62;
    }
    .comment-meta {
      display: flex;
      align-items: center;
      gap: 8px;
      margin-bottom: 8px;
    }
    .comment-section-label {
      margin: 12px 0 4px;
      color: #6b7a86;
      font-size: 12px;
      font-weight: 700;
    }
    .comment-bullets {
      margin: 4px 0 0;
      padding-left: 18px;
      color: #33434f;
      font-size: 13px;
      line-height: 1.6;
    }
    .rewrite-block {
      margin: 6px 0 0;
      padding: 10px 12px;
      border-left: 3px solid #8bb8ff;
      border-radius: 6px;
      background: #f5f9ff;
      color: #253746;
      font-size: 13px;
      line-height: 1.65;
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
      .panel-header {
        flex-direction: column;
      }
      .opportunity-toolbar {
        grid-template-columns: 1fr;
      }
      .resume-body,
      .advice-grid,
      .annotation-workspace {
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
      <button id="resumeTab" class="view-tab" type="button" role="tab" aria-selected="false" aria-controls="resumePanel">简历分析</button>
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
    <section id="resumePanel" class="dashboard-panel tab-panel" aria-labelledby="resumeTab" role="tabpanel" hidden>
      <div class="panel-header">
        <div>
          <h2>简历分析</h2>
        </div>
      </div>
      <div class="resume-body">
        <aside class="resume-sidebar">
          <div class="resume-actions">
            <button id="refreshCategoriesButton" type="button">刷新</button>
          </div>
          <div id="categoryList" class="category-list"></div>
        </aside>
        <section class="resume-main">
          <div class="resume-file-panel">
            <input id="resumeFile" type="file" accept=".txt,.md,text/plain,text/markdown">
            <p id="resumeFileName" class="resume-file-name">未选择文件</p>
            <div class="resume-toolbar">
              <button id="uploadResumeButton" type="button">上传</button>
              <button id="generateAdviceButton" type="button">简历分析</button>
              <button id="deleteResumeButton" type="button">重置</button>
            </div>
          </div>
          <div id="adviceOutput" class="advice-sections"></div>
        </section>
      </div>
    </section>
  </main>
  <script>
    const ADVICE_CACHE_KEY = "jobExcelResumeAdvice.v3";
    const statusEl = document.querySelector("#status");
    const statusPill = document.querySelector("#statusPill");
    const button = document.querySelector("#syncButton");
    const progressTab = document.querySelector("#progressTab");
    const opportunitiesTab = document.querySelector("#opportunitiesTab");
    const resumeTab = document.querySelector("#resumeTab");
    const progressPanel = document.querySelector("#progressPanel");
    const opportunitiesPanel = document.querySelector("#opportunitiesPanel");
    const resumePanel = document.querySelector("#resumePanel");
    const opportunityCount = document.querySelector("#opportunityCount");
    const opportunitySummary = document.querySelector("#opportunitySummary");
    const opportunitySearch = document.querySelector("#opportunitySearch");
    const industryTabs = document.querySelector("#industryTabs");
    const batchTabs = document.querySelector("#batchTabs");
    const opportunityList = document.querySelector("#opportunityList");
    const tableCount = document.querySelector("#tableCount");
    const tableHead = document.querySelector("#tableHead");
    const tableBody = document.querySelector("#tableBody");
    const refreshCategoriesButton = document.querySelector("#refreshCategoriesButton");
    const resumeCategoryCount = document.querySelector("#resumeCategoryCount");
    const categoryList = document.querySelector("#categoryList");
    const resumeFile = document.querySelector("#resumeFile");
    const resumeFileName = document.querySelector("#resumeFileName");
    const uploadResumeButton = document.querySelector("#uploadResumeButton");
    const generateAdviceButton = document.querySelector("#generateAdviceButton");
    const deleteResumeButton = document.querySelector("#deleteResumeButton");
    const adviceOutput = document.querySelector("#adviceOutput");
    let jdMatches = [];
    let opportunities = [];
    let jdCategories = [];
    let activeCategoryId = "";
    let expandedCategoryId = "";
    let activeAnchorId = "";
    let activeCommentId = "";
    let uploadedResumeText = "";
    let adviceCache = loadAdviceCache();
    let industryCounts = [];
    let activeIndustry = "全部";
    let batchTypes = [];
    let activeBatch = "全部批次";
    let currentTable = { headers: [], rows: [] };
    let expandedKey = "";
    let statusTimer = 0;

    function showTab(name) {
      const showingProgress = name === "progress";
      const showingOpportunities = name === "opportunities";
      const showingResume = name === "resume";
      progressTab.setAttribute("aria-selected", String(showingProgress));
      opportunitiesTab.setAttribute("aria-selected", String(showingOpportunities));
      resumeTab.setAttribute("aria-selected", String(showingResume));
      progressPanel.hidden = !showingProgress;
      opportunitiesPanel.hidden = !showingOpportunities;
      resumePanel.hidden = !showingResume;
      button.hidden = !showingProgress;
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
      await loadCategories();
    }

    async function loadCategories() {
      const response = await fetch("/api/jd/categories");
      const result = await response.json();
      if (!result.ok) throw new Error(result.error || "岗位分类读取失败");
      jdCategories = result.categories || [];
      if (!activeCategoryId && jdCategories.length) activeCategoryId = jdCategories[0].id;
      renderCategories();
    }

    async function refreshCategories() {
      refreshCategoriesButton.disabled = true;
      setStatus("正在刷新", "分析中", "");
      try {
        const response = await fetch("/api/jd/categories/regenerate", { method: "POST" });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "岗位分类生成失败");
        jdCategories = result.categories || [];
        activeCategoryId = jdCategories[0]?.id || "";
        renderCategories();
        setStatus("已刷新", "已刷新", "is-success");
      } catch (error) {
        setStatus(error.message, "失败", "is-error");
      } finally {
        refreshCategoriesButton.disabled = false;
      }
    }

    async function generateAdvice() {
      if (!activeCategoryId) {
        setStatus("请先选择或刷新岗位分类", "待选择", "is-warning");
        return;
      }
      const categoryId = activeCategoryId;
      const category = jdCategories.find(item => item.id === categoryId);
      const text = uploadedResumeText.trim();
      if (!text) {
        setStatus("请先上传简历文件", "待上传", "is-warning");
        return;
      }
      generateAdviceButton.disabled = true;
      adviceOutput.replaceChildren(renderAdviceEmpty("制作中..."));
      setStatus("正在分析", "生成中", "");
      try {
        const response = await fetch("/api/resume/category-advice", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ category_id: categoryId, resume_text: text }),
        });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "建议生成失败");
        result.advice.category_id = categoryId;
        result.advice.category_label = category?.label || "";
        adviceCache[categoryId] = {
          category_id: categoryId,
          category_label: category?.label || "",
          advice: result.advice,
          saved_at: new Date().toISOString(),
        };
        saveAdviceCache();
        activeAnchorId = "";
        activeCommentId = "";
        if (activeCategoryId === categoryId) {
          renderAdvice(result.advice);
          setStatus("分析完成", "已生成", "is-success");
        } else {
          setStatus("分析已暂存", "已生成", "is-success");
        }
      } catch (error) {
        if (activeCategoryId === categoryId) {
          adviceOutput.replaceChildren(renderAdviceEmpty(error.message));
        }
        setStatus(error.message, "失败", "is-error");
      } finally {
        generateAdviceButton.disabled = false;
      }
    }

    function renderCategories() {
      categoryList.replaceChildren();
      if (!jdCategories.length) {
        categoryList.appendChild(renderAdviceEmpty("还没有岗位分类，点击刷新分类。"));
        return;
      }
      for (const category of jdCategories) {
        const item = document.createElement("article");
        item.className = "category-item";
        item.setAttribute("aria-selected", String(category.id === activeCategoryId));
        item.tabIndex = 0;
        item.addEventListener("click", () => {
          activeCategoryId = category.id;
          expandedCategoryId = expandedCategoryId === category.id ? "" : category.id;
          activeAnchorId = "";
          activeCommentId = "";
          renderCategories();
          renderCachedAdvice();
        });
        const title = document.createElement("h3");
        title.textContent = category.label;
        item.appendChild(title);
        if (expandedCategoryId === category.id) {
          const summary = document.createElement("p");
          summary.textContent = category.summary || "暂无描述";
          item.appendChild(summary);
        }
        categoryList.appendChild(item);
      }
      renderCachedAdvice();
    }

    function renderCachedAdvice() {
      const cached = adviceCache[activeCategoryId];
      if (!cached || cached.category_id !== activeCategoryId || cached.advice?.category_id !== activeCategoryId) {
        adviceOutput.replaceChildren();
        return;
      }
      renderAdvice(cached.advice);
    }

    function renderAdvice(advice) {
      adviceOutput.replaceChildren();
      if (!advice) {
        adviceOutput.appendChild(renderAdviceEmpty("没有生成建议。"));
        return;
      }
      const sections = advice.sections || [];
      const comments = advice.comments || [];
      const visibleComments = comments.filter(comment => !isHiddenResumeSection(sections.find(section => section.anchor_id === comment.anchor_id)));
      const annotatedSections = sections.filter(section =>
        !isHiddenResumeSection(section) && visibleComments.some(comment => comment.anchor_id === section.anchor_id)
      );
      if (!annotatedSections.some(section => section.anchor_id === activeAnchorId)) {
        activeAnchorId = annotatedSections[0]?.anchor_id || "";
        activeCommentId = "";
      }
      if (activeCommentId && !visibleComments.some(comment => comment.id === activeCommentId && comment.anchor_id === activeAnchorId)) {
        activeCommentId = "";
      }

      const decision = advice.delivery_decision || {};
      const overview = document.createElement("article");
      overview.className = "advice-item";
      const pill = document.createElement("span");
      pill.className = `decision-pill ${decision.decision === "recommend_apply" ? "recommend" : "revise"}`;
      pill.textContent = decision.label || "建议修改";
      overview.appendChild(pill);
      const title = document.createElement("h3");
      title.textContent = cleanSuggestedName(advice.resume_version?.suggested_name || "方向简历建议");
      overview.appendChild(title);
      appendParagraph(overview, advice.resume_version?.reason || decision.reason || advice.resume_version?.positioning || "");
      adviceOutput.appendChild(overview);

      const pageIndex = Math.max(0, annotatedSections.findIndex(section => section.anchor_id === activeAnchorId));
      const layout = document.createElement("section");
      layout.className = "annotation-layout";
      layout.appendChild(renderPageNav(advice, annotatedSections, pageIndex));
      const workspace = document.createElement("section");
      workspace.className = "annotation-workspace";
      workspace.appendChild(renderResumePaper(annotatedSections, visibleComments, pageIndex));
      workspace.appendChild(renderCommentPanel(advice, annotatedSections, visibleComments));
      layout.appendChild(workspace);
      adviceOutput.appendChild(layout);
    }

    function renderResumePaper(annotatedSections, comments, pageIndex) {
      const block = document.createElement("article");
      block.className = "resume-paper";
      if (!annotatedSections.length) {
        appendParagraph(block, "暂无批注页");
        return block;
      }
      const section = annotatedSections[pageIndex] || annotatedSections[0];
      const sectionComments = comments.filter(comment => comment.anchor_id === section.anchor_id);

      const header = document.createElement("div");
      header.className = "resume-page-header";
      const titleBlock = document.createElement("div");
      titleBlock.className = "resume-page-title";
      const heading = document.createElement("h3");
      heading.textContent = sectionDisplayTitle(section);
      titleBlock.appendChild(heading);
      if (section.subtitle) {
        const subtitle = document.createElement("p");
        subtitle.className = "section-subtitle";
        subtitle.textContent = section.subtitle;
        titleBlock.appendChild(subtitle);
      }
      header.appendChild(titleBlock);
      block.appendChild(header);

      const card = document.createElement("section");
      card.className = "resume-doc-section is-active";
      card.appendChild(renderResumeMarkdown(section.raw_text || "", sectionComments));
      block.appendChild(card);
      return block;
    }

    function renderPageNav(advice, annotatedSections, pageIndex) {
      const nav = document.createElement("div");
      nav.className = "annotation-toolbar";
      if (!annotatedSections.length) return nav;
      const prev = renderSmallButton("‹", () => {
        const target = annotatedSections[Math.max(0, pageIndex - 1)];
        activeAnchorId = target.anchor_id;
        activeCommentId = "";
        renderAdvice(advice);
      }, "上一页");
      prev.disabled = pageIndex <= 0;
      nav.appendChild(prev);
      for (const item of pageItems(pageIndex, annotatedSections.length)) {
        if (item === "ellipsis") {
          const ellipsis = document.createElement("span");
          ellipsis.className = "page-ellipsis";
          ellipsis.textContent = "...";
          nav.appendChild(ellipsis);
          continue;
        }
        const pageButton = renderSmallButton(String(item + 1), () => {
          activeAnchorId = annotatedSections[item].anchor_id;
          activeCommentId = "";
          renderAdvice(advice);
        }, `第 ${item + 1} 页`);
        if (item === pageIndex) pageButton.setAttribute("aria-current", "page");
        nav.appendChild(pageButton);
      }
      const next = renderSmallButton("›", () => {
        const target = annotatedSections[Math.min(annotatedSections.length - 1, pageIndex + 1)];
        activeAnchorId = target.anchor_id;
        activeCommentId = "";
        renderAdvice(advice);
      }, "下一页");
      next.disabled = pageIndex >= annotatedSections.length - 1;
      nav.appendChild(next);
      return nav;
    }

    function pageItems(current, total) {
      if (total <= 7) return Array.from({ length: total }, (_item, index) => index);
      const pages = new Set([0, total - 1, current - 1, current, current + 1]);
      if (current <= 2) {
        pages.add(1);
        pages.add(2);
        pages.add(3);
      }
      if (current >= total - 3) {
        pages.add(total - 2);
        pages.add(total - 3);
        pages.add(total - 4);
      }
      const sorted = [...pages].filter(index => index >= 0 && index < total).sort((a, b) => a - b);
      const result = [];
      for (const page of sorted) {
        if (result.length && page - result[result.length - 1] > 1) result.push("ellipsis");
        result.push(page);
      }
      return result;
    }

    function renderCommentPanel(advice, annotatedSections, comments) {
      const block = document.createElement("article");
      block.className = "advice-item comment-panel";
      const activeSection = annotatedSections.find(section => section.anchor_id === activeAnchorId);
      const pageComments = activeSection
        ? comments.filter(comment => comment.anchor_id === activeSection.anchor_id)
        : [];
      const activeIndex = pageComments.findIndex(comment => comment.id === activeCommentId);
      const active = activeIndex >= 0 ? pageComments[activeIndex] : null;
      if (active) {
        const row = document.createElement("div");
        row.className = "comment-title-row";
        const title = document.createElement("h3");
        title.textContent = "批注";
        row.appendChild(title);
        row.appendChild(renderSmallButton("全部", () => {
          activeCommentId = "";
          renderAdvice(advice);
        }, "查看全部批注"));
        block.appendChild(row);
        block.appendChild(renderCommentCard(advice, active, activeIndex + 1));
        return block;
      }

      const title = document.createElement("h3");
      title.textContent = "批注";
      block.appendChild(title);
      if (!pageComments.length) {
        appendParagraph(block, "暂无批注");
        return block;
      }
      const list = document.createElement("div");
      list.className = "comment-list";
      for (const [index, comment] of pageComments.entries()) {
        const item = document.createElement("div");
        item.className = "comment-card";
        if (comment.status === "done") item.classList.add("is-done");
        if (comment.status === "ignored") item.classList.add("is-ignored");
        item.addEventListener("click", () => {
          activeAnchorId = comment.anchor_id;
          activeCommentId = comment.id;
          renderAdvice(advice);
        });
        const row = document.createElement("div");
        row.className = "comment-title-row";
        const meta = document.createElement("div");
        meta.className = "comment-meta";
        meta.appendChild(renderCommentIndex(index + 1));
        const heading = document.createElement("h3");
        heading.textContent = comment.title || "批注";
        meta.appendChild(heading);
        row.appendChild(meta);
        const badge = document.createElement("span");
        badge.className = `comment-badge ${comment.priority || "should"}`;
        badge.textContent = priorityLabel(comment.priority);
        row.appendChild(badge);
        item.appendChild(row);
        appendParagraphWithClass(item, comment.summary || "", "comment-summary");
        list.appendChild(item);
      }
      block.appendChild(list);
      return block;
    }

    function renderCommentCard(advice, comment, index = 1) {
      const card = document.createElement("div");
      card.className = "comment-card";
      if (comment.status === "done") card.classList.add("is-done");
      if (comment.status === "ignored") card.classList.add("is-ignored");

      const row = document.createElement("div");
      row.className = "comment-title-row";
      const meta = document.createElement("div");
      meta.className = "comment-meta";
      meta.appendChild(renderCommentIndex(index));
      const heading = document.createElement("h3");
      heading.textContent = comment.title || "批注";
      meta.appendChild(heading);
      row.appendChild(meta);
      const badge = document.createElement("span");
      badge.className = `comment-badge ${comment.priority || "should"}`;
      badge.textContent = priorityLabel(comment.priority);
      row.appendChild(badge);
      card.appendChild(row);

      appendLabel(card, "问题");
      appendParagraphWithClass(card, comment.summary || "", "comment-summary");
      if ((comment.actions || []).length) {
        appendLabel(card, "建议");
        card.appendChild(renderBulletList(comment.actions || []));
      }
      if (comment.rewrite?.suggested) {
        appendLabel(card, "建议改写");
        const rewrite = document.createElement("div");
        rewrite.className = "rewrite-block";
        rewrite.textContent = comment.rewrite.suggested;
        card.appendChild(rewrite);
      }
      if (comment.details?.risk) {
        appendLabel(card, "风险");
        appendParagraphWithClass(card, comment.details.risk, "comment-detail");
      }

      const actions = document.createElement("div");
      actions.className = "comment-actions";
      if (comment.rewrite?.suggested) {
        actions.appendChild(renderSmallButton("复制改写", () => copyText(comment.rewrite.suggested), "复制改写"));
      }
      actions.appendChild(renderSmallButton("✓", () => updateCommentStatus(advice, comment.id, "done"), "解决", "icon-action"));
      actions.appendChild(renderSmallButton("×", () => updateCommentStatus(advice, comment.id, "ignored"), "忽略", "icon-action"));
      card.appendChild(actions);
      return card;
    }

    function renderSmallButton(label, onClick, title = "", className = "") {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      if (title) button.title = title;
      if (className) button.className = className;
      button.addEventListener("click", onClick);
      return button;
    }

    function updateCommentStatus(advice, commentId, status) {
      for (const comment of advice.comments || []) {
        if (comment.id === commentId) comment.status = status;
      }
      if (adviceCache[activeCategoryId]) {
        adviceCache[activeCategoryId].advice = advice;
        saveAdviceCache();
      }
      renderAdvice(advice);
    }

    function cleanSuggestedName(name) {
      return String(name || "")
        .replace(/^[\u4e00-\u9fa5]{2,4}\\s*[-—|｜]\\s*/, "")
        .replace(/^[\u4e00-\u9fa5]{2,4}\\s+/, "")
        .trim() || "方向简历建议";
    }

    function sectionDisplayTitle(section) {
      const title = String(section?.title || "未命名段落");
      if (section?.kind === "internship_project" || section?.kind === "internship") {
        return title.split(/\\s+-\\s+/)[0] || title;
      }
      return title;
    }

    function isHiddenResumeSection(section) {
      return !section || section.kind === "basic" || section.anchor_id === "basic:info";
    }

    function renderCommentIndex(value) {
      const marker = document.createElement("span");
      marker.className = "comment-index";
      marker.textContent = String(value);
      return marker;
    }

    function appendLabel(parent, text) {
      const label = document.createElement("p");
      label.className = "comment-section-label";
      label.textContent = text;
      parent.appendChild(label);
    }

    function renderBulletList(items) {
      const list = document.createElement("ul");
      list.className = "comment-bullets";
      for (const item of items) {
        const li = document.createElement("li");
        li.textContent = item;
        list.appendChild(li);
      }
      return list;
    }

    function renderResumeMarkdown(text, comments) {
      const container = document.createElement("div");
      container.className = "resume-doc-text";
      const normalized = unescapeMarkdown(text);
      const normalizedComments = (comments || []).map(comment => ({
        ...comment,
        target_quote: unescapeMarkdown(comment.target_quote || ""),
      }));
      const lines = normalized.split(/\\r?\\n/);
      let list = null;
      let listType = "";
      const closeList = () => {
        if (list) {
          container.appendChild(list);
          list = null;
          listType = "";
        }
      };
      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed) {
          closeList();
          continue;
        }
        const heading = trimmed.match(/^#{1,4}\\s+(.+)$/);
        if (heading) {
          closeList();
          const h = document.createElement("h4");
          h.appendChild(renderHighlightedText(heading[1], normalizedComments));
          container.appendChild(h);
          continue;
        }
        const bullet = trimmed.match(/^[-*]\\s+(.+)$/);
        if (bullet) {
          if (!list || listType !== "ul") {
            closeList();
            list = document.createElement("ul");
            listType = "ul";
          }
          const li = document.createElement("li");
          li.appendChild(renderHighlightedText(bullet[1], normalizedComments));
          list.appendChild(li);
          continue;
        }
        const ordered = trimmed.match(/^\\d+[.)]\\s+(.+)$/);
        if (ordered) {
          if (!list || listType !== "ol") {
            closeList();
            list = document.createElement("ol");
            listType = "ol";
          }
          const li = document.createElement("li");
          li.appendChild(renderHighlightedText(ordered[1], normalizedComments));
          list.appendChild(li);
          continue;
        }
        closeList();
        const p = document.createElement("p");
        p.appendChild(renderHighlightedText(trimmed, normalizedComments));
        container.appendChild(p);
      }
      closeList();
      if (!container.childNodes.length) appendParagraph(container, "暂无原文");
      return container;
    }

    function unescapeMarkdown(text) {
      return String(text || "").replace(/\\\\([\\-*_[\\]()`])/g, "$1");
    }

    function renderHighlightedText(text, comments) {
      const fragment = document.createDocumentFragment();
      const quotes = [...new Set((comments || []).map(comment => comment.target_quote).filter(Boolean))]
        .filter(quote => text.includes(quote))
        .sort((a, b) => text.indexOf(a) - text.indexOf(b));
      let cursor = 0;
      for (const quote of quotes) {
        const matchIndex = text.indexOf(quote, cursor);
        if (matchIndex < 0) continue;
        const bounds = expandHighlightBounds(text, matchIndex, matchIndex + quote.length);
        appendInlineMarkdown(fragment, text.slice(cursor, bounds.start));
        const mark = document.createElement("span");
        mark.className = "quote-highlight";
        appendInlineMarkdown(mark, text.slice(bounds.start, bounds.end));
        fragment.appendChild(mark);
        cursor = bounds.end;
      }
      appendInlineMarkdown(fragment, text.slice(cursor));
      return fragment;
    }

    function expandHighlightBounds(text, start, end) {
      const open = text.lastIndexOf("**", start);
      const close = text.indexOf("**", end);
      if (open < 0 || close < 0) return { start, end };
      const delimitersBeforeOpen = (text.slice(0, open).match(/\\*\\*/g) || []).length;
      if (delimitersBeforeOpen % 2 !== 0) return { start, end };
      const delimitersInside = (text.slice(open + 2, close).match(/\\*\\*/g) || []).length;
      if (delimitersInside !== 0) return { start, end };
      return { start: open, end: close + 2 };
    }

    function appendInlineMarkdown(parent, text) {
      let cursor = 0;
      while (cursor < text.length) {
        const start = text.indexOf("**", cursor);
        if (start < 0) {
          parent.appendChild(document.createTextNode(text.slice(cursor)));
          return;
        }
        const end = text.indexOf("**", start + 2);
        if (end < 0) {
          parent.appendChild(document.createTextNode(text.slice(cursor)));
          return;
        }
        if (start > cursor) {
          parent.appendChild(document.createTextNode(text.slice(cursor, start)));
        }
        const strong = document.createElement("strong");
        strong.textContent = text.slice(start + 2, end);
        parent.appendChild(strong);
        cursor = end + 2;
      }
    }

    async function copyText(text) {
      try {
        await navigator.clipboard.writeText(text);
        setStatus("已复制改写", "已复制", "is-success");
      } catch (_error) {
        setStatus("复制失败，请手动选择文本", "失败", "is-error");
      }
    }

    function priorityLabel(priority) {
      if (priority === "must") return "必改";
      if (priority === "optional") return "可选";
      return "建议";
    }

    function renderAdviceEmpty(message) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = message;
      return empty;
    }

    function appendParagraph(parent, text) {
      if (!text) return;
      const p = document.createElement("p");
      p.textContent = text;
      parent.appendChild(p);
    }

    function appendParagraphWithClass(parent, text, className) {
      if (!text) return;
      const p = document.createElement("p");
      p.className = className;
      p.textContent = text;
      parent.appendChild(p);
    }

    function loadAdviceCache() {
      try {
        localStorage.removeItem("jobExcelResumeAdvice.v1");
        localStorage.removeItem("jobExcelResumeAdvice.v2");
        const raw = localStorage.getItem(ADVICE_CACHE_KEY);
        const parsed = raw ? JSON.parse(raw) : {};
        if (!parsed || typeof parsed !== "object") return {};
        const clean = {};
        for (const [key, value] of Object.entries(parsed)) {
          if (value?.category_id === key && value?.advice?.category_id === key && isRenderableAdvice(value?.advice)) {
            clean[key] = value;
          }
        }
        return clean;
      } catch (_error) {
        return {};
      }
    }

    function saveAdviceCache() {
      try {
        localStorage.setItem(ADVICE_CACHE_KEY, JSON.stringify(adviceCache));
      } catch (_error) {
        setStatus("暂存失败", "暂存失败", "is-warning");
      }
    }

    function isRenderableAdvice(advice) {
      if (!advice || typeof advice !== "object") return false;
      if (!Array.isArray(advice.sections) || !Array.isArray(advice.comments)) return false;
      return advice.sections.every(section => section && typeof section.anchor_id === "string");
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
      statusEl.closest(".status-bar").classList.add("is-visible");
      window.clearTimeout(statusTimer);
      statusTimer = window.setTimeout(() => {
        statusEl.closest(".status-bar").classList.remove("is-visible");
      }, stateClass === "is-error" ? 5200 : 2800);
    }

    button.addEventListener("click", syncNow);
    progressTab.addEventListener("click", () => showTab("progress"));
    opportunitiesTab.addEventListener("click", () => showTab("opportunities"));
    resumeTab.addEventListener("click", () => showTab("resume"));
    opportunitySearch.addEventListener("input", renderOpportunities);
    refreshCategoriesButton.addEventListener("click", refreshCategories);
    uploadResumeButton.addEventListener("click", () => {
      resumeFile.click();
    });
    generateAdviceButton.addEventListener("click", generateAdvice);
    deleteResumeButton.addEventListener("click", () => {
      uploadedResumeText = "";
      resumeFile.value = "";
      resumeFileName.textContent = "未选择文件";
      if (activeCategoryId) {
        delete adviceCache[activeCategoryId];
        saveAdviceCache();
      }
      adviceOutput.replaceChildren();
      setStatus("已删除", "已删除", "is-success");
    });
    resumeFile.addEventListener("change", async () => {
      const file = resumeFile.files && resumeFile.files[0];
      if (!file) return;
      uploadedResumeText = await file.text();
      resumeFileName.textContent = file.name;
      setStatus("上传完成", "已读取", "is-success");
    });
    loadDashboard().catch(error => {
      setStatus(error.message, "失败", "is-error");
    });
  </script>
</body>
</html>
"""
