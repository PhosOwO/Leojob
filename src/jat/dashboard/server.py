from __future__ import annotations

import argparse
import base64
import binascii
import json
import mimetypes
import secrets
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from jat.dashboard.data import (
    read_categories,
    read_opportunities,
    read_database_table,
    sync_database,
    summary_to_payload,
    update_database_company_label,
)
from jat.capture.preview import preview_capture_directory
from jat.dashboard.page import STATIC_DIR, demo_home_page, index_page
from jat.dashboard.job_catalog import import_capture, read_catalog, sync_tencent_docs, update_favorite, update_industry_mappings, update_mark
from jat.dashboard.settings import read_api_settings, save_api_settings, test_api_connection
from jat.dashboard.demo_backend import DemoBackend
from jat.company import default_catalog, normalize_company_key
from jat.jd.categories import category_payload, regenerate_jd_categories
from jat.jd.manual_import import import_manual_jd
from jat.resume.category_advice import generate_category_advice
from jat.resume.checks import run_resume_checks
from jat.resume.studio import render_paper
from jat.resume.jd_match import match_job_description, match_job_digests
from jat.resume.job_digest import find_job_digest, read_job_digests
from jat.resume.llm import ResumeLlmError
from jat.resume.documents import ResumeDocumentError, export_resume_document, import_resume_document_full
from jat.resume.skills import delete_skill, list_skills, save_skill
from jat.storage import application_change_event_cursor, application_change_events_after, applications_as_matches, archive_application, create_job_application_intent, job_application_companies, job_application_links, job_intent_states, link_job_application, update_job_application_intent


