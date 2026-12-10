from __future__ import annotations

import argparse
import asyncio
import base64
import binascii
import hashlib
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from typing import Callable, cast
from urllib.parse import parse_qs, urlparse, urlsplit
from uuid import UUID, uuid4, uuid5

from jat.dashboard.data import (
    read_categories,
    read_opportunities,
    read_database_table,
    schedule_application_maintenance,
    sync_database,
    summary_to_payload,
    update_database_company_label,
)
from jat.agent.audit import append_audit_event
from jat.agent.legacy_cleanup import discard_legacy_agent_session_store
from jat.agent.pydantic_app import build_query_agent
from jat.agent.file_store import ConversationFileStore, ConversationStoreError, ConversationNotFound, ContextRevisionConflict
from jat.agent.state_store import ActiveApproval, AgentStateStore, StateStoreError
from jat.agent.sync_job_store import SyncJobActiveError, SyncJobStore
from jat.agent import sync_tools
from jat.agent.retry_policy import classify_error
from jat.capture.preview import preview_capture_directory
from jat.capture.ingest import integrate_saved_capture
from jat.dashboard.page import STATIC_DIR, demo_home_page, index_page
from jat.dashboard.routes.context import DashboardRequestContext, DashboardTable
from jat.dashboard.routes.get import handle_get
from jat.dashboard.routes.post import handle_post
from jat.dashboard.job_catalog import import_capture, read_catalog, sync_tencent_docs, update_favorite, update_industry_mappings, update_mark
from jat.dashboard.settings import read_api_settings, save_api_settings, test_api_connection
from jat.dashboard.demo_backend import DemoBackend
from jat.company import default_catalog, normalize_company_key
from jat.jd.categories import category_payload, regenerate_jd_categories
from jat.jd.manual_import import import_manual_jd
from jat.resume.category_advice import generate_category_advice
from jat.resume.studio import render_paper
from jat.resume.job_digest import read_job_digests
from jat.resume.llm import ResumeLlmError
from jat.resume.llm import load_llm_config
from jat.resume.profile_parser import parse_resume_profile
from jat.privacy import PrivacyError, anonymize_text, anonymize_user_input, assert_model_request_safe
from jat.resume.documents import ResumeDocumentError, export_resume_document, import_resume_document_full
from jat.resume.skills import delete_skill, list_skills, save_skill
from jat.storage import application_change_event_cursor, application_change_events_after, applications_as_matches, archive_application, create_job_application_intent, get_active_resume_fill_profile, job_application_companies, job_application_links, job_intent_states, link_job_application, list_applications, migrate_legacy_internships, save_resume_fill_profile, update_job_application_intent
from jat.sync.locking import SyncAlreadyRunning
from jat.sync.cancellation import SyncCancellationToken



def _audit_length_bucket(length: int) -> str:
    if length <= 0:
        return "0"
    if length <= 16:
        return "1-16"
    if length <= 64:
        return "17-64"
    if length <= 256:
        return "65-256"
    return ">256"


