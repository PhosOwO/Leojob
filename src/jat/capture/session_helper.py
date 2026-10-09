from __future__ import annotations

import argparse
import json
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from jat.capture.importer import import_capture_payload, session_payload_from_capture
from jat.capture.ingest import ingest_capture_payload
from jat.capture.session_import import SessionImportError, import_session_payload_to_sessions
from jat.core.models import ExcelColumns
from jat.executor import operation, record_exception, stage
from jat.executor.diagnostics.store import default_directory
from jat.capture.diagnostics import ISSUES


def run_session_helper_from_args(args: argparse.Namespace) -> None:
    token = args.token or secrets.token_urlsafe(18)
    sessions_path = args.sessions.resolve()
    excel_path = args.excel.resolve()
    llm_config_path = args.llm_config.resolve()

    handler_type = _build_handler(
        sessions_path=sessions_path,
        token=token,
        auto_ingest=not args.no_auto_ingest,
        excel_path=excel_path,
        sheet_name=args.sheet,
        llm_config_path=llm_config_path,
    )
    server = ThreadingHTTPServer((args.host, args.port), handler_type)

    print("Session helper running")
    print(f"URL: http://{args.host}:{args.port}")
    print(f"Writing: {sessions_path}")
    if not args.no_auto_ingest:
        print(f"Auto ingest: {excel_path}")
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
    excel_path: Path | None = None,
    sheet_name: str | None = None,
    llm_config_path: Path | None = None,
) -> type[BaseHTTPRequestHandler]:
    captures_dir = sessions_path.parent / "captures"
    workbook_path = excel_path or Path("assets") / "progress.xlsx"

    class SessionHelperHandler(BaseHTTPRequestHandler):
        server_version = "JobApplicationTrackerSessionHelper/0.1"

        def do_OPTIONS(self) -> None:
            if not self._is_chrome_extension_request() or self.client_address[0] not in {"127.0.0.1", "::1"}:
                self._send_empty(403)
                return
            self._send_empty(204)

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(200, {"ok": True})
                return
            if self.path == "/extension-token":
                if not self._is_chrome_extension_request() or self.client_address[0] not in {"127.0.0.1", "::1"}:
                    self._send_json(403, {"ok": False, "error": "extension origin required"})
                    return
                self._send_json(200, {"ok": True, "token": token})
                return
            self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self) -> None:
            if not self._is_chrome_extension_request():
                self._send_json(403, {"ok": False, "error": "extension origin required"})
                return
            if self.path not in {"/import-session", "/import-capture"}:
                self._send_json(404, {"ok": False, "error": "not found"})
                return

            if self.client_address[0] not in {"127.0.0.1", "::1"}:
                self._send_json(403, {"ok": False, "error": "local requests only"})
                return

            content_length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(content_length)

            if self.headers.get("X-Job-Application-Tracker-Token") != token:
                self._send_json(401, {"ok": False, "error": "invalid token"})
                return

            try:
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("payload must be an object")

                if self.path == "/import-session":
                    import_session_payload_to_sessions(
                        payload=payload,
                        sessions_path=sessions_path,
                    )
                    self._send_json(200, {"ok": True, "sessions": str(sessions_path)})
                else:
                    if auto_ingest:
                        capture_path, summary = ingest_capture_payload(
                            payload=payload,
                            captures_dir=captures_dir,
                            sessions_path=sessions_path,
                            workbook_path=workbook_path,
                            sheet_name=sheet_name,
                            columns=ExcelColumns(),
                            llm_config_path=llm_config_path,
                        )
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "capture": str(capture_path),
                                "sessions": str(sessions_path),
                                "summary": summary.to_payload(),
                            },
                        )
                    else:
                        with operation(feature="progress", name="capture_import", directory=default_directory(captures_dir.parent)) as run:
                            with stage("capture_read"):
                                capture_path = import_capture_payload(payload=payload, captures_dir=captures_dir)
                                session_payload = session_payload_from_capture(payload)
                            if session_payload is not None:
                                with stage("session_save"):
                                    import_session_payload_to_sessions(payload=session_payload, sessions_path=sessions_path)
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "capture": str(capture_path),
                                "sessions": str(sessions_path),
                                "summary": {
                                    "status": "capture_saved_only",
                                    "message": "保存成功",
                                    "diagnostics_id": run.id,
                                    "diagnostics_status": run.status,
                                    "diagnostics_saved": run.saved,
                                },
                            },
                        )
            except Exception as exc:
                batch_id = getattr(exc, "diagnostics_id", "")
                if not batch_id:
                    with operation(feature="progress", name="capture_import", directory=default_directory(captures_dir.parent)) as run:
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
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_cors_headers(self) -> None:
            origin = self.headers.get("Origin", "")
            if _is_chrome_extension_origin(origin):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, X-Job-Application-Tracker-Token",
            )

        def _is_chrome_extension_request(self) -> bool:
            return _is_chrome_extension_origin(self.headers.get("Origin", ""))

    return SessionHelperHandler


def _is_chrome_extension_origin(origin: str) -> bool:
    return re.fullmatch(r"chrome-extension://[a-p]{32}", origin) is not None


