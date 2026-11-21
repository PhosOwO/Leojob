from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from jat.capture.importer import import_capture_payload, session_payload_from_capture
from jat.capture.ingest import (
    auto_process_unintegrated_captures,
    ingest_capture_payload,
    resume_pending_capture_rule_proposals,
)
from jat.capture.session_import import SessionImportError, import_session_payload_to_sessions
from jat.storage import (collect_resume_fill_fields, company_uuid_for_key, database_session,
                         get_active_resume_fill_profile, migrate_legacy_internships,
                         save_resume_fill_profile, update_job_application_intent)
from jat.executor import operation, record_exception, stage
from jat.executor.diagnostics.store import default_directory
from jat.capture.diagnostics import ISSUES


HELPER_PROTOCOL_VERSION = 2


def run_session_helper_from_args(args: argparse.Namespace) -> None:
    token = args.token or secrets.token_urlsafe(18)
    sessions_path = args.sessions.resolve()
    database_path = args.database.resolve()
    llm_config_path = args.llm_config.resolve()
    if not args.no_auto_ingest:
        resume_pending_capture_rule_proposals(database_path)
        auto_process_unintegrated_captures(
            captures_dir=sessions_path.parent / "captures",
            sessions_path=sessions_path,
            database_path=database_path,
            llm_config_path=llm_config_path,
        )

    handler_type = _build_handler(
        sessions_path=sessions_path,
        token=token,
        auto_ingest=not args.no_auto_ingest,
        database_path=database_path,
        llm_config_path=llm_config_path,
    )
    server = ThreadingHTTPServer((args.host, args.port), handler_type)

    if not getattr(args, "quiet_startup", False):
        print("Session helper running")
        print(f"URL: http://{args.host}:{args.port}")
        print(f"Writing: {sessions_path}")
        if not args.no_auto_ingest:
            print(f"Auto ingest: {database_path}")
        print("Press Ctrl+C to stop.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSession helper stopped.")
    finally:
        server.server_close()