def _validated_resume_fill_profile(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("资料格式无效。")
    basic_value = value.get("basic")
    if not isinstance(basic_value, dict):
        raise ValueError("基本信息格式无效。")
    basic_keys = (
        "name", "pinyin_name", "former_name", "gender", "birth_date", "age", "ethnicity", "political_status",
        "marital_status", "id_type", "id_number", "height_cm", "weight_kg", "health_status", "recent_company",
        "major_illness_history", "special_skills", "email", "phone", "city", "website", "native_place", "native_province",
        "native_city", "native_county", "hukou", "hukou_type", "registered_province", "registered_city",
        "registered_county", "source_place", "exam_province", "exam_city", "family_address", "current_address",
        "mailing_address", "emergency_name", "emergency_relation", "emergency_phone",
    )
    basic = {key: str(basic_value.get(key) or "").strip()[:300] for key in basic_keys}
    intent_value = value.get("job_intent")
    if intent_value is None:
        intent_value = {}
    if not isinstance(intent_value, dict):
        raise ValueError("求职意向格式无效。")
    job_intent_keys = ("target_role", "work_years", "employment_type", "current_salary", "expected_start_date", "preferred_location", "expected_salary", "relocation", "special_category")
    job_intent = {key: str(intent_value.get(key) or "").strip()[:1000] for key in job_intent_keys}
    list_shapes = {
        "education": ("start_date", "end_date", "time_range", "education_level", "degree", "school", "college", "major", "study_form", "courses", "research_direction", "thesis", "gpa", "major_rank", "overseas", "minor", "advisor", "summary"),
        "experience": ("start_date", "end_date", "time_range", "work_type", "company", "department", "salary", "role", "location", "summary", "achievements", "referee_name", "referee_role", "referee_contact", "leaving_reason", "subordinate_count"),
        "internships": ("start_date", "end_date", "time_range", "work_type", "company", "department", "salary", "role", "location", "summary", "achievements", "referee_name", "referee_role", "referee_contact", "leaving_reason", "subordinate_count"),
        "projects": ("start_date", "end_date", "time_range", "role", "name", "summary", "responsibility", "outcomes", "link", "bullets", "links"),
        "campus_experience": ("start_date", "end_date", "experience_type", "role", "summary"),
        "awards": ("date", "name", "level", "description"),
        "language_skills": ("language", "certificate", "level", "score", "proficiency", "listening_speaking", "reading_writing"),
        "computer_skills": ("skill_type", "proficiency", "details"),
        "certificates": ("date", "name", "number", "description"),
        "family_members": ("name", "relation", "birth_date", "phone", "company", "role", "political_status"),
        "publications": ("date", "journal", "level", "title", "description", "author_role", "impact_factor", "link"),
        "patents": ("date", "name", "number", "type", "outcome"),
        "portfolio": ("name", "link", "description"),
        "competitions": ("name", "time", "details"),
        "skills": ("category", "text"),
    }
    clean: dict[str, object] = {"basic": basic, "job_intent": job_intent}
    value = dict(value)
    migrate_legacy_internships(value)
    for section, keys in list_shapes.items():
        rows = value.get(section, [])
        if rows is None:
            rows = []
        if not isinstance(rows, list):
            raise ValueError(f"{section} 资料格式无效。")
        if len(rows) > 30:
            raise ValueError(f"{section} 条目不能超过 30 条。")
        cleaned_rows = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"{section} 条目格式无效。")
            normalized = {}
            for key in keys:
                item = row.get(key)
                if key in {"bullets", "links"}:
                    if not isinstance(item, list):
                        item = []
                    normalized[key] = [str(part).strip()[:2000] for part in item[:30] if str(part).strip()]
                else:
                    normalized[key] = str(item or "").strip()[:8000]
            cleaned_rows.append(normalized)
        clean[section] = cleaned_rows
    for key in ("self_evaluation", "hobbies"):
        clean[key] = str(value.get(key) or "").strip()[:8000]
    extra_value = value.get("application_extra", {})
    if extra_value:
        if not isinstance(extra_value, dict):
            raise ValueError("网申补充资料格式无效。")
        extra: dict[str, object] = {}
        for key, item in list(extra_value.items())[:80]:
            safe_key = str(key)[:80]
            if safe_key == "family_members":
                if not isinstance(item, list):
                    raise ValueError("家庭成员格式无效。")
                extra[safe_key] = [
                    {str(name)[:40]: str(text or "").strip()[:1000] for name, text in member.items() if str(name) in {"name", "relation", "company", "occupation", "phone"}}
                    for member in item[:30] if isinstance(member, dict)
                ]
            elif safe_key == "custom_fields":
                if not isinstance(item, dict):
                    raise ValueError("自定义字段格式无效。")
                extra[safe_key] = {
                    str(field_id)[:80]: {
                        "label": str(field.get("label") or "").strip()[:100],
                        "value": str(field.get("value") or "").strip()[:5000],
                        "module": str(field.get("module") or "basic")[:80],
                        "scope": "record" if field.get("scope") == "record" else "module",
                        "record_index": max(0, min(29, int(field.get("record_index") or 0) if str(field.get("record_index") or "0").isdigit() else 0)),
                        "values": {str(index)[:4]: str(text or "").strip()[:5000] for index, text in list((field.get("values") or {}).items())[:30]} if isinstance(field.get("values", {}), dict) else {},
                        **({"source_host": str(field.get("source_host") or "").strip().lower()[:253]} if field.get("source_host") else {}),
                        **({"source_section": str(field.get("source_section") or "").strip()[:100]} if field.get("source_section") else {}),
                        **({"source_frame_host": str(field.get("source_frame_host") or "").strip().lower()[:253]} if field.get("source_frame_host") else {}),
                        **({"collected_at": str(field.get("collected_at") or "")[:40]} if field.get("collected_at") else {}),
                    }
                    for field_id, field in list(item.items())[:80] if isinstance(field, dict)
                }
            else:
                extra[safe_key] = str(item or "").strip()[:5000]
        clean["application_extra"] = extra
    source_updated_at = value.get("source_updated_at")
    if isinstance(source_updated_at, str):
        clean["source_updated_at"] = source_updated_at[:100]
    active_modules = value.get("_activeModules")
    if isinstance(active_modules, list):
        allowed_modules = {"internships", "campus_experience", "computer_skills", "certificates", "family_members", "publications"}
        clean["_activeModules"] = [str(module) for module in active_modules if str(module) in allowed_modules]
    hidden_modules = value.get("_hiddenModules")
    if isinstance(hidden_modules, list):
        allowed_hidden_modules = {"basic", "job_intent", "education", "experience", "internships", "projects", "language_skills", "self_evaluation", "awards", "campus_experience", "computer_skills", "certificates", "family_members", "publications", "hobbies", "patents", "portfolio", "competitions", "skills"}
        clean["_hiddenModules"] = [str(module) for module in hidden_modules if str(module) in allowed_hidden_modules]
    extra_fields = value.get("_extraFields")
    if isinstance(extra_fields, list):
        clean["_extraFields"] = [str(path)[:200] for path in extra_fields[:100] if isinstance(path, str)]
    module_fields = value.get("_moduleFields")
    if isinstance(module_fields, list):
        clean["_moduleFields"] = [str(path)[:200] for path in module_fields[:100] if isinstance(path, str)]
    record_fields = value.get("_recordFields")
    if isinstance(record_fields, list):
        clean["_recordFields"] = [str(path)[:200] for path in record_fields[:300] if isinstance(path, str)]
    hidden_fields = value.get("_hiddenFields")
    if isinstance(hidden_fields, list):
        clean["_hiddenFields"] = [str(path)[:200] for path in hidden_fields[:500] if isinstance(path, str)]
    return clean


