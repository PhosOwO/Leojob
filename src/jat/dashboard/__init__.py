from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlparse

from jat.dashboard.data import (
    read_categories,
    read_jd_matches,
    read_opportunities,
    read_table,
    run_sync,
    summary_to_payload,
    update_company_label,
)
from jat.dashboard.page import html_page
from jat.jd.categories import category_payload, regenerate_jd_categories
from jat.core.models import ExcelColumns
from jat.resume.category_advice import generate_category_advice
from jat.resume.job_digest import read_job_digests
from jat.resume.llm import ResumeLlmError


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
        server_version = "JobApplicationTrackerDashboard/0.1"

        def do_GET(self) -> None:
            route = urlparse(self.path).path
            if route != "/health" and not self._is_local_request():
                self._send_json(403, {"ok": False, "error": "local requests only"})
                return

            if route == "/":
                self._send_html(200, html_page())
                return
            if route == "/api/table":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "table": read_table(excel_path, sheet_name, sessions_path),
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
            if route not in {"/api/sync", "/api/table/company", "/api/table/query", "/api/jd/categories/regenerate", "/api/resume/category-advice"}:
                self._send_json(404, {"ok": False, "error": "not found"})
                return

            if not self._is_local_request():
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

            if route == "/api/table/company":
                try:
                    payload = self._read_json_body()
                    update_company_label(
                        excel_path=excel_path,
                        sheet_name=sheet_name,
                        row_index=int(payload.get("row_index", -1)),
                        company_label=str(payload.get("company_label") or ""),
                        columns=columns,
                    )
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "table": read_table(excel_path, sheet_name, sessions_path),
                            "jd_matches": read_jd_matches(jd_matches_path),
                        },
                    )
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if route == "/api/table/query":
                try:
                    payload = self._read_json_body()
                    record_uuid = str(payload.get("record_uuid") or "").strip()
                    table = read_table(excel_path, sheet_name, sessions_path)
                    try:
                        row_index = table["row_uuids"].index(record_uuid)
                    except (ValueError, AttributeError) as exc:
                        raise ValueError("找不到这条投递记录，请刷新页面后重试。") from exc
                    if not record_uuid or not table["query_enabled"][row_index]:
                        raise ValueError("该公司没有可用的主动查询配置。")
                    summary = run_sync(
                        excel_path=excel_path,
                        sheet_name=sheet_name,
                        sessions_path=sessions_path,
                        captures_dir=captures_dir,
                        columns=columns,
                        record_uuid=record_uuid,
                    )
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "summary": summary_to_payload(summary),
                            "table": read_table(excel_path, sheet_name, sessions_path),
                            "jd_matches": read_jd_matches(jd_matches_path),
                        },
                    )
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception as exc:
                    self._send_json(
                        500,
                        {
                            "ok": False,
                            "error": "查询失败",
                            "diagnostics_id": getattr(exc, "diagnostics_id", ""),
                            "diagnostics_saved": getattr(exc, "diagnostics_saved", False),
                        },
                    )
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
                        "table": read_table(excel_path, sheet_name, sessions_path),
                        "jd_matches": read_jd_matches(jd_matches_path),
                    },
                )
            except Exception as exc:
                # Reading a damaged/locked workbook again can mask the original failure.
                self._send_json(
                    500,
                    {
                        "ok": False,
                        "error": "同步失败",
                        "diagnostics_id": getattr(exc, "diagnostics_id", ""),
                        "diagnostics_saved": getattr(exc, "diagnostics_saved", False),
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

        def _is_local_request(self) -> bool:
            return _is_local_client_address(self.client_address[0])

        def _read_json_body(self) -> dict[str, object]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}

    return DashboardHandler


def _is_local_client_address(host: str) -> bool:
    try:
        address = ip_address(host)
    except ValueError:
        return host == "localhost"
    if address.is_loopback:
        return True
    if address.version == 6 and address.ipv4_mapped:
        return address.ipv4_mapped.is_loopback
    return False