def _build_handler(
    *,
    sessions_path: Path,
    token: str,
    auto_ingest: bool = False,
    database_path: Path | None = None,
    llm_config_path: Path | None = None,
) -> type[BaseHTTPRequestHandler]:
    captures_dir = sessions_path.parent / "captures"
    application_database = database_path or Path("assets") / "applications.sqlite3"

    class SessionHelperHandler(BaseHTTPRequestHandler):
        server_version = "JobApplicationTrackerSessionHelper/0.1"

        def do_OPTIONS(self) -> None:
            if self.client_address[0] not in {"127.0.0.1", "::1"}:
                self._send_empty(403)
                return
            self._send_empty(204)

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(200, {
                    "ok": True,
                    "protocol_version": HELPER_PROTOCOL_VERSION,
                    "database": str(application_database.resolve()),
                })
                return
            if self.path == "/extension-token":
                if self.client_address[0] not in {"127.0.0.1", "::1"}:
                    self._send_json(403, {"ok": False, "error": "local requests only"})
                    return
                self._send_json(200, {"ok": True, "token": token})
                return
            if self.path == "/resume-profile":
                if self.client_address[0] not in {"127.0.0.1", "::1"}:
                    self._send_json(403, {"ok": False, "error": "local requests only"})
                    return
                if self.headers.get("X-Job-Application-Tracker-Token") != token:
                    self._send_json(401, {"ok": False, "error": "invalid token"})
                    return
                if self.headers.get("X-JAT-Protocol-Version") != str(HELPER_PROTOCOL_VERSION):
                    self._send_json(426, {"ok": False, "error": "插件版本过旧或协议不兼容。", "protocol_version": HELPER_PROTOCOL_VERSION})
                    return
                profile = get_active_resume_fill_profile(application_database)
                if profile and isinstance(profile.get("profile"), dict) and migrate_legacy_internships(profile["profile"]):
                    profile = save_resume_fill_profile(application_database, str(profile.get("source_resume_id") or ""), profile["profile"])
                self._send_json(200, {"ok": True, "profile": profile})
                return
            self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self) -> None:
            # Requests are confined to loopback and state-changing endpoints still
            # require the random token created for this helper process.
            if self.path not in {"/import-session", "/import-capture", "/semantic-field-match", "/resume-profile/collect"}:
                self._send_json(404, {"ok": False, "error": "not found"})
                return

            if self.client_address[0] not in {"127.0.0.1", "::1"}:
                self._send_json(403, {"ok": False, "error": "local requests only"})
                return

            content_length = int(self.headers.get("Content-Length", "0"))
            if self.path in {"/semantic-field-match", "/resume-profile/collect"} and not 0 < content_length <= 150_000:
                self._send_json(413, {"ok": False, "error": "请求内容过大或格式无效。"})
                return
            body = self.rfile.read(content_length)

            if self.headers.get("X-Job-Application-Tracker-Token") != token:
                self._send_json(401, {"ok": False, "error": "invalid token"})
                return
            if self.headers.get("X-JAT-Protocol-Version") != str(HELPER_PROTOCOL_VERSION):
                self._send_json(426, {
                    "ok": False,
                    "error": "插件版本过旧或协议不兼容，请升级并重新加载捕获插件。",
                    "protocol_version": HELPER_PROTOCOL_VERSION,
                })
                return

            try:
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("payload must be an object")

                if self.path == "/resume-profile/collect":
                    source_host = payload.get("source_host")
                    fields = payload.get("fields")
                    if not isinstance(source_host, str) or not isinstance(fields, list):
                        self._send_json(400, {"ok": False, "error": "来源网站或字段列表格式无效。"})
                        return
                    try:
                        result = collect_resume_fill_fields(application_database, source_host=source_host, fields=fields)
                    except ValueError as exc:
                        self._send_json(400, {"ok": False, "error": str(exc)[:200]})
                        return
                    except Exception:
                        self._send_json(500, {"ok": False, "error": "资料保存失败，请稍后重试。"})
                        return
                    self._send_json(200, {"ok": True, **result})
                elif self.path == "/semantic-field-match":
                    from jat.resume.form_matching import match_form_fields

                    try:
                        result = match_form_fields(
                            payload.get("fields"), payload.get("candidates"), config_path=llm_config_path,
                        )
                    except ValueError as exc:
                        self._send_json(400, {"ok": False, "error": str(exc)[:200]})
                        return
                    except Exception:
                        self._send_json(503, {"ok": False, "error": "语义匹配服务暂不可用；已保留本地规则匹配结果。"})
                        return
                    self._send_json(200, {"ok": True, **result})
                elif self.path == "/import-session":
                    with operation(feature="capture", name="session_import", directory=default_directory(captures_dir.parent)) as run:
                        with stage("session_save"):
                            import_session_payload_to_sessions(payload=payload, sessions_path=sessions_path)
                        run.completed = 1
                    self._send_json(200, {
                        "ok": True, "sessions": str(sessions_path), "session_status": "saved",
                        "diagnostics_id": run.id, "diagnostics_status": run.status,
                        "diagnostics_saved": run.saved,
                    })
                else:
                    if auto_ingest:
                        capture_path, summary = ingest_capture_payload(
                            payload=payload,
                            captures_dir=captures_dir,
                            sessions_path=sessions_path,
                            database_path=application_database,
                            llm_config_path=llm_config_path,
                        )
                        summary_payload = summary.to_payload()
                        if summary.rule_status == "queued":
                            proposal = _wait_for_capture_proposal(
                                application_database, capture_path, timeout_seconds=30,
                            )
                            if proposal and proposal.get("status") == "enabled":
                                row_count = _count_capture_rows(
                                    application_database, capture_path,
                                )
                                summary_payload.update({
                                    "status": "synced",
                                    "message": "规则提议与回放验证已通过，捕获记录已写入；首页查询已接入。",
                                    "applications_found": row_count,
                                    "database_rows_written": row_count,
                                    "database_written": row_count > 0,
                                    "session_status": "saved",
                                    "database_status": "updated",
                                    "sync_state_status": "updated",
                                    "rule_status": "enabled",
                                    "workflow_status": "proposal_completed",
                                    "validation_status": "passed",
                                })
                            elif proposal and proposal.get("status") in {"failed", "rejected"}:
                                detail = str(proposal.get("detail") or "")
                                failure_message = {
                                    "SessionImportError": "捕获记录已解析，但没有可用于自动查询的登录会话；请检查浏览器 Cookie 是否已导入。",
                                    "ResumeLlmError": "浏览器会话已保存，但规则提议或回放验证失败；请检查模型配置和本地诊断日志。",
                                    "first_page_not_captured": "捕获中没有首页记录请求，暂不能自动接入。",
                                    "no_structural_candidates": "捕获响应中没有可建立解析规则的记录结构。",
                                }.get(detail, "捕获已保存，但规则验证未通过；本次未启用自动查询，请查看本地诊断日志。")
                                summary_payload.update({
                                    "status": "rule_failed",
                                    "message": failure_message,
                                    "rule_status": str(proposal.get("status")),
                                    "workflow_status": "proposal_failed",
                                    "validation_status": "failed",
                                })
                        intent_id = str(payload.get("intent_id") or "").strip()
                        if intent_id:
                            if summary.status == "empty":
                                intent_status, intent_detail = "待确认", "官网个人投递接口返回空记录；原有投递历史已保留。"
                            elif summary.status == "synced" and summary.database_written:
                                intent_status, intent_detail = "已记录", f"解析出 {summary.applications_found} 条候选记录，数据库写入 {summary.database_rows_written} 条。"
                            else:
                                intent_status, intent_detail = "需要处理", summary.message
                            try:
                                intent_result = update_job_application_intent(application_database, intent_id, intent_status, intent_detail)
                            except Exception:
                                intent_result = {"status": "需要处理", "detail": "抓包已处理，但投递意图状态无法写入；请在 Dashboard 重试同步。"}
                            summary_payload["intent_status"] = intent_result["status"]
                            summary_payload["intent_detail"] = intent_result["detail"]
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "capture": str(capture_path),
                                "sessions": str(sessions_path),
                                "summary": summary_payload,
                            },
                        )
                    else:
                        with operation(feature="capture", name="capture_import", directory=default_directory(captures_dir.parent)) as run:
                            with stage("capture_read"):
                                capture_path = import_capture_payload(payload=payload, captures_dir=captures_dir)
                                session_payload = session_payload_from_capture(payload)
                            session_status = "not_applicable"
                            if session_payload is not None:
                                with stage("session_save"):
                                    import_session_payload_to_sessions(payload=session_payload, sessions_path=sessions_path)
                                session_status = "saved"
                        self._send_json(200, {
                            "ok": True,
                            "capture": str(capture_path),
                            "sessions": str(sessions_path),
                            "summary": {
                                "status": "capture_saved_only",
                                "message": "抓包已保存；投递数据库未更新",
                                "capture_status": "saved",
                                "parse_status": "not_run",
                                "session_status": session_status,
                                "database_status": "not_run",
                                "database_written": False,
                                "diagnostics_id": run.id,
                                "diagnostics_status": run.status,
                                "diagnostics_saved": run.saved,
                            },
                        })
            except Exception as exc:
                batch_id = getattr(exc, "diagnostics_id", "")
                if not batch_id:
                    with operation(feature="capture", name="capture_import", directory=default_directory(captures_dir.parent)) as run:
                        with stage("capture_read"):
                            record_exception(exc, issue=ISSUES["JSON_INVALID"] if isinstance(exc, json.JSONDecodeError) else None)
                            run.failed = 1
                    batch_id = run.id
                    exc.diagnostics_id = batch_id
                    exc.diagnostics_saved = run.saved
                status = 400 if isinstance(exc, (SessionImportError, ValueError)) else 500
                self._send_json(status, {"ok": False, "error": "导入失败", "diagnostics_id": batch_id,
                                         "diagnostics_saved": getattr(exc, "diagnostics_saved", False)})
                return

        def log_message(self, format: str, *args: object) -> None:
            print(f"{self.address_string()} - {format % args}")

        def _send_empty(self, status: int) -> None:
            self.send_response(status)
            self._send_cors_headers()
            self.end_headers()

        def _send_json(self, status: int, payload: dict[str, object]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if self.path.startswith("/resume-profile"):
                self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_cors_headers(self) -> None:
            origin = self.headers.get("Origin", "")
            if _is_browser_extension_origin(origin):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, X-Job-Application-Tracker-Token, X-JAT-Protocol-Version",
            )

    return SessionHelperHandler