def _audit_model_label(model_name: str) -> str:
    """Keep a readable model label only when its configured value is identifier-safe."""
    folded = model_name.casefold()
    if (folded.startswith(("sk-", "api_key", "apikey", "bearer", "token-", "http://", "https://"))
            or "?key=" in folded or "?token=" in folded):
        return "model-" + hashlib.sha256(model_name.encode("utf-8", errors="replace")).hexdigest()[:16]
    if (1 <= len(model_name) <= 80 and model_name[0].isalnum()
            and all(char.isascii() and (char.isalnum() or char in "._:-") for char in model_name)):
        return model_name
    return "model-" + hashlib.sha256(model_name.encode("utf-8", errors="replace")).hexdigest()[:16]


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
    if not bool(getattr(args, "demo", False)):
        schedule_application_maintenance(
            database_path,
            opportunity_catalog_path=Path("config") / "job_catalog_snapshot.json",
            llm_config_path=llm_config_path,
        )
    server = ThreadingHTTPServer((args.host, args.port), handler_type)
    server.daemon_threads = True

    if getattr(args, "command", None) != "start":
        print("Dashboard running")
        print(f"URL: http://{args.host}:{args.port}")
        print("Mode: demo (in-memory sample data)" if getattr(args, "demo", False) else f"Database: {database_path}")
        print("Press Ctrl+C to stop.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
    finally:
        cast(Callable[[], None], getattr(handler_type, "close_agent_resources"))()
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
    def read_dashboard_table() -> DashboardTable:
        return cast(DashboardTable, read_database_table(database_path, sessions_path))

    sync_jobs: dict[str, dict[str, object]] = {}
    sync_jobs_lock = threading.Lock()
    sync_worker_cancellations: dict[str, SyncCancellationToken] = {}
    sync_workers_started: set[str] = set()
    sync_workers_lock = threading.Lock()
    demo_backends: dict[str, DemoBackend] = {}
    demo_backends_lock = threading.Lock()
    audit_notice_lock = threading.Lock()
    audit_notice_reported = False
    conversation_store = None
    default_v2_conversation: dict[str, str | None] = {"id": None}
    if not demo_mode:
        conversation_store = ConversationFileStore(database_path.with_name("agent-conversations"))
        # A dashboard process owns one fresh default conversation. Reloads reuse it;
        # restarting the project starts a new conversation while old file sessions
        # remain available through the history picker.
        try:
            agent_state_store = AgentStateStore(conversation_store)
            agent_state_store.recover_after_restart()
            sync_job_store = SyncJobStore(conversation_store.root / "sync-jobs")
            sync_job_store.recover_after_restart()
            discard_legacy_agent_session_store(database_path.with_name("agent-sessions.sqlite3"))
        except Exception:
            conversation_store.close()
            raise
    else:
        agent_state_store = None
        sync_job_store = None
    active_v2_conversations: set[str] = set()
    active_v2_tasks: dict[str, threading.Event] = {}
    active_v2_approvals: dict[str, dict[str, object]] = {}
    active_v2_lock = threading.Lock()

    def _intent_update_digest(preview: dict[str, str]) -> str:
        canonical = json.dumps(
            {
                "intent_id": preview["intent_id"],
                "company": preview["company"],
                "job_title": preview["job_title"],
                "current_status": preview["current_status"],
                "new_status": preview["new_status"],
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _task_effect_flags(task: dict[str, object]) -> tuple[bool, bool]:
        approvals = cast(list[object], task.get("approvals", []))
        approved_calls = {
            str(approval.get("call_id"))
            for approval in approvals
            if isinstance(approval, dict) and approval.get("status") == "approved"
        }
        tool_steps = cast(list[object], task.get("tool_steps", []))
        steps = [step for step in tool_steps if isinstance(step, dict)]
        unknown = any(
            step.get("risk") == "side_effect" and str(step.get("call_id")) in approved_calls
            and step.get("state") in {"started", "failed"}
            for step in steps
        )
        partial = any(
            step.get("risk") == "side_effect"
            and (step.get("state") == "completed"
                 or str(step.get("call_id")) in approved_calls and step.get("state") in {"started", "failed"})
            for step in steps
        )
        return unknown, partial
    def audit_agent_event(request_id: str, task_id: str, event: str, **fields: object) -> None:
        nonlocal audit_notice_reported
        record: dict[str, object] = {"request_id": request_id, "task_id": task_id, "event": event, **fields}
        try:
            available = append_audit_event(record)
        except Exception:
            available = False
        if not available:
            with audit_notice_lock:
                if not audit_notice_reported:
                    print("Agent runtime audit log unavailable.", file=sys.stderr, flush=True)
                    audit_notice_reported = True

    def audit_privacy_block(request_id: str, task_id: str, purpose: str, categories: list[str] | tuple[str, ...]) -> None:
        audit_agent_event(request_id, task_id, "privacy.blocked", purpose=purpose, categories=list(categories))

    def run_sync_job(
        store_job_id: str,
        *,
        dashboard_job_id: str | None = None,
        record_uuid: str | None = None,
        total_records: int = 0,
        total_companies: int = 0,
        cancellation_token: SyncCancellationToken | None = None,
    ) -> None:
        last_completed_companies = 0

        def update_progress(completed: int, total: int, company: str) -> None:
            nonlocal last_completed_companies
            if sync_job_store is None:
                raise RuntimeError("同步任务存储尚未初始化。")
            actual_total = max(total, total_companies)
            last_completed_companies = max(0, min(completed, actual_total))
            stage = "official_query" if completed < actual_total else "database_write"
            try:
                sync_job_store.update_progress(
                    store_job_id, completed, actual_total, 0, 0, stage,
                )
            except Exception:
                pass
            if dashboard_job_id is not None:
                with sync_jobs_lock:
                    job = sync_jobs.get(dashboard_job_id)
                    if job is not None:
                        job["progress"] = {"completed": completed, "total": total, "company": company}

        try:
            if sync_job_store is None:
                raise RuntimeError("同步任务存储尚未初始化。")
            summary = sync_database(
                database_path=database_path, sessions_path=sessions_path, captures_dir=captures_dir,
                record_uuid=record_uuid,
                progress_callback=update_progress,
                cancellation_token=cancellation_token,
            )
            failure_count = len(summary.failure_details or []) + int(getattr(summary, "database_write_failures", 0) or 0)
            updated = max(0, int(summary.rows_updated))
            was_cancelled = bool(getattr(summary, "cancelled", False))
            actual_total = max(total_companies, 0)
            try:
                sync_job_store.update_progress(
                    store_job_id,
                    last_completed_companies if was_cancelled else actual_total,
                    actual_total, updated, failure_count, "completed",
                )
                state = (
                    "cancelled" if was_cancelled and not updated
                    else "partial_failure" if was_cancelled or (failure_count and updated)
                    else "failed" if failure_count else "succeeded"
                )
                sync_job_store.finish_job(
                    store_job_id, state, updated, failure_count,
                    "cancelled" if state in {"cancelled", "partial_failure"} and was_cancelled
                    else "tool" if failure_count else None,
                )
            except Exception:
                pass
            if dashboard_job_id is not None:
                result = {
                    "summary": summary_to_payload(summary),
                    "table": read_dashboard_table(),
                    "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
                }
                with sync_jobs_lock:
                    if dashboard_job_id in sync_jobs:
                        sync_jobs[dashboard_job_id].update({
                            "state": "cancelled" if state == "cancelled" else "completed",
                            "result": result,
                        })
        except Exception as exc:
            cancelled = bool(cancellation_token and cancellation_token.is_cancelled())
            if sync_job_store is not None:
                try:
                    sync_job_store.finish_job(
                        store_job_id, "outcome_unknown" if cancelled else "failed",
                        0, 1, "outcome_unknown" if cancelled else "tool",
                    )
                except Exception:
                    pass
            if dashboard_job_id is not None:
                with sync_jobs_lock:
                    if dashboard_job_id in sync_jobs:
                        sync_jobs[dashboard_job_id].update({
                        "state": "outcome_unknown" if cancelled else "failed",
                        "error": "取消期间同步结果无法确认；请查看当前投递记录后再决定是否重新同步。" if cancelled else "同步失败；原进度已保留，请查看本地诊断日志。",
                        "diagnostics_id": getattr(exc, "diagnostics_id", ""),
                        "diagnostics_saved": getattr(exc, "diagnostics_saved", False),
                    })
        finally:
            sync_worker_cancellations.pop(store_job_id, None)

    request_context = DashboardRequestContext(
        _audit_length_bucket=_audit_length_bucket,
        _audit_model_label=_audit_model_label,
        _intent_update_digest=_intent_update_digest,
        _task_effect_flags=_task_effect_flags,
        _validated_resume_fill_profile=_validated_resume_fill_profile,
        active_v2_approvals=active_v2_approvals,
        active_v2_conversations=active_v2_conversations,
        active_v2_lock=active_v2_lock,
        active_v2_tasks=active_v2_tasks,
        agent_state_store=agent_state_store,
        audit_agent_event=audit_agent_event,
        build_query_agent=build_query_agent,
        captures_dir=captures_dir,
        conversation_store=conversation_store,
        database_path=database_path,
        default_v2_conversation=default_v2_conversation,
        demo_mode=demo_mode,
        integrate_saved_capture=integrate_saved_capture,
        jd_categories_path=jd_categories_path,
        job_catalog_path=job_catalog_path,
        job_marks_path=job_marks_path,
        llm_config_path=llm_config_path,
        opportunities_path=opportunities_path,
        opportunities_sheet=opportunities_sheet,
        read_dashboard_table=read_dashboard_table,
        run_sync_job=run_sync_job,
        sessions_path=sessions_path,
        sync_job_store=sync_job_store,
        sync_database=sync_database,
        sync_jobs=sync_jobs,
        sync_jobs_lock=sync_jobs_lock,
        sync_worker_cancellations=sync_worker_cancellations,
        sync_workers_lock=sync_workers_lock,
        sync_workers_started=sync_workers_started,
    )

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
            handle_get(self, request_context)

        def do_POST(self) -> None:
            handle_post(self, request_context)

        def log_message(self, format: str, *args: object) -> None:
            print(f"{self.address_string()} - {format % args}")

        def _send_json(self, status: int, payload: dict[str, object]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("X-Content-Type-Options", "nosniff")
            if urlparse(self.path).path.startswith(("/api/agent/", "/api/resume/profile/")):
                self.send_header("Cache-Control", "no-store")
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

        def _send_demo_agent_stream(self, events: object) -> None:
            safe_events = events if isinstance(events, list) else []
            frames = [
                f"event: agent\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                for event in safe_events if isinstance(event, dict)
            ]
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

        def _is_local_agent_request(self, *, require_json: bool = False) -> bool:
            """Protect local Agent data APIs from DNS rebinding and browser CSRF."""
            if not self._is_local_request():
                return False
            allowed_hosts = {"127.0.0.1", "localhost", "::1"}
            try:
                host = urlsplit(f"//{self.headers.get('Host', '')}")
                host_name = (host.hostname or "").lower()
                server_port = getattr(self.server, "server_port", None)
                if not isinstance(server_port, int):
                    return False
                if host_name not in allowed_hosts or host.port != server_port:
                    return False
                origin_header = self.headers.get("Origin")
                if origin_header:
                    origin = urlsplit(origin_header)
                    if (
                        origin.scheme != "http"
                        or (origin.hostname or "").lower() != host_name
                        or origin.port != host.port
                        or origin.path not in {"", "/"}
                        or origin.query
                        or origin.fragment
                    ):
                        return False
                fetch_site = self.headers.get("Sec-Fetch-Site", "").lower()
                if fetch_site and fetch_site not in {"same-origin", "none"}:
                    return False
            except ValueError:
                return False
            if require_json and self.headers.get_content_type().lower() != "application/json":
                return False
            return True

        def _read_json_body(self, *, max_bytes: int | None = None) -> dict[str, object]:
            length = int(self.headers.get("Content-Length") or "0")
            if max_bytes is not None and length > max_bytes:
                raise ValueError(f"上传内容不能超过 {max_bytes // 1_000_000} MB。")
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}

    def close_agent_resources() -> None:
        if conversation_store is not None:
            conversation_store.close()

    DashboardHandler.close_agent_resources = staticmethod(close_agent_resources)  # type: ignore[attr-defined]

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