def run_dashboard_from_args(args: argparse.Namespace) -> None:
    sessions_path = args.sessions.resolve()
    captures_dir = args.captures_dir.resolve()
    jd_categories_path = args.jd_categories.resolve()
    database_path = args.database.resolve()
    llm_config_path = args.llm_config.resolve()
    opportunities_path = args.opportunities_excel.resolve() if args.opportunities_excel else None
    handler_type = _build_handler(
        database_path=database_path,
        sessions_path=sessions_path,
        captures_dir=captures_dir,
        jd_categories_path=jd_categories_path,
        llm_config_path=llm_config_path,
        opportunities_path=opportunities_path,
        opportunities_sheet=args.opportunities_sheet,
        job_catalog_path=Path("config") / "job_catalog_snapshot.json",
        job_marks_path=Path("config") / "job_catalog_marks.json",
        demo_mode=bool(getattr(args, "demo", False)),
    )
    server = ThreadingHTTPServer((args.host, args.port), handler_type)
    server.daemon_threads = True

    print("Dashboard running")
    print(f"URL: http://{args.host}:{args.port}")
    print("Mode: demo (in-memory sample data)" if getattr(args, "demo", False) else f"Database: {database_path}")
    print("Press Ctrl+C to stop.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
    finally:
        server.server_close()


def _build_handler(
    *,
    database_path: Path,
    sessions_path: Path,
    captures_dir: Path,
    jd_categories_path: Path,
    llm_config_path: Path,
    opportunities_path: Path | None,
    opportunities_sheet: str | None,
    job_catalog_path: Path,
    job_marks_path: Path,
    demo_mode: bool = False,
) -> type[BaseHTTPRequestHandler]:
    sync_jobs: dict[str, dict[str, object]] = {}
    sync_jobs_lock = threading.Lock()
    demo_backends: dict[str, DemoBackend] = {}
    demo_backends_lock = threading.Lock()

    def run_sync_job(job_id: str) -> None:
        def update_progress(completed: int, total: int, company: str) -> None:
            with sync_jobs_lock:
                job = sync_jobs.get(job_id)
                if job is not None:
                    job["progress"] = {"completed": completed, "total": total, "company": company}

        try:
            summary = sync_database(
                database_path=database_path, sessions_path=sessions_path, captures_dir=captures_dir,
                progress_callback=update_progress,
            )
            result = {
                "summary": summary_to_payload(summary),
                "table": read_database_table(database_path, sessions_path),
                "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
            }
            with sync_jobs_lock:
                if job_id in sync_jobs:
                    sync_jobs[job_id].update({"state": "completed", "result": result})
        except Exception as exc:
            with sync_jobs_lock:
                if job_id in sync_jobs:
                    sync_jobs[job_id].update({
                        "state": "failed",
                        "error": "同步失败；原进度已保留，请查看本地诊断日志。",
                        "diagnostics_id": getattr(exc, "diagnostics_id", ""),
                        "diagnostics_saved": getattr(exc, "diagnostics_saved", False),
                    })

    class DashboardHandler(BaseHTTPRequestHandler):
        server_version = "JobApplicationTrackerDashboard/0.1"
        protocol_version = "HTTP/1.1"

        def handle_one_request(self) -> None:
            try:
                super().handle_one_request()
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                # Browsers may close an idle keep-alive connection between
                # requests. Treat that as a normal disconnect, including on Windows.
                self.close_connection = True

        def do_GET(self) -> None:
            route = urlparse(self.path).path
            if route != "/health" and not demo_mode and not self._is_local_request():
                self._send_json(403, {"ok": False, "error": "local requests only"})
                return
            if demo_mode:
                self._get_demo_backend()

            if demo_mode and route == "/":
                self._send_html(200, demo_home_page())
                return
            if route in {"/demo", "/demo/"}:
                if not demo_mode:
                    self._send_json(404, {"ok": False, "error": "not found"})
                    return
                page = index_page()
                page = page.replace("</body>", '  <script src="/static/js/demo.js" defer></script>\n</body>')
                self._send_html(200, page)
                return
            if route == "/":
                self._send_html(200, index_page())
                return
            if route.startswith("/static/"):
                self._send_static_asset(route.removeprefix("/static/"))
                return
            if demo_mode:
                if route == "/health":
                    self._send_json(200, {"ok": True, "mode": "demo"})
                elif route.startswith("/api/"):
                    status, payload = self._get_demo_backend().get(route)
                    if route == "/api/job-catalog/events" and status == 404:
                        self.send_response(204)
                        self.send_header("Cache-Control", "no-cache")
                        self._send_demo_cookie()
                        self.end_headers()
                    else:
                        self._send_json(status, payload)
                else:
                    self._send_json(404, {"ok": False, "error": "not found"})
                return
            if route == "/api/table":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "table": read_database_table(database_path, sessions_path),
                        "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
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
            if route == "/api/job-catalog":
                # Initialize the event table before recording the cursor; all
                # application reads after this point are covered by the stream.
                job_application_companies(database_path)
                event_cursor = application_change_event_cursor(database_path)
                application_links = job_application_links(database_path)
                application_companies = job_application_companies(database_path)
                intent_states = job_intent_states(database_path)
                catalog = read_catalog(
                    job_catalog_path,
                    job_marks_path,
                    application_links,
                    application_companies,
                    intent_states,
                )
                self._send_json(200, {"ok": True, "catalog": catalog, "event_cursor": event_cursor})
                return
            if route == "/api/job-catalog/events":
                query = parse_qs(urlparse(self.path).query)
                last_event_id = self.headers.get("Last-Event-ID")
                try:
                    cursor = int(last_event_id or query.get("after", ["0"])[0])
                except ValueError:
                    cursor = 0
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache, no-transform")
                self.send_header("Connection", "keep-alive")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                def write_sse(data: bytes) -> None:
                    self.wfile.write(f"{len(data):X}\r\n".encode("ascii") + data + b"\r\n")
                    self.wfile.flush()

                write_sse(b"retry: 1500\n\n")
                last_heartbeat = time.monotonic()
                try:
                    while True:
                        event_ids = application_change_events_after(database_path, cursor)
                        if event_ids:
                            for event_id in event_ids:
                                write_sse(f"id: {event_id}\nevent: applications-changed\ndata: {{}}\n\n".encode("utf-8"))
                                cursor = event_id
                            last_heartbeat = time.monotonic()
                        elif time.monotonic() - last_heartbeat >= 15:
                            write_sse(b": keepalive\n\n")
                            last_heartbeat = time.monotonic()
                        time.sleep(1)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return
                return
            if route == "/api/jd/categories":
                self._send_json(200, {"ok": True, "categories": read_categories(database_path, jd_categories_path)})
                return
            if route == "/api/config":
                self._send_json(200, {"ok": True, "database": str(database_path.resolve())})
                return
            if route == "/api/settings":
                try:
                    settings = read_api_settings(llm_config_path, job_catalog_path.parent / "job_catalog.toml")
                    table = read_database_table(database_path, sessions_path)
                    settings["connections"] = {
                        "queryable_companies": sum(1 for enabled in table["query_enabled"] if enabled),
                        "tracked_companies": len(table["rows"]),
                    }
                    self._send_json(200, {
                        "ok": True,
                        "settings": settings,
                    })
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            if route == "/api/resume/skills":
                self._send_json(200, {"ok": True, "skills": list_skills(Path("config/resume_skills"))})
                return
            if route == "/api/capture-preview":
                try:
                    self._send_json(200, {"ok": True, "captures": preview_capture_directory(captures_dir)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "读取抓包预览失败"})
                return
            if route.startswith("/api/sync/jobs/"):
                job_id = route.removeprefix("/api/sync/jobs/").strip()
                with sync_jobs_lock:
                    job = dict(sync_jobs.get(job_id) or {})
                if not job:
                    self._send_json(404, {"ok": False, "error": "同步任务不存在或已清理。"})
                else:
                    self._send_json(200, {"ok": True, "job": job})
                return
            if route == "/health":
                self._send_json(200, {"ok": True, "protocol_version": 2, "database": str(database_path.resolve())})
                return
            self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self) -> None:
            route = urlparse(self.path).path
            if demo_mode:
                backend = self._get_demo_backend()
                if not route.startswith("/api/"):
                    self._send_json(404, {"ok": False, "error": "not found"})
                    return
                try:
                    payload = self._read_json_body(max_bytes=2_500_000)
                except (ValueError, json.JSONDecodeError):
                    self._send_json(400, {"ok": False, "error": "演示请求格式无效。"})
                    return
                status, result = backend.post(route, payload)
                if route == "/api/resume/category-advice" and status == 200 and self.headers.get("Accept", "").startswith("text/event-stream"):
                    self._send_demo_advice_stream(result)
                else:
                    self._send_json(status, result)
                return
            if route not in {"/api/settings", "/api/settings/test", "/api/sync", "/api/table/company", "/api/table/query", "/api/table/delete", "/api/jd/categories/regenerate", "/api/jd/manual-upload", "/api/resume/import", "/api/resume/export", "/api/resume/export-docx", "/api/resume/category-advice", "/api/resume/checks", "/api/resume/preview", "/api/resume/skills", "/api/resume/skills/delete", "/api/job-catalog/sync", "/api/job-catalog/import", "/api/job-catalog/mark", "/api/job-catalog/favorite", "/api/job-catalog/industry-mappings", "/api/job-catalog/applied", "/api/job-catalog/intents", "/api/job-catalog/intents/update"}:
                self._send_json(404, {"ok": False, "error": "not found"})
                return

            if not self._is_local_request():
                self._send_json(403, {"ok": False, "error": "local requests only"})
                return

            if route == "/api/settings/test":
                try:
                    payload = self._read_json_body(max_bytes=32_000)
                    test_api_connection(
                        llm_config_path=llm_config_path,
                        tencent_config_path=job_catalog_path.parent / "job_catalog.toml",
                        payload=payload,
                    )
                    self._send_json(200, {"ok": True})
                except ValueError as exc:
                    self._send_json(422, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(502, {"ok": False, "error": "连通性测试失败，请检查本机服务和网络。"})
                return

            if route == "/api/settings":
                try:
                    payload = self._read_json_body(max_bytes=32_000)
                    settings = save_api_settings(
                        llm_config_path=llm_config_path,
                        tencent_config_path=job_catalog_path.parent / "job_catalog.toml",
                        payload=payload,
                    )
                    self._send_json(200, {"ok": True, "settings": settings})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "本地配置保存失败。"})
                return

            if route == "/api/jd/categories/regenerate":
                try:
                    categories = regenerate_jd_categories(
                        jd_matches_path=database_path,
                        categories_path=jd_categories_path,
                        llm_config_path=llm_config_path,
                    )
                    jobs = read_job_digests(database_path)
                    self._send_json(200, {"ok": True, "categories": [category_payload(item, jobs) for item in categories]})
                except ResumeLlmError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if route == "/api/jd/manual-upload":
                try:
                    payload = self._read_json_body(max_bytes=2_200_000)
                    result = import_manual_jd(
                        database_path=database_path,
                        record_uuid=str(payload.get("record_uuid") or ""),
                        text=str(payload.get("text") or ""),
                        llm_config_path=llm_config_path,
                    )
                    self._send_json(200, {
                        "ok": True, **result,
                        "table": read_database_table(database_path, sessions_path),
                        "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
                    })
                except (ValueError, ResumeLlmError) as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "岗位解析失败；原 JD 内容已保留。"})
                return

            if route == "/api/job-catalog/sync":
                try:
                    result = sync_tencent_docs(job_catalog_path, job_catalog_path.parent / "job_catalog.toml")
                    self._send_json(200, {"ok": True, **result})
                except ValueError as exc:
                    self._send_json(422, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "腾讯文档同步失败；原岗位快照已保留。"})
                return
            if route == "/api/job-catalog/import":
                try:
                    result = import_capture(self._read_json_body(), job_catalog_path)
                    self._send_json(200, {"ok": True, **result})
                except ValueError as exc:
                    self._send_json(422, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "保存岗位快照失败；原快照已保留。"})
                return
            if route == "/api/job-catalog/mark":
                try:
                    payload = self._read_json_body()
                    keys = payload.get("company_keys", payload.get("company_key", ""))
                    if not isinstance(keys, (str, list)) or (isinstance(keys, list) and any(not isinstance(key, str) for key in keys)):
                        raise ValueError("公司标识格式无效")
                    update_mark(job_marks_path, keys, str(payload.get("mark") or ""))
                    self._send_json(200, {"ok": True})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            if route == "/api/job-catalog/favorite":
                try:
                    payload = self._read_json_body()
                    keys = payload.get("company_keys", payload.get("company_key", ""))
                    if not isinstance(keys, (str, list)) or (isinstance(keys, list) and any(not isinstance(key, str) for key in keys)):
                        raise ValueError("公司标识格式无效")
                    update_favorite(job_marks_path, keys, payload.get("favorite"))
                    self._send_json(200, {"ok": True})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            if route == "/api/job-catalog/industry-mappings":
                try:
                    payload = self._read_json_body()
                    mappings = payload.get("mappings")
                    if not isinstance(mappings, list):
                        raise ValueError("行业分类格式无效")
                    update_industry_mappings(job_marks_path, mappings)
                    self._send_json(200, {"ok": True})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "保存行业分类失败。"})
                return
            if route == "/api/job-catalog/applied":
                try:
                    payload = self._read_json_body()
                    link_job_application(database_path, str(payload.get("id") or ""), str(payload.get("company") or ""), str(payload.get("job") or ""))
                    self._send_json(200, {"ok": True})
                except ValueError as exc:
                    self._send_json(409, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "关联投递记录失败。"})
                return
            if route == "/api/job-catalog/intents":
                try:
                    payload = self._read_json_body()
                    job_id, company, job = str(payload.get("job_id") or ""), str(payload.get("company") or ""), str(payload.get("job") or "")
                    catalog_row = next((row for row in read_catalog(job_catalog_path, job_marks_path).get("rows", []) if str(row.get("id")) == job_id), None)
                    if not catalog_row or catalog_row.get("company") != company or catalog_row.get("job") != job:
                        raise ValueError("岗位机会已变化，请刷新后重试。")
                    result = create_job_application_intent(database_path, job_id, company, job)
                    company_key = default_catalog().resolve_company_key(company) or normalize_company_key(company)
                    self._send_json(200, {"ok": True, **result, "company_key": company_key})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "无法保存本次投递跟踪状态。"})
                return
            if route == "/api/job-catalog/intents/update":
                try:
                    payload = self._read_json_body()
                    result = update_job_application_intent(database_path, str(payload.get("intent_id") or ""), str(payload.get("status") or "需要处理"), str(payload.get("detail") or ""), payload.get("tab_id") if isinstance(payload.get("tab_id"), int) else None)
                    self._send_json(200, {"ok": True, **result})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "无法更新本次投递跟踪状态。"})
                return

            if route == "/api/table/company":
                try:
                    payload = self._read_json_body()
                    update_database_company_label(
                        database_path=database_path,
                        row_index=int(payload.get("row_index", -1)),
                        company_label=str(payload.get("company_label") or ""),
                        record_uuid=str(payload.get("record_uuid") or "") or None,
                    )
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "table": read_database_table(database_path, sessions_path),
                            "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
                        },
                    )
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if route == "/api/table/delete":
                try:
                    payload = self._read_json_body()
                    record_uuid = str(payload.get("record_uuid") or "").strip()
                    if not record_uuid:
                        raise ValueError("缺少投递记录标识，请刷新页面后重试。")
                    archive_application(database_path, record_uuid)
                    self._send_json(200, {
                        "ok": True, "record_uuid": record_uuid,
                        "table": read_database_table(database_path, sessions_path),
                        "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
                    })
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "更新投递记录失败，请刷新后重试。"})
                return

            if route == "/api/table/query":
                try:
                    payload = self._read_json_body()
                    record_uuid = str(payload.get("record_uuid") or "").strip()
                    table = read_database_table(database_path, sessions_path)
                    try:
                        row_index = table["row_uuids"].index(record_uuid)
                    except (ValueError, AttributeError) as exc:
                        raise ValueError("找不到这条投递记录，请刷新页面后重试。") from exc
                    if not record_uuid or not table["query_enabled"][row_index]:
                        raise ValueError("该公司没有可用的主动查询配置。")
                    summary = sync_database(
                        database_path=database_path,
                        sessions_path=sessions_path,
                        captures_dir=captures_dir,
                        record_uuid=record_uuid,
                    )
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "summary": summary_to_payload(summary),
                            "table": read_database_table(database_path, sessions_path),
                            "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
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

            if route == "/api/resume/import":
                try:
                    payload = self._read_json_body(max_bytes=14_000_000)
                    filename = str(payload.get("filename") or "")
                    encoded = str(payload.get("content_base64") or "")
                    try:
                        content = base64.b64decode(encoded, validate=True)
                    except (binascii.Error, ValueError) as exc:
                        raise ResumeDocumentError("上传内容编码无效。") from exc
                    imported = import_resume_document_full(filename, content)
                    self._send_json(200, {
                        "ok": True,
                        "markdown": imported.markdown,
                        "source_format": imported.source_format,
                        "source_docx_base64": (
                            base64.b64encode(imported.source_docx).decode("ascii")
                            if imported.source_docx is not None else ""
                        ),
                    })
                except (ResumeDocumentError, ValueError) as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "读取简历失败，请检查文件后重试。"})
                return

            if route in {"/api/resume/export", "/api/resume/export-docx"}:
                try:
                    payload = self._read_json_body(max_bytes=16_000_000)
                    source_encoded = str(payload.get("source_docx_base64") or "")
                    source_docx = None
                    if source_encoded:
                        try:
                            source_docx = base64.b64decode(source_encoded, validate=True)
                        except (binascii.Error, ValueError) as exc:
                            raise ResumeDocumentError("原 Word 文件编码无效，请重新上传。") from exc
                        if len(source_docx) > 10 * 1024 * 1024:
                            raise ResumeDocumentError("原 Word 文件不能超过 10 MB。")
                    operations = payload.get("rewrite_operations") or []
                    if not isinstance(operations, list) or not all(isinstance(item, dict) for item in operations):
                        raise ResumeDocumentError("Word 修改记录无效，请重新上传后再试。")
                    output_format = "docx" if route == "/api/resume/export-docx" else str(payload.get("output_format") or "")
                    exported = export_resume_document(
                        output_format,
                        str(payload.get("source_format") or "md"),
                        str(payload.get("resume_text") or ""),
                        source_docx=source_docx,
                        operations=operations,
                    )
                    self._send_json(200, {
                        "ok": True,
                        "content_base64": base64.b64encode(exported.content).decode("ascii"),
                        "output_format": exported.output_format,
                        "mime_type": exported.mime_type,
                        "extension": exported.extension,
                    })
                except (ResumeDocumentError, ValueError) as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "生成简历文件失败，请重试。"})
                return

            if route == "/api/resume/category-advice":
                streaming = self.headers.get("Accept", "").startswith("text/event-stream")
                if streaming:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache, no-transform")
                    self.send_header("Connection", "close")
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()

                def send_event(name: str, value: dict[str, object]) -> None:
                    data = f"event: {name}\ndata: {json.dumps(value, ensure_ascii=False)}\n\n".encode("utf-8")
                    self.wfile.write(f"{len(data):X}\r\n".encode("ascii") + data + b"\r\n")
                    self.wfile.flush()
                try:
                    payload = self._read_json_body()
                    category_id = str(payload.get("category_id") or "").strip()
                    resume_text = str(payload.get("resume_text") or "")
                    if not category_id:
                        self._send_json(400, {"ok": False, "error": "请选择岗位分类。"})
                        return
                    if not resume_text.strip():
                        self._send_json(400, {"ok": False, "error": "请粘贴简历内容。"})
                        return
                    skill_content = ""
                    selected_skills = payload.get("skill_ids")
                    if not isinstance(selected_skills, list):
                        selected_skills = [payload.get("skill_id") or "builtin"]
                    available_skills = {item["id"]: item for item in list_skills(Path("config/resume_skills"))}
                    chosen_skills: list[str] = []
                    for raw_id in selected_skills:
                        skill_id = str(raw_id or "").strip()
                        if not skill_id or skill_id == "builtin":
                            continue
                        skill = available_skills.get(skill_id)
                        if skill is None:
                            self._send_json(400, {"ok": False, "error": "所选 Skill 不存在。"})
                            return
                        chosen_skills.append(skill["content"])
                    if sum(map(len, chosen_skills)) > 20_000:
                        self._send_json(400, {"ok": False, "error": "已选 Skill 总长度不能超过 20000 个字符。"})
                        return
                    skill_content = "\n\n--- 用户选择的下一条评审偏好 ---\n\n".join(chosen_skills)
                    result = generate_category_advice(
                        category_id=category_id,
                        resume_text=resume_text,
                        jd_matches_path=database_path,
                        categories_path=jd_categories_path,
                        llm_config_path=llm_config_path,
                        custom_skill=skill_content,
                        on_comment=(lambda item: send_event("comment", {"comment": item})) if streaming else None,
                        thinking_mode=str(payload.get("thinking_mode") or "thinking"),
                    )
                    if streaming:
                        send_event("complete", {"ok": True, **result})
                    else:
                        self._send_json(200, {"ok": True, **result})
                except ResumeLlmError as exc:
                    if streaming:
                        try: send_event("error", {"ok": False, "error": str(exc)})
                        except OSError: pass
                    else: self._send_json(400, {"ok": False, "error": str(exc)})
                except ValueError as exc:
                    if streaming:
                        try: send_event("error", {"ok": False, "error": str(exc)})
                        except OSError: pass
                    else: self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception as exc:
                    if streaming:
                        try: send_event("error", {"ok": False, "error": "分析请求失败，请重试。"})
                        except OSError: pass
                    else: self._send_json(500, {"ok": False, "error": str(exc)})
                if streaming:
                    try:
                        self.wfile.write(b"0\r\n\r\n")
                        self.wfile.flush()
                    except OSError:
                        pass
                return

            if route == "/api/resume/skills":
                try:
                    payload = self._read_json_body()
                    skill = save_skill(Path("config/resume_skills"), str(payload.get("name") or ""), str(payload.get("content") or ""))
                    self._send_json(200, {"ok": True, "skill": skill, "skills": list_skills(Path("config/resume_skills"))})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if route == "/api/resume/checks":
                try:
                    payload = self._read_json_body()
                    resume_text = str(payload.get("resume_text") or "")
                    if not resume_text.strip():
                        self._send_json(400, {"ok": False, "error": "请先上传或粘贴简历内容。"})
                        return
                    report = run_resume_checks(resume_text)
                    result: dict[str, object] = {"ok": True, "report": report.to_dict()}
                    category_id = str(payload.get("category_id") or "").strip()
                    jd_text = str(payload.get("jd_text") or "").strip()
                    if jd_text:
                        # 粘贴的任意 JD：覆盖统计直接对这份文本，不依赖已分类的 JD。
                        result["jd_coverage"] = match_job_description(jd_text, resume_text).to_dict()
                    elif category_id and category_id != "none":
                        categories = read_jd_categories(jd_categories_path)
                        category = next((item for item in categories if item.id == category_id), None)
                        if category is not None:
                            jobs = read_job_digests(database_path)
                            category_jobs = [job for key in category.job_keys if (job := find_job_digest(jobs, key))]
                            if category_jobs:
                                result["jd_coverage"] = match_job_digests(category_jobs, resume_text).to_dict()
                    self._send_json(200, result)
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if route == "/api/resume/preview":
                try:
                    payload = self._read_json_body(max_bytes=1_200_000)
                    markdown = str(payload.get("markdown") or "")
                    if not markdown.strip():
                        self._send_json(400, {"ok": False, "error": "简历内容为空，请先填写内容。"})
                        return
                    rendered = render_paper(
                        markdown,
                        template=str(payload.get("template") or "classic"),
                        settings=payload.get("settings") if isinstance(payload.get("settings"), dict) else None,
                    )
                    self._send_json(200, {"ok": True, **rendered})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "简历预览渲染失败，请重试。"})
                return

            if route == "/api/resume/skills/delete":
                try:
                    payload = self._read_json_body()
                    delete_skill(Path("config/resume_skills"), str(payload.get("id") or ""))
                    self._send_json(200, {"ok": True, "skills": list_skills(Path("config/resume_skills"))})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            with sync_jobs_lock:
                if any(job.get("state") == "running" for job in sync_jobs.values()):
                    self._send_json(409, {"ok": False, "error": "已有同步任务正在运行，请稍后再试。"})
                    return
                job_id = uuid4().hex
                sync_jobs[job_id] = {
                    "state": "running", "progress": {"completed": 0, "total": 0, "company": ""},
                }
                completed_ids = [key for key, job in sync_jobs.items() if job.get("state") != "running"]
                for stale_id in completed_ids[:-24]:
                    sync_jobs.pop(stale_id, None)
            worker = threading.Thread(target=run_sync_job, args=(job_id,), daemon=True, name=f"jat-sync-{job_id[:8]}")
            worker.start()
            self._send_json(202, {"ok": True, "job_id": job_id, "state": "running"})

        def log_message(self, format: str, *args: object) -> None:
            print(f"{self.address_string()} - {format % args}")

        def _send_json(self, status: int, payload: dict[str, object]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._send_demo_cookie()
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status: int, body: str) -> None:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self._send_demo_cookie()
            self.end_headers()
            self.wfile.write(data)

        def _get_demo_backend(self) -> DemoBackend:
            cookies = SimpleCookie()
            try:
                cookies.load(self.headers.get("Cookie", ""))
            except Exception:
                cookies = SimpleCookie()
            morsel = cookies.get("jat_demo")
            session_id = morsel.value if morsel else ""
            with demo_backends_lock:
                backend = demo_backends.get(session_id) if session_id else None
                if backend is None:
                    session_id = secrets.token_urlsafe(24)
                    backend = DemoBackend()
                    demo_backends[session_id] = backend
                    if len(demo_backends) > 500:
                        demo_backends.pop(next(iter(demo_backends)))
                    self._demo_session_cookie = session_id
                return backend

        def _send_demo_cookie(self) -> None:
            session_id = getattr(self, "_demo_session_cookie", "")
            if demo_mode and session_id:
                self.send_header("Set-Cookie", f"jat_demo={session_id}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400")

        def _send_demo_advice_stream(self, result: dict[str, object]) -> None:
            advice = result.get("advice") or {}
            comments = advice.get("comments", []) if isinstance(advice, dict) else []
            frames = []
            for comment in comments:
                frames.append(f"event: comment\ndata: {json.dumps({'comment': comment}, ensure_ascii=False)}\n\n")
            frames.append(f"event: complete\ndata: {json.dumps(result, ensure_ascii=False)}\n\n")
            body = "".join(frames).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self._send_demo_cookie()
            self.end_headers()
            self.wfile.write(body)

        def _send_static_asset(self, asset_name: str) -> None:
            static_root = STATIC_DIR.resolve()
            asset_path = (static_root / asset_name).resolve()
            try:
                asset_path.relative_to(static_root)
            except ValueError:
                self._send_json(404, {"ok": False, "error": "asset not found"})
                return
            if not asset_path.is_file():
                self._send_json(404, {"ok": False, "error": "asset not found"})
                return
            body = asset_path.read_bytes()
            content_type = mimetypes.guess_type(asset_path.name)[0] or "application/octet-stream"
            if content_type in {"text/css", "text/javascript", "application/javascript"}:
                content_type += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self._send_demo_cookie()
            self.end_headers()
            self.wfile.write(body)

        def _is_local_request(self) -> bool:
            return _is_local_client_address(self.client_address[0])

        def _read_json_body(self, *, max_bytes: int | None = None) -> dict[str, object]:
            length = int(self.headers.get("Content-Length") or "0")
            if max_bytes is not None and length > max_bytes:
                raise ValueError(f"上传内容不能超过 {max_bytes // 1_000_000} MB。")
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