def _wait_for_capture_proposal(database_path: Path, capture_path: Path, *, timeout_seconds: float) -> dict[str, object] | None:
    try:
        capture = json.loads(capture_path.read_text(encoding="utf-8"))
        company = str(capture.get("company") or "").strip().lower()
        capture_uuid = str(capture.get("capture_uuid") or "").strip()
    except (OSError, json.JSONDecodeError, AttributeError):
        return None
    if not company or not capture_uuid:
        return None
    proposal_id = hashlib.sha256(f"{company}|{capture_uuid}".encode()).hexdigest()[:24]
    from jat.storage import get_capture_rule_proposal

    deadline = time.monotonic() + max(0.1, timeout_seconds)
    task = get_capture_rule_proposal(database_path, proposal_id)
    while task and task.get("status") in {"queued", "running"} and time.monotonic() < deadline:
        time.sleep(0.1)
        task = get_capture_rule_proposal(database_path, proposal_id)
    return task


def _count_capture_rows(database_path: Path, capture_path: Path) -> int:
    try:
        capture = json.loads(capture_path.read_text(encoding="utf-8"))
        capture_uuid = str(capture.get("capture_uuid") or "")
        company = str(capture.get("company") or "").strip().lower()
        label = str(capture.get("companyLabel") or capture.get("company_label") or company)
    except (OSError, json.JSONDecodeError, AttributeError):
        return 0
    if not capture_uuid or not company:
        return 0
    company_uuid = company_uuid_for_key(database_path, company, label)
    with database_session(database_path) as connection:
        rows = connection.execute(
            "SELECT extra_data FROM applications WHERE company_uuid=? AND is_archived=0",
            (company_uuid,),
        ).fetchall()
    count = 0
    for row in rows:
        try:
            extra = json.loads(str(row["extra_data"] or "{}"))
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(extra, dict) and extra.get("capture_uuid") == capture_uuid:
            count += 1
    return count


def _is_browser_extension_origin(origin: str) -> bool:
    # Origin is a browser CORS hint, not an identity check. Loopback plus the
    # per-helper token protects writes; accepting extension schemes here avoids
    # coupling the helper to Chromium's extension ID format.
    return re.fullmatch(r"(?:chrome|moz)-extension://[^/]+", origin) is not None


