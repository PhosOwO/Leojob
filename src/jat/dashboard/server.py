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
from urllib.parse import parse_qs, urlparse, urlsplit
from uuid import UUID, uuid4, uuid5

from jat.dashboard.data import (
    read_categories,
    read_opportunities,
    read_database_table,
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
from jat.storage import application_change_event_cursor, application_change_events_after, applications_as_matches, archive_application, create_job_application_intent, get_active_resume_fill_profile, job_application_companies, job_application_links, job_intent_states, link_job_application, list_applications, save_resume_fill_profile, update_job_application_intent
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


def _migrate_legacy_internships(value: dict[str, object]) -> bool:
    legacy = value.get("experience")
    if not isinstance(legacy, list):
        return False
    def explicitly_internship(row: object) -> bool:
        if not isinstance(row, dict):
            return False
        marker = str(row.get("work_type") or "").strip().casefold()
        if any(negation in marker for negation in ("非实习", "非 internship", "not intern", "non-intern")):
            return False
        return "实习" in marker or "intern" in marker
    moved = [row for row in legacy if explicitly_internship(row)]
    if not moved:
        return False
    current = value.get("internships")
    if current is not None and not isinstance(current, list):
        return False
    existing = current if isinstance(current, list) else []
    value["internships"] = [*existing, *moved]
    value["experience"] = [row for row in legacy if not explicitly_internship(row)]
    return True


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
    _migrate_legacy_internships(value)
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
        handler_type.close_agent_resources()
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
    def read_dashboard_table() -> dict[str, object]:
        return read_database_table(
            database_path, sessions_path,
            opportunity_catalog_path=job_catalog_path,
            llm_config_path=llm_config_path,
        )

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
        approved_calls = {
            str(approval.get("call_id"))
            for approval in task.get("approvals", [])
            if isinstance(approval, dict) and approval.get("status") == "approved"
        }
        steps = [step for step in task.get("tool_steps", []) if isinstance(step, dict)]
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
            summary = sync_database(
                database_path=database_path, sessions_path=sessions_path, captures_dir=captures_dir,
                record_uuid=record_uuid,
                opportunity_catalog_path=job_catalog_path, llm_config_path=llm_config_path,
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

            if route == "/api/resume/profile/active":
                if not self._is_local_agent_request():
                    self._send_json(403, {"ok": False, "error": "local requests only"})
                    return
                profile = get_active_resume_fill_profile(database_path)
                if profile and isinstance(profile.get("profile"), dict) and _migrate_legacy_internships(profile["profile"]):
                    profile = save_resume_fill_profile(database_path, str(profile.get("source_resume_id") or ""), profile["profile"])
                self._send_json(200, {"ok": True, "profile": profile})
                return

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
            if demo_mode and route.startswith("/api/agent/"):
                backend = self._get_demo_backend()
                if route == "/api/agent/conversations":
                    query = parse_qs(urlparse(self.path).query)
                    requested_id = (query.get("conversation_id") or query.get("id") or [None])[0]
                    self._send_json(200, backend.get_agent_conversation(requested_id))
                else:
                    status, payload = backend.get(route)
                    self._send_json(status, payload)
                return
            if route == "/api/agent/conversations":
                if not self._is_local_agent_request():
                    self._send_json(403, {"ok": False, "error": "local requests only"})
                    return
                try:
                    with active_v2_lock:
                        conversations = conversation_store.list_conversations()
                        query = parse_qs(urlparse(self.path).query)
                        requested_id = (query.get("conversation_id") or query.get("id") or [None])[0]
                        if requested_id:
                            loaded = conversation_store.load_conversation(requested_id)
                            conversation_id = requested_id
                            default_v2_conversation["id"] = requested_id
                        elif default_v2_conversation["id"] is not None:
                            conversation_id = str(default_v2_conversation["id"])
                            try:
                                loaded = conversation_store.load_conversation(conversation_id)
                            except ConversationNotFound:
                                default_v2_conversation["id"] = None
                                conversation_id = conversation_store.create_conversation()
                                default_v2_conversation["id"] = conversation_id
                                conversations = conversation_store.list_conversations()
                                loaded = conversation_store.load_conversation(conversation_id)
                        else:
                            conversation_id = conversation_store.create_conversation()
                            default_v2_conversation["id"] = conversation_id
                            conversations = conversation_store.list_conversations()
                            loaded = conversation_store.load_conversation(conversation_id)
                        tasks = agent_state_store.list_tasks(conversation_id)
                        pending_approval_cards = [
                            {
                                "approval_id": approval_id,
                                "tool_name": str(pending.get("tool_name") or ""),
                                "target": str(pending.get("target") or ""),
                                "change": str(pending.get("change") or ""),
                                "expires_at": str(pending.get("expires_at") or ""),
                            }
                            for approval_id, pending in active_v2_approvals.items()
                            if pending.get("conversation_id") == conversation_id
                            and pending.get("decision") is None
                            and isinstance(pending.get("signal"), threading.Event)
                            and not pending["signal"].is_set()
                        ]
                        message_ids = {message["message_id"] for message in loaded["messages"]}
                        repaired_delivery = False
                        for task in tasks:
                            message_id = task.get("delivery_message_id")
                            answer = task.get("delivery_text")
                            if task["state"] == "succeeded" and message_id and answer:
                                if message_id not in message_ids:
                                    conversation_store.append_message(conversation_id, message_id, "assistant", answer)
                                    message_ids.add(message_id)
                                    repaired_delivery = True
                                agent_state_store.mark_delivery_persisted(task["task_id"], message_id)
                        if repaired_delivery:
                            loaded = conversation_store.load_conversation(conversation_id)
                        self._send_json(200, {
                            "ok": True, "conversations": conversations, "tasks": tasks,
                            "pending_approvals": pending_approval_cards, **loaded,
                        })
                except (ConversationStoreError, ConversationNotFound, StateStoreError):
                    self._send_json(500, {"ok": False, "error": "会话无法安全读取。"})
                return
            if route.startswith("/api/agent/sync-jobs/"):
                if not self._is_local_agent_request():
                    self._send_json(403, {"ok": False, "error": "local requests only"})
                    return
                job_id = route.removeprefix("/api/agent/sync-jobs/").strip()
                query = parse_qs(urlparse(self.path).query)
                conversation_values = query.get("conversation_id") or []
                if (len(conversation_values) != 1 or not conversation_values[0]
                        or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", job_id)):
                    self._send_json(400, {"ok": False, "error": "同步任务查询无效。"})
                    return
                sync_job = sync_job_store.get_job(job_id, conversation_values[0])
                if sync_job is None:
                    self._send_json(404, {"ok": False, "error": "同步任务不存在。"})
                    return
                safe_job = sync_tools.project_sync_result(
                    str(sync_job["job_id"]), str(sync_job["state"]), sync_job,
                    int(sync_job["rows_updated"]), int(sync_job["failure_count"]),
                    sync_job["error_code"],
                )
                self._send_json(200, {"ok": True, "job": safe_job})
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
                        "table": read_dashboard_table(),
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
                    table = read_dashboard_table()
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
                elif route == "/api/agent/v2/chat" and status == 200 and self.headers.get("Accept", "").startswith("text/event-stream"):
                    self._send_demo_agent_stream(result.get("events", []))
                else:
                    self._send_json(status, result)
                return
            if route not in {"/api/settings", "/api/settings/test", "/api/sync", "/api/table/company", "/api/table/query", "/api/table/integrate", "/api/table/delete", "/api/jd/categories/regenerate", "/api/jd/manual-upload", "/api/resume/import", "/api/resume/export", "/api/resume/export-docx", "/api/resume/category-advice", "/api/resume/preview", "/api/resume/skills", "/api/resume/skills/delete", "/api/resume/profile/parse", "/api/resume/profile/confirm", "/api/job-catalog/sync", "/api/job-catalog/import", "/api/job-catalog/mark", "/api/job-catalog/favorite", "/api/job-catalog/industry-mappings", "/api/job-catalog/applied", "/api/job-catalog/intents", "/api/job-catalog/intents/update", "/api/agent/v2/chat", "/api/agent/v2/cancel", "/api/agent/v2/approval", "/api/agent/conversations", "/api/agent/sync-jobs/cancel"}:
                self._send_json(404, {"ok": False, "error": "not found"})
                return

            if route in {"/api/resume/profile/parse", "/api/resume/profile/confirm"}:
                if not self._is_local_agent_request(require_json=True):
                    self.close_connection = True
                    self._send_json(403, {"ok": False, "error": "local requests only"})
                    return
                try:
                    payload = self._read_json_body(max_bytes=300_000)
                    source_id = str(payload.get("source_id") or "").strip()[:200]
                    if not source_id:
                        raise ValueError("简历标识不能为空。")
                    if route.endswith("/parse"):
                        resume_text = payload.get("resume_text")
                        if not isinstance(resume_text, str) or not resume_text.strip():
                            raise ValueError("简历文本为空，请先在 Dashboard 中解析或导入简历内容。")
                        parsed_profile = parse_resume_profile(resume_text, config_path=llm_config_path)
                        segments = parsed_profile.pop("_segments", [])
                        field_evidence = parsed_profile.pop("_field_evidence", [])
                        unverified_fields = parsed_profile.pop("_unverified_fields", [])
                        recovered_fields = parsed_profile.pop("_recovered_fields", [])
                        profile = _validated_resume_fill_profile(parsed_profile)
                        profile["_segments"] = segments
                        profile["_field_evidence"] = field_evidence
                        profile["_unverified_fields"] = unverified_fields
                        profile["_recovered_fields"] = recovered_fields
                        profile["source_id"] = source_id
                        profile["source_name"] = str(payload.get("source_name") or "当前简历")[:200]
                        profile["source_updated_at"] = str(payload.get("source_updated_at") or "")[:100]
                        self._send_json(200, {"ok": True, "profile": profile})
                        return
                    profile = _validated_resume_fill_profile(payload.get("profile"))
                    saved = save_resume_fill_profile(database_path, source_id, profile)
                    self._send_json(200, {"ok": True, "profile": saved})
                except (ValueError, json.JSONDecodeError) as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)[:240]})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)[:240]})
                return

            if route == "/api/agent/conversations":
                if not self._is_local_agent_request(require_json=True):
                    self.close_connection = True
                    self._send_json(403, {"ok": False, "error": "local requests only"})
                    return
                try:
                    payload = self._read_json_body(max_bytes=20_000)
                    action = payload.get("action")
                    if action == "create":
                        with active_v2_lock:
                            conversation_id = conversation_store.create_conversation()
                            default_v2_conversation["id"] = conversation_id
                            result = conversation_store.load_conversation(conversation_id)
                    elif action == "delete_all":
                        with active_v2_lock:
                            ids = [item["conversation_id"] for item in conversation_store.list_conversations()]
                            if active_v2_conversations.intersection(ids):
                                self._send_json(409, {"ok": False, "error": "有只读查询仍在运行；未删除任何会话，请稍后重试。"})
                                return
                            for conversation_id in ids:
                                agent_state_store.delete_conversation_state(conversation_id)
                                conversation_store.delete_conversation(conversation_id)
                            default_v2_conversation["id"] = None
                        result = {"deleted": len(ids)}
                    elif action == "delete":
                        conversation_id = payload.get("conversation_id")
                        if not isinstance(conversation_id, str):
                            raise ValueError("会话标识无效。")
                        with active_v2_lock:
                            if conversation_id in active_v2_conversations:
                                self._send_json(409, {"ok": False, "error": "该会话的只读查询仍在运行，请稍后删除。"})
                                return
                            agent_state_store.delete_conversation_state(conversation_id)
                            conversation_store.delete_conversation(conversation_id)
                            if default_v2_conversation["id"] == conversation_id:
                                default_v2_conversation["id"] = None
                        result = {"deleted": True}
                    elif action == "export":
                        conversation_id = payload.get("conversation_id")
                        if not isinstance(conversation_id, str):
                            raise ValueError("会话标识无效。")
                        with active_v2_lock:
                            result = conversation_store.export_data(conversation_id)
                            self._send_json(200, {"ok": True, **result})
                        return
                    elif action == "correct_summary_entry":
                        conversation_id = payload.get("conversation_id")
                        entry_id = payload.get("entry_id")
                        text = payload.get("text")
                        revision = payload.get("expected_revision")
                        if (not isinstance(conversation_id, str) or not isinstance(entry_id, str)
                                or not isinstance(text, str) or not text.strip() or len(text) > 4_000
                                or not isinstance(revision, int) or isinstance(revision, bool)):
                            raise ValueError("摘要修正格式无效。")
                        assert_model_request_safe(text, purpose="agent_request")
                        with active_v2_lock:
                            if conversation_id in active_v2_conversations:
                                raise ValueError("会话正在处理中，请完成后再修正摘要。")
                            result = {"context": conversation_store.correct_context_summary_entry(
                                conversation_id, entry_id, text.strip(), expected_revision=revision,
                            )}
                    elif action == "clear_summary":
                        conversation_id = payload.get("conversation_id")
                        revision = payload.get("expected_revision")
                        if (not isinstance(conversation_id, str) or not isinstance(revision, int)
                                or isinstance(revision, bool)):
                            raise ValueError("摘要清除请求无效。")
                        with active_v2_lock:
                            if conversation_id in active_v2_conversations:
                                raise ValueError("会话正在处理中，请完成后再清除摘要。")
                            conversation_store.clear_context_summary(conversation_id, expected_revision=revision)
                            result = {"context": conversation_store.load_conversation(conversation_id)["context"]}
                    else:
                        raise ValueError("会话操作无效。")
                    self._send_json(200, {"ok": True, **result})
                except PrivacyError:
                    self._send_json(422, {"ok": False, "error": "摘要含有不能保存的个人信息，请先移除后重试。"})
                except ContextRevisionConflict:
                    self._send_json(409, {"ok": False, "error": "摘要已更新，请刷新会话后再试。"})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)[:240]})
                except ConversationNotFound:
                    self._send_json(404, {"ok": False, "error": "会话不存在。"})
                except ConversationStoreError:
                    self._send_json(500, {"ok": False, "error": "会话操作未能安全完成。"})
                except StateStoreError:
                    self._send_json(409, {"ok": False, "error": "任务仍在运行或状态损坏；未删除会话。"})
                return

            if route.startswith("/api/agent/"):
                if not self._is_local_agent_request(require_json=True):
                    self.close_connection = True
                    self._send_json(403, {"ok": False, "error": "Agent requests must be same-origin local JSON."})
                    return
            elif not self._is_local_request():
                self._send_json(403, {"ok": False, "error": "local requests only"})
                return

            if route == "/api/agent/v2/approval":
                try:
                    payload = self._read_json_body(max_bytes=2_000)
                    approval_id = payload.get("approval_id")
                    decision = payload.get("decision")
                    if not isinstance(approval_id, str) or decision not in {"approved", "rejected"}:
                        raise ValueError("确认请求无效。")
                    with active_v2_lock:
                        pending = active_v2_approvals.get(approval_id)
                        if pending is None:
                            self._send_json(409, {"ok": False, "error": "确认已失效，请重新发起操作。"})
                            return
                        task_id = str(pending["task_id"])
                        current_task = agent_state_store.get_task(task_id)
                        signal = pending["signal"]
                        capability = pending["capability"]
                        if not isinstance(signal, threading.Event) or not isinstance(capability, ActiveApproval):
                            raise ValueError("确认请求无效。")
                        if signal.is_set() or current_task["state"] != "awaiting_confirmation":
                            self._send_json(409, {"ok": False, "error": "确认已处理或任务已结束。"})
                            return
                        expires_monotonic = float(pending["expires_monotonic"])
                        actual_decision = str(decision)
                        preview = pending["preview"]
                        if time.monotonic() >= expires_monotonic:
                            actual_decision = "expired"
                        elif actual_decision == "approved":
                            if pending.get("tool_name") == "application_tracking_update":
                                from jat.agent.application_tools import preview_application_intent_update
                                try:
                                    fresh = preview_application_intent_update(
                                        database_path, str(preview["intent_id"]), str(preview["new_status"]),
                                    )
                                except ValueError:
                                    actual_decision = "expired"
                                else:
                                    if _intent_update_digest(fresh) != str(pending["target_digest"]):
                                        actual_decision = "expired"
                            elif pending.get("tool_name") == "job_mark_update":
                                from jat.agent.job_mark_tools import build_job_mark_preview
                                try:
                                    fresh = build_job_mark_preview(
                                        job_catalog_path, job_marks_path,
                                        str(preview["job_id"]), str(preview["new_mark"]),
                                    )
                                except ValueError:
                                    actual_decision = "expired"
                                else:
                                    if fresh.digest != str(pending["target_digest"]):
                                        actual_decision = "expired"
                            elif pending.get("tool_name") == "jd_import":
                                from jat.agent.jd_import_tools import build_jd_import_preview
                                try:
                                    fresh = build_jd_import_preview(
                                        database_path,
                                        str(preview["company"]),
                                        str(preview["job_title"]),
                                        str(preview["source_message_id"]),
                                        str(pending.get("source_text") or ""),
                                    )
                                except ValueError:
                                    actual_decision = "expired"
                                else:
                                    if fresh.digest != str(pending["target_digest"]):
                                        actual_decision = "expired"
                            elif pending.get("tool_name") in {"start_batch_sync", "company_status_query"}:
                                from jat.agent.sync_tools import build_batch_sync_preview, build_company_query_preview
                                try:
                                    if pending.get("tool_name") == "start_batch_sync":
                                        fresh_sync_preview = build_batch_sync_preview(database_path)
                                    else:
                                        fresh_sync_preview = build_company_query_preview(
                                            database_path, sessions_path,
                                            str(pending.get("canonical_args", {}).get("company") or ""),
                                            str(pending.get("canonical_args", {}).get("job_title") or ""),
                                        )
                                except ValueError:
                                    actual_decision = "expired"
                                else:
                                    if fresh_sync_preview.target_digest != str(pending["target_digest"]):
                                        actual_decision = "expired"
                                    elif sync_job_store.active_job() is not None:
                                        actual_decision = "expired"
                            elif pending.get("tool_name") == "archive_company_applications":
                                from jat.agent.archive_tools import build_company_archive_preview
                                try:
                                    fresh_archive_preview = build_company_archive_preview(
                                        database_path,
                                        str(pending.get("canonical_args", {}).get("company") or ""),
                                    )
                                except ValueError:
                                    actual_decision = "expired"
                                else:
                                    if fresh_archive_preview.digest != str(pending["target_digest"]):
                                        actual_decision = "expired"
                            else:
                                actual_decision = "expired"
                        try:
                            record = agent_state_store.consume_approval(
                                approval_id, task_id, str(pending["run_id"]), str(pending["call_id"]),
                                str(pending["target_digest"]), capability,
                                "approved" if actual_decision == "approved" else "expired" if actual_decision == "expired" else "rejected",
                            )
                        except StateStoreError:
                            agent_state_store.expire_approval(approval_id)
                            actual_decision = "expired"
                        pending["decision"] = actual_decision
                        if actual_decision == "approved":
                            if pending.get("tool_name") == "application_tracking_update":
                                pending["approved_expected_status"] = str(preview["current_status"])
                            task_record = agent_state_store.get_task(task_id)
                            agent_state_store.transition_task(
                                task_id, int(task_record["revision"]), "running",
                            )
                        signal.set()
                    if actual_decision == "expired":
                        self._send_json(409, {"ok": False, "error": "确认已过期或目标已变化；操作未执行，请重新发起。"})
                    else:
                        self._send_json(200, {"ok": True, "decision": actual_decision})
                except (ValueError, StateStoreError) as exc:
                    self._send_json(409, {"ok": False, "error": str(exc)[:180]})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "确认无法安全处理。"})
                return

            if route == "/api/agent/v2/cancel":
                try:
                    payload = self._read_json_body(max_bytes=2_000)
                    task_id = payload.get("task_id")
                    if not isinstance(task_id, str):
                        raise ValueError("任务标识无效。")
                    with active_v2_lock:
                        cancellation = active_v2_tasks.get(task_id)
                        current_task = agent_state_store.get_task(task_id)
                        if current_task["state"] == "awaiting_clarification":
                            cancelled_task = agent_state_store.cancel_clarification(
                                task_id, int(current_task["revision"]),
                            )
                            if cancellation is not None:
                                cancellation.set()
                            self._send_json(200, {"ok": True, "task_id": task_id, "state": cancelled_task["state"]})
                            return
                        if cancellation is None:
                            self._send_json(409, {"ok": False, "error": "任务已结束或不在运行。"})
                            return
                        current_task = agent_state_store.get_task(task_id)
                        if current_task["terminal"]:
                            self._send_json(409, {"ok": False, "error": "任务已完成。"})
                            return
                        for approval_id, pending in list(active_v2_approvals.items()):
                            if pending.get("task_id") == task_id and pending.get("decision") is None:
                                agent_state_store.expire_approval(approval_id)
                                pending["decision"] = "rejected"
                                signal = pending.get("signal")
                                if isinstance(signal, threading.Event):
                                    signal.set()
                        cancellation.set()
                    self._send_json(202, {"ok": True, "task_id": task_id, "state": "cancellation_requested"})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)[:160]})
                return

            if route == "/api/agent/sync-jobs/cancel":
                if not self._is_local_agent_request(require_json=True):
                    self.close_connection = True
                    self._send_json(403, {"ok": False, "error": "local requests only"})
                    return
                try:
                    payload = self._read_json_body(max_bytes=2_000)
                    job_id = payload.get("job_id")
                    conversation_id = payload.get("conversation_id")
                    if not isinstance(job_id, str) or not isinstance(conversation_id, str):
                        raise ValueError("同步任务标识无效。")
                    job = sync_job_store.request_cancel(job_id, conversation_id)
                    if job is None:
                        self._send_json(404, {"ok": False, "error": "同步任务不存在。"})
                        return
                    event = sync_worker_cancellations.get(job_id)
                    if event is not None and job["cancel_requested"]:
                        event.cancel()
                    self._send_json(202 if job["state"] == "cancel_requested" else 200, {
                        "ok": True, "job_id": job_id, "state": job["state"],
                        "message": "正在停止；已发出的官网请求会等待结果。" if job["state"] == "cancel_requested" else None,
                    })
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)[:160]})
                return

            if route == "/api/agent/v2/chat":
                run_id = str(uuid4())
                run_started = time.monotonic()
                conversation_id = ""
                task_id: str | None = None
                cancellation = threading.Event()
                last_event_seq = 0
                task_record: dict[str, object] | None = None
                payload: dict[str, object] = {}
                conversation_reserved = False
                user_message_id = str(uuid4())
                assistant_message_id = str(uuid4())
                tool_started_at: dict[str, float] = {}

                def fail_setup_task(error_code: str) -> None:
                    if not task_id:
                        return
                    try:
                        current = agent_state_store.get_task(task_id)
                        if not current["terminal"]:
                            next_state = "failed" if current["state"] == "accepted" else "interrupted"
                            updated = agent_state_store.transition_task(
                                task_id, int(current["revision"]), next_state,
                                error_code=error_code if next_state == "failed" else "connection_lost",
                            )
                            audit_agent_event(
                                run_id, task_id, "request.terminal", state=str(updated["state"]),
                                error_code=classify_error(error_code),
                                duration_ms=max(0, int((time.monotonic() - run_started) * 1000)),
                            )
                    except Exception:
                        pass
                    finally:
                        with active_v2_lock:
                            active_v2_tasks.pop(task_id, None)

                try:
                    payload = self._read_json_body(max_bytes=16_000)
                    prompt = payload.get("message")
                    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8_000:
                        raise ValueError("请输入不超过 8,000 个字符的问题。")
                    conversation_id = payload.get("conversation_id")
                    if not isinstance(conversation_id, str):
                        raise ValueError("请选择一个有效会话。")
                    resume_task_id = payload.get("resume_task_id")
                    question_id = payload.get("question_id")
                    if (resume_task_id is None) != (question_id is None):
                        raise ValueError("澄清恢复信息不完整。")
                    with active_v2_lock:
                        if conversation_id in active_v2_conversations:
                            raise ValueError("该会话已有查询正在运行，请等待完成后再试。")
                        active_v2_conversations.add(conversation_id)
                        conversation_reserved = True
                    loaded_conversation = conversation_store.load_conversation(conversation_id)
                    waiting_tasks = [
                        item for item in agent_state_store.list_tasks(conversation_id)
                        if item["state"] == "awaiting_clarification"
                    ]
                    if resume_task_id is None and waiting_tasks:
                        raise ValueError("请先回答或取消当前等待澄清的任务。")
                    if resume_task_id is not None and any(item["task_id"] != resume_task_id for item in waiting_tasks):
                        raise ValueError("会话中有其他等待澄清的任务，请先处理。")
                    resumed_original_user_message: str | None = None
                    if resume_task_id is not None:
                        if not isinstance(resume_task_id, str) or not isinstance(question_id, str):
                            raise ValueError("澄清恢复信息无效。")
                        prior_task = agent_state_store.get_task(resume_task_id)
                        if prior_task["conversation_id"] != conversation_id:
                            raise ValueError("澄清任务与当前会话不匹配。")
                        pending_question = prior_task.get("pending_question")
                        if (prior_task["state"] != "awaiting_clarification" or not pending_question
                                or pending_question.get("question_id") != question_id):
                            raise ValueError("澄清问题已失效，请重新描述你的问题。")
                        messages_by_id = {item["message_id"]: item for item in loaded_conversation["messages"]}
                        original_message = messages_by_id.get(pending_question["original_message_id"])
                        clarification_message = messages_by_id.get(pending_question["assistant_question_message_id"])
                        if not original_message or not clarification_message:
                            raise ValueError("澄清上下文已不可用，请重新描述你的问题。")
                        if original_message.get("role") == "user" and isinstance(original_message.get("content"), str):
                            resumed_original_user_message = original_message["content"]
                        protected_message_ids = [
                            pending_question["original_message_id"],
                            pending_question["assistant_question_message_id"],
                        ]
                        task_record, _question_ref = agent_state_store.consume_clarification(
                            resume_task_id, int(prior_task["revision"]), conversation_id, question_id, run_id,
                        )
                        task_id = str(task_record["task_id"])
                        conversation_store.append_message(conversation_id, user_message_id, "user", payload["message"].strip())
                    else:
                        protected_message_ids = []
                        conversation_store.append_message(conversation_id, user_message_id, "user", prompt.strip())
                        task_record = agent_state_store.create_task(conversation_id, run_id)
                        task_id = str(task_record["task_id"])
                    audit_agent_event(run_id, task_id, "request.accepted")
                    with active_v2_lock:
                        active_v2_tasks[task_id] = cancellation
                    config = load_llm_config(llm_config_path)
                    audit_agent_event(
                        run_id, task_id, "model.configured",
                        model_label=_audit_model_label(config.model),
                        provider_label="openai_compatible",
                        config_version="pydantic-ai-2.66.0",
                    )
                    agent = build_query_agent(config)
                    from jat.agent.context_assembler import assemble_context
                    from jat.agent.pydantic_app import build_context_model
                    from jat.agent.context_compactor import compact_context
                    from jat.agent.jd_import_intent import explicitly_requests_jd_import
                    from jat.agent.resume_intent import resume_analysis_requested_for_task, user_message_sources

                    loaded_conversation = conversation_store.load_conversation(conversation_id)
                    resume_analysis_allowed = resume_analysis_requested_for_task(
                        prompt.strip(), resumed_original_user_message,
                    )
                    jd_import_allowed = explicitly_requests_jd_import(prompt.strip())
                    jd_sources = {user_message_id: prompt.strip()} if jd_import_allowed else {}
                    context_summary = loaded_conversation["context"]
                    context_budget = 16_000
                    assembly = assemble_context(
                        loaded_conversation["messages"], user_message_id,
                        context_summary.get("entries", []), context_budget,
                        keep_recent_turns=4, protected_message_ids=protected_message_ids,
                    )
                    if assembly.needs_compaction:
                        older = list(assembly.messages_to_summarize)
                        safe_messages = [
                            {
                                "message_id": row["message_id"],
                                "role": row["role"],
                                "content": (
                                    anonymize_user_input(row["content"], purpose="agent_request").text
                                    if row["role"] == "user"
                                    else anonymize_text(row["content"], purpose="agent_request").text
                                ),
                            }
                            for row in older
                        ]
                        prior_generated = [
                            entry for entry in context_summary.get("entries", [])
                            if entry.get("origin") == "generated"
                        ]
                        generated_source_map = {
                            f"summary-{entry['entry_id']}": list(entry["source_message_ids"])
                            for entry in prior_generated
                        }
                        summary_batch = [
                            {
                                "message_id": f"summary-{entry['entry_id']}",
                                "role": "assistant",
                                "content": entry["text"],
                            }
                            for entry in prior_generated
                        ] + safe_messages
                        generated_source_map.update({
                            row["message_id"]: [row["message_id"]] for row in safe_messages
                        })
                        compaction_input_chars = sum(len(row["content"]) for row in older)
                        compaction_started = time.monotonic()
                        try:
                            summaries = asyncio.run(compact_context(
                                build_context_model(config), summary_batch,
                                existing_entries=[
                                    entry for entry in context_summary.get("entries", [])
                                    if entry.get("origin") == "user_corrected"
                                ],
                                privacy_checker=lambda value: assert_model_request_safe(value, purpose="agent_request"),
                            ))
                            for entry in summaries:
                                if entry.get("origin") != "generated":
                                    continue
                                inherited_sources = [
                                    source_id
                                    for batch_id in entry["source_message_ids"]
                                    for source_id in generated_source_map[batch_id]
                                ]
                                entry["source_message_ids"] = list(dict.fromkeys(inherited_sources))
                            summary_chars = sum(len(entry["text"]) for entry in summaries)
                            context_summary = conversation_store.save_context_summary(
                                conversation_id, summaries,
                                expected_revision=int(context_summary["revision"]),
                            )
                        except Exception:
                            audit_agent_event(
                                run_id, task_id, "context.compacted",
                                message_count=len(older),
                                input_chars_bucket=_audit_length_bucket(compaction_input_chars),
                                summary_chars_bucket="0", status="failed",
                            )
                            raise
                        audit_agent_event(
                            run_id, task_id, "context.compacted",
                            message_count=len(older),
                            input_chars_bucket=_audit_length_bucket(compaction_input_chars),
                            summary_chars_bucket=_audit_length_bucket(summary_chars), status="succeeded",
                        )
                        assembly = assemble_context(
                            loaded_conversation["messages"], user_message_id,
                            context_summary.get("entries", []), context_budget,
                            keep_recent_turns=4, protected_message_ids=protected_message_ids,
                        )
                    history_text = "\n".join(
                        f"[{item.role}"
                        + (f", source_message_id={item.source_id}" if item.role == "user" and item.source_type != "summary" else "")
                        + "] " + (
                            anonymize_user_input(item.content, purpose="agent_request").text
                            if item.role == "user"
                            else anonymize_text(item.content, purpose="agent_request").text
                        )
                        for item in assembly.items
                        if item.source_type not in {"summary", "current_message"}
                    )
                    resume_source_rows = [
                        {"message_id": item.source_id, "role": item.role, "content": item.content}
                        for item in assembly.items
                        if item.role == "user" and item.source_type != "summary"
                    ]
                    resume_sources = user_message_sources(
                        resume_source_rows, allowed=resume_analysis_allowed,
                    )
                    exposed_resume_source_ids = list(resume_sources)
                    summary_text = "\n".join(
                        f"[会话摘要，来源消息 {', '.join(item.source_message_ids)}] "
                        f"{anonymize_user_input(item.content, purpose='agent_request').text}"
                        for item in assembly.items if item.source_type == "summary"
                    )
                    current_text = anonymize_user_input(prompt.strip(), purpose="agent_request").text
                    current_label = "用户补充" if protected_message_ids else "当前用户请求"
                    safe_prompt = (
                        "当前会话上下文（历史内容用于理解指代；摘要、历史答复均不代表已验证事实、任务状态或授权）：\n"
                        f"{summary_text}\n{history_text}\n{current_label} (message_id={user_message_id})：{current_text}"
                    )
                    if resume_analysis_allowed:
                        safe_prompt += (
                            "\n本轮用户或其已验证澄清任务明确请求了简历分析。若需要调用 resume_analysis，"
                            "只能引用上文逐条标注的 source_message_id，并确认对应的 user 消息内容是简历材料；"
                            "不得把助手消息、摘要或模型生成文本当作来源。"
                            + (" 可用来源：" + ", ".join(exposed_resume_source_ids) if exposed_resume_source_ids else " 当前上下文没有可用原始简历来源；请先让用户重新提供简历。")
                        )
                    if jd_import_allowed:
                        safe_prompt += (
                            "\n用户在当前请求中明确要求导入 JD。若调用 jd_import，只能使用当前请求的来源 message_id="
                            f"{user_message_id}；对应来源是当前原始用户消息。不得选择历史消息、摘要或助手内容。"
                        )
                    if len(safe_prompt) > 24_000:
                        raise ValueError("当前会话的必要上下文超过安全预算；原始记录已保留，请开始新会话后继续。")
                    assert_model_request_safe(safe_prompt, purpose="agent_request")
                    from jat.agent.pydantic_runtime import ApplicationSearchDeps, stream_applications_run
                    approved_tool_context: dict[str, object] = {}

                    async def approval_gate(tool_name: str, call_id: str, args: dict[str, object]) -> str:
                        nonlocal task_record
                        from jat.agent.pydantic_runtime import AgentEvent

                        if cancellation.is_set():
                            return "rejected"
                        if tool_name in {"start_batch_sync", "company_status_query"}:
                            if sync_job_store.active_job() is not None:
                                return "clarification_required"
                        if tool_name == "application_tracking_update":
                            from jat.agent.application_tools import (
                                ApplicationIntentAmbiguous, ApplicationIntentNotFound,
                                resolve_application_intent_for_update,
                            )
                            try:
                                preview = resolve_application_intent_for_update(
                                    database_path, str(args.get("company") or ""),
                                    str(args.get("job_title") or ""), str(args.get("status") or ""),
                                )
                            except (ApplicationIntentAmbiguous, ApplicationIntentNotFound, ValueError):
                                return "clarification_required"
                            canonical_args = {
                                "company": preview["company"],
                                "job_title": preview["job_title"],
                                "status": preview["new_status"],
                            }
                            digest = _intent_update_digest(preview)
                            target = f"{preview['company']} · {preview['job_title']}"
                            change = f"投递跟踪状态：{preview['current_status'] or '未记录'} → {preview['new_status']}"
                            side_effect_context = {
                                "approved_intent_id": preview["intent_id"],
                                "approved_expected_status": preview["current_status"],
                                "approved_company": canonical_args["company"],
                                "approved_job_title": canonical_args["job_title"],
                            }
                        elif tool_name == "job_mark_update":
                            from jat.agent.job_mark_tools import build_job_mark_preview
                            try:
                                mark_preview = build_job_mark_preview(
                                    job_catalog_path, job_marks_path,
                                    str(args.get("job_id") or ""), str(args.get("mark") or ""),
                                )
                            except ValueError:
                                return "clarification_required"
                            preview = mark_preview.model_dump(mode="json")
                            canonical_args = {
                                "job_id": mark_preview.job_id,
                                "mark": mark_preview.new_mark,
                            }
                            digest = mark_preview.digest
                            target = mark_preview.display_target
                            change = mark_preview.display_change
                            side_effect_context = {
                                "approved_job_id": mark_preview.job_id,
                                "approved_company_key": mark_preview.company_key,
                                "approved_digest": mark_preview.digest,
                                "approved_previous_mark": mark_preview.current_mark,
                                "approved_new_mark": mark_preview.new_mark,
                            }
                        elif tool_name == "jd_import":
                            from jat.agent.jd_import_tools import build_jd_import_preview
                            if not jd_import_allowed:
                                return "clarification_required"
                            source_message_id = str(args.get("source_message_id") or "")
                            source_text = jd_sources.get(source_message_id)
                            if not isinstance(source_text, str):
                                return "clarification_required"
                            try:
                                jd_preview = build_jd_import_preview(
                                    database_path,
                                    str(args.get("company") or ""),
                                    str(args.get("job_title") or ""),
                                    source_message_id,
                                    source_text,
                                )
                            except ValueError:
                                return "clarification_required"
                            preview = jd_preview.model_dump(mode="json")
                            canonical_args = {
                                "company": str(args.get("company") or "").strip(),
                                "job_title": str(args.get("job_title") or "").strip(),
                                "source_message_id": source_message_id,
                            }
                            digest = jd_preview.digest
                            target = jd_preview.display_target
                            change = f"{jd_preview.display_change} 来源：当前用户消息。"
                            side_effect_context = {
                                "approved_record_uuid": jd_preview.record_uuid,
                                "approved_digest": jd_preview.digest,
                                "approved_source_message_id": jd_preview.source_message_id,
                                "approved_source_sha256": jd_preview.source_sha256,
                            }
                        elif tool_name == "start_batch_sync":
                            from jat.agent.sync_tools import build_batch_sync_preview
                            try:
                                sync_preview = build_batch_sync_preview(database_path)
                            except ValueError:
                                return "clarification_required"
                            preview = sync_preview.model_dump(mode="json")
                            canonical_args = {}
                            digest = sync_preview.target_digest
                            target = sync_preview.display_target
                            change = sync_preview.display_change
                            side_effect_context = {
                                "approved_sync_operation": "batch_sync",
                                "approved_sync_digest": sync_preview.target_digest,
                                "approved_sync_record_uuids": sync_preview.record_uuids,
                                "approved_sync_record_uuid": None,
                                "approved_sync_call_id": call_id,
                            }
                        elif tool_name == "company_status_query":
                            from jat.agent.sync_tools import build_company_query_preview
                            try:
                                sync_preview = build_company_query_preview(
                                    database_path, sessions_path,
                                    str(args.get("company") or ""), str(args.get("job_title") or ""),
                                )
                            except ValueError:
                                return "clarification_required"
                            canonical_args = {
                                "company": str(args.get("company") or "").strip(),
                                "job_title": str(args.get("job_title") or "").strip(),
                            }
                            preview = sync_preview.model_dump(mode="json")
                            digest = sync_preview.target_digest
                            target = sync_preview.display_target
                            change = sync_preview.display_change
                            side_effect_context = {
                                "approved_sync_operation": "company_status_query",
                                "approved_sync_digest": sync_preview.target_digest,
                                "approved_sync_record_uuids": sync_preview.record_uuids,
                                "approved_sync_record_uuid": sync_preview.record_uuid,
                                "approved_sync_call_id": call_id,
                            }
                        elif tool_name == "archive_company_applications":
                            from jat.agent.archive_tools import build_company_archive_preview
                            try:
                                archive_preview = build_company_archive_preview(
                                    database_path, str(args.get("company") or ""),
                                )
                            except ValueError:
                                return "clarification_required"
                            canonical_args = {"company": str(args.get("company") or "").strip()}
                            preview = {
                                "company_uuid": archive_preview.company_uuid,
                                "record_uuids": list(archive_preview.record_uuids),
                                "digest": archive_preview.digest,
                                "display_name": archive_preview.display_name,
                            }
                            digest = archive_preview.digest
                            target = archive_preview.display_target
                            change = archive_preview.display_change
                            side_effect_context = {
                                "approved_company_uuid": archive_preview.company_uuid,
                                "approved_record_uuids": list(archive_preview.record_uuids),
                                "approved_digest": archive_preview.digest,
                                "approved_company": canonical_args["company"],
                            }
                        else:
                            return "unavailable"
                        args.clear()
                        args.update(canonical_args)
                        expires = datetime.now(timezone.utc) + timedelta(minutes=5)
                        expires_at = expires.isoformat(timespec="seconds")
                        signal = threading.Event()
                        with active_v2_lock:
                            if cancellation.is_set():
                                return "rejected"
                            current = agent_state_store.get_task(str(task_id))
                            if current["state"] != "running":
                                return "unavailable"
                            steps = {step["call_id"]: step for step in current["tool_steps"]}
                            step = steps.get(call_id)
                            if step is None:
                                current = agent_state_store.record_tool_step(
                                    str(task_id), int(current["revision"]), call_id,
                                    tool_name, "side_effect", "awaiting_confirmation",
                                )
                            elif step["tool_name"] != tool_name or step["risk"] != "side_effect" or step["state"] != "awaiting_confirmation":
                                return "unavailable"
                            current = agent_state_store.transition_task(
                                str(task_id), int(current["revision"]), "awaiting_confirmation",
                            )
                            task_record = current
                            approval, capability = agent_state_store.create_approval(
                                str(task_id), run_id, call_id, tool_name, digest,
                                "medium", expires_at,
                            )
                            task_record = agent_state_store.get_task(str(task_id))
                            pending = {
                                "approval_id": approval["approval_id"], "task_id": str(task_id),
                                "conversation_id": conversation_id, "run_id": run_id, "call_id": call_id,
                                "tool_name": tool_name, "capability": capability, "target_digest": digest,
                                "preview": preview, "approved_context": side_effect_context,
                                "canonical_args": canonical_args, "target": target, "change": change,
                                "source_text": source_text if tool_name == "jd_import" else None,
                                "expires_at": expires_at, "expires_monotonic": time.monotonic() + 300,
                                "signal": signal, "decision": None,
                            }
                            active_v2_approvals[str(approval["approval_id"])] = pending
                            audit_agent_event(run_id, str(task_id), "confirmation.required")
                            try:
                                write_event(AgentEvent(
                                    "approval.requested", conversation_id=conversation_id, run_id=run_id,
                                    seq=last_event_seq + 1, task_id=str(task_id),
                                    approval_id=str(approval["approval_id"]),
                                    tool_name=tool_name,
                                    approval_target=str(pending["target"]), approval_change=str(pending["change"]),
                                    approval_expires_at=expires_at,
                                ))
                            except Exception:
                                agent_state_store.expire_approval(str(approval["approval_id"]))
                                active_v2_approvals.pop(str(approval["approval_id"]), None)
                                raise
                        decision = "expired"
                        try:
                            deadline = time.monotonic() + 300
                            while time.monotonic() < deadline:
                                if signal.is_set():
                                    decision = str(pending.get("decision") or "expired")
                                    break
                                if cancellation.is_set():
                                    break
                                await asyncio.sleep(0.05)
                            if not signal.is_set():
                                with active_v2_lock:
                                    agent_state_store.expire_approval(str(approval["approval_id"]))
                                    pending["decision"] = "expired"
                                    signal.set()
                            if pending.get("decision") == "approved":
                                approved_tool_context.update(pending["approved_context"])
                                decision = "approved"
                                audit_call_id = str(uuid5(UUID(run_id), call_id))
                                audit_agent_event(
                                    run_id, str(task_id), "tool.effect_started",
                                    tool=tool_name, call_id=audit_call_id,
                                )
                            elif pending.get("decision") == "rejected":
                                decision = "rejected"
                            else:
                                decision = "expired"
                            audit_agent_event(
                                run_id, str(task_id), "confirmation.resolved",
                                approved=decision == "approved",
                            )
                            return decision
                        finally:
                            with active_v2_lock:
                                if pending.get("decision") is None:
                                    agent_state_store.expire_approval(str(approval["approval_id"]))
                                    pending["decision"] = "expired"
                                active_v2_approvals.pop(str(approval["approval_id"]), None)

                    def start_agent_sync(
                        tool_name: str, args: dict[str, object], context: dict[str, object],
                    ) -> dict[str, object]:
                        from jat.agent.sync_tools import build_batch_sync_preview, build_company_query_preview

                        operation = "batch_sync" if tool_name == "start_batch_sync" else "company_status_query"
                        if context.get("approved_sync_operation") != operation:
                            raise ValueError("同步审批与操作不匹配。")
                        if operation == "batch_sync":
                            preview = build_batch_sync_preview(database_path)
                            record_uuid = None
                        else:
                            preview = build_company_query_preview(
                                database_path, sessions_path,
                                str(args.get("company") or ""), str(args.get("job_title") or ""),
                            )
                            record_uuid = preview.record_uuid
                        if (preview.target_digest != context.get("approved_sync_digest")
                                or preview.record_uuids != context.get("approved_sync_record_uuids")
                                or record_uuid != context.get("approved_sync_record_uuid")):
                            raise ValueError("同步范围在确认后发生变化，请重新确认。")
                        sync_job = sync_job_store.create_job(
                            conversation_id, str(task_id), run_id,
                            str(context.get("approved_sync_call_id") or ""),
                            operation, preview.target_digest, preview.total_records, preview.total_companies,
                        )
                        if sync_job["state"] in {"queued", "running"}:
                            launch = False
                            with sync_workers_lock:
                                if sync_job["job_id"] not in sync_workers_started:
                                    sync_workers_started.add(str(sync_job["job_id"]))
                                    launch = True
                            if launch:
                                try:
                                    cancel_token = SyncCancellationToken()
                                    sync_worker_cancellations[str(sync_job["job_id"])] = cancel_token
                                    sync_job_store.update_progress(
                                        str(sync_job["job_id"]), 0, preview.total_companies,
                                        0, 0, "queued",
                                    )
                                    worker = threading.Thread(
                                        target=run_sync_job,
                                        kwargs={
                                            "store_job_id": str(sync_job["job_id"]),
                                            "record_uuid": record_uuid,
                                            "total_records": preview.total_records,
                                            "total_companies": preview.total_companies,
                                            "cancellation_token": cancel_token,
                                        },
                                        daemon=True, name=f"jat-agent-sync-{str(sync_job['job_id'])[:8]}",
                                    )
                                    worker.start()
                                except Exception:
                                    with sync_workers_lock:
                                        sync_workers_started.discard(str(sync_job["job_id"]))
                                    sync_worker_cancellations.pop(str(sync_job["job_id"]), None)
                                    latest_job = sync_job_store.get_job(str(sync_job["job_id"]), conversation_id)
                                    if latest_job is not None and latest_job["state"] == "cancelled":
                                        return sync_tools.project_sync_result(
                                            str(latest_job["job_id"]), str(latest_job["state"]), latest_job,
                                            int(latest_job["rows_updated"]), int(latest_job["failure_count"]),
                                            latest_job["error_code"],
                                        )
                                    sync_job_store.finish_job(
                                        str(sync_job["job_id"]), "failed", 0, 1, "tool",
                                    )
                                    raise
                        return sync_tools.project_sync_result(
                            str(sync_job["job_id"]), str(sync_job["state"]), sync_job,
                            int(sync_job["rows_updated"]), int(sync_job["failure_count"]),
                            sync_job["error_code"],
                        )

                    def read_agent_sync_status(job_id: str) -> dict[str, object] | None:
                        sync_job = sync_job_store.get_job(job_id, conversation_id)
                        if sync_job is None:
                            return None
                        return sync_tools.project_sync_result(
                            str(sync_job["job_id"]), str(sync_job["state"]), sync_job,
                            int(sync_job["rows_updated"]), int(sync_job["failure_count"]),
                            sync_job["error_code"],
                        )

                    from jat.agent.application_tools import execute_application_intent_update
                    from jat.agent.archive_tools import execute_company_archive
                    from jat.agent.jd_import_tools import execute_jd_import
                    from jat.agent.job_mark_tools import execute_job_mark_update
                    from jat.executor.diagnostics.store import default_directory
                    deps = ApplicationSearchDeps(
                        database_path=database_path,
                        job_catalog_path=job_catalog_path,
                        job_marks_path=job_marks_path,
                        diagnostics_path=default_directory(),
                        resume_sources=resume_sources,
                        resume_analysis_allowed=resume_analysis_allowed,
                        jd_sources=jd_sources,
                        jd_import_allowed=jd_import_allowed,
                        current_user_request=current_text,
                        resume_categories_path=jd_categories_path,
                        resume_llm_config_path=llm_config_path,
                        tool_context=approved_tool_context,
                        approval_gate=approval_gate,
                        application_update_executor=execute_application_intent_update,
                        job_mark_executor=lambda call_args, context: execute_job_mark_update(
                            call_args, context, privacy_checker=lambda value: assert_model_request_safe(
                                value, purpose="agent_request",
                            ),
                        ),
                        jd_import_executor=lambda call_args, context, source_text: execute_jd_import(
                            call_args, context, source_text, llm_config_path,
                            privacy_checker=lambda value: assert_model_request_safe(
                                value, purpose="agent_request",
                            ),
                        ),
                        sync_starter=start_agent_sync,
                        sync_status_reader=read_agent_sync_status,
                        company_archive_executor=lambda call_args, context: execute_company_archive(
                            call_args, context, privacy_checker=lambda value: assert_model_request_safe(
                                value, purpose="agent_request",
                            ),
                        ),
                        retry_observer=lambda category, attempt: audit_agent_event(
                            run_id, task_id, "retry", category=category, attempt=attempt,
                        ),
                    )
                    if task_record["state"] == "accepted":
                        task_record = agent_state_store.transition_task(
                            task_id, int(task_record["revision"]), "running"
                        )
                except (ValueError, ResumeLlmError) as exc:
                    fail_setup_task("model")
                    if conversation_reserved:
                        with active_v2_lock:
                            active_v2_conversations.discard(conversation_id)
                    self._send_json(409 if payload.get("resume_task_id") else 422,
                                    {"ok": False, "error": str(exc)[:240]})
                    return
                except (ConversationStoreError, ConversationNotFound, StateStoreError):
                    fail_setup_task("agent_run_failed")
                    if conversation_reserved:
                        with active_v2_lock:
                            active_v2_conversations.discard(conversation_id)
                    self._send_json(409 if payload.get("resume_task_id") else 404,
                                    {"ok": False, "error": "澄清任务已失效或会话无法读取。"})
                    return
                except Exception:
                    fail_setup_task("agent_run_failed")
                    if conversation_reserved:
                        with active_v2_lock:
                            active_v2_conversations.discard(conversation_id)
                    self._send_json(503, {"ok": False, "error": "求职助手暂时不可用，请检查模型配置。"})
                    return

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache, no-transform")
                self.send_header("Connection", "keep-alive")
                self.send_header("Transfer-Encoding", "chunked")
                self._send_demo_cookie()
                self.end_headers()

                def write_event(event) -> None:
                    nonlocal last_event_seq
                    payload = event.as_dict()
                    wire_seq = last_event_seq + 1
                    payload["seq"] = wire_seq
                    payload["event_id"] = f"{event.run_id}:{wire_seq}"
                    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                    frame = f"event: agent\ndata: {data}\n\n".encode("utf-8")
                    self.wfile.write(f"{len(frame):X}\r\n".encode("ascii") + frame + b"\r\n")
                    self.wfile.flush()
                    last_event_seq = wire_seq

                async def send_events() -> None:
                    nonlocal task_record
                    pending_answer = None
                    pending_answer_event = None
                    event_stream = stream_applications_run(
                        agent, safe_prompt, deps, run_id=run_id,
                        conversation_id=conversation_id, task_id=task_id,
                    )
                    try:
                        async for event in event_stream:
                            if task_record is not None:
                                task_record = agent_state_store.get_task(str(task_record["task_id"]))
                            if event.type == "assistant.message" and event.text:
                                pending_answer = event.text
                                pending_answer_event = event
                                continue
                            if event.type == "plan.updated" and task_record is not None:
                                if task_record.get("plan") is None:
                                    step_ids = [step.get("step_id") for step in event.plan_steps or []]
                                    task_record = agent_state_store.set_plan(
                                        str(task_record["task_id"]), int(task_record["revision"]), step_ids,
                                    )
                                    audit_agent_event(
                                        run_id, str(task_record["task_id"]), "plan.updated",
                                        step_count=len(event.plan_steps or []),
                                    )
                                else:
                                    # A resumed clarification keeps and reuses the persisted plan.
                                    continue
                            if event.type == "task.step" and task_record is not None:
                                task_record = agent_state_store.update_plan_step(
                                    str(task_record["task_id"]), int(task_record["revision"]),
                                    str(event.step_id or ""), str(event.step_state or ""),
                                )
                                audit_agent_event(
                                    run_id, str(task_record["task_id"]), "step.updated",
                                    step_id=str(event.step_id or ""), state=str(event.step_state or ""),
                                )
                            if event.type == "question.required" and task_record is not None and event.text and event.question_id:
                                with active_v2_lock:
                                    if cancellation.is_set():
                                        raise asyncio.CancelledError
                                    conversation_store.append_message(
                                        conversation_id, assistant_message_id, "assistant", event.text,
                                    )
                                    task_record = agent_state_store.request_clarification(
                                        str(task_record["task_id"]), int(task_record["revision"]),
                                        event.question_id, run_id, user_message_id, assistant_message_id,
                                    )
                            if event.type == "run.awaiting_input" and task_record is not None:
                                with active_v2_lock:
                                    current = agent_state_store.get_task(str(task_record["task_id"]))
                                    if cancellation.is_set() or current["state"] != "awaiting_clarification":
                                        return
                                    audit_agent_event(
                                        run_id, str(task_record["task_id"]), "request.suspended",
                                        duration_ms=max(0, int((time.monotonic() - run_started) * 1000)),
                                    )
                            if event.type in {"tool.started", "tool.completed", "tool.failed"} and task_record is not None:
                                tool_name = str(event.tool_name or "")
                                call_id = str(uuid5(UUID(run_id), str(event.tool_call_id or "unknown")))
                                if event.type == "tool.started":
                                    tool_started_at[call_id] = time.monotonic()
                                    audit_agent_event(
                                        run_id, str(task_record["task_id"]), "tool.started",
                                        tool=tool_name, call_id=call_id,
                                    )
                                else:
                                    started_at = tool_started_at.pop(call_id, time.monotonic())
                                    audit_agent_event(
                                        run_id, str(task_record["task_id"]), event.type,
                                        tool=tool_name, call_id=call_id,
                                        duration_ms=max(0, int((time.monotonic() - started_at) * 1000)),
                                    )
                                risk = "side_effect" if tool_name in {
                                    "application_tracking_update", "job_mark_update", "jd_import",
                                    "start_batch_sync", "company_status_query", "archive_company_applications",
                                } else "read_only"
                                step_state = (
                                    "awaiting_confirmation" if event.type == "tool.started" and risk == "side_effect"
                                    else "started" if event.type == "tool.started"
                                    else "completed" if event.type == "tool.completed" else "failed"
                                )
                                step_call_id = str(event.tool_call_id or "")
                                step = next((item for item in task_record["tool_steps"] if item["call_id"] == step_call_id), None)
                                if step is None or step["state"] in {"awaiting_confirmation", "started"}:
                                    task_record = agent_state_store.record_tool_step(
                                        str(task_record["task_id"]), int(task_record["revision"]),
                                        step_call_id, tool_name, risk, step_state,
                                        "passed" if event.type == "tool.completed" else "failed" if event.type == "tool.failed" else None,
                                    )
                            if event.type == "run.completed" and task_record is not None:
                                if pending_answer is None or pending_answer_event is None:
                                    task_record = agent_state_store.transition_task(
                                        str(task_record["task_id"]), int(task_record["revision"]), "failed",
                                        error_code="result_validation",
                                    )
                                    write_event(event)
                                    continue
                                with active_v2_lock:
                                    if cancellation.is_set():
                                        return
                                    task_record = agent_state_store.complete_task(
                                        str(task_record["task_id"]), int(task_record["revision"]),
                                        assistant_message_id, pending_answer,
                                    )
                                    conversation_store.append_message(
                                        conversation_id, assistant_message_id, "assistant", pending_answer
                                    )
                                    agent_state_store.mark_delivery_persisted(
                                        str(task_record["task_id"]), assistant_message_id
                                    )
                                    audit_agent_event(
                                        run_id, str(task_record["task_id"]), "request.terminal",
                                        state="succeeded",
                                        duration_ms=max(0, int((time.monotonic() - run_started) * 1000)),
                                    )
                                    write_event(pending_answer_event)
                            elif event.type == "run.failed" and task_record is not None:
                                error_code = classify_error(event.error_code)
                                outcome_unknown, partial_effects = _task_effect_flags(task_record)
                                task_record = agent_state_store.transition_task(
                                    str(task_record["task_id"]), int(task_record["revision"]), "failed",
                                    error_code=error_code,
                                    outcome_unknown=outcome_unknown,
                                    partial_effects_possible=partial_effects,
                                )
                                audit_agent_event(
                                    run_id, str(task_record["task_id"]), "request.terminal",
                                    state="failed", error_code=error_code,
                                    duration_ms=max(0, int((time.monotonic() - run_started) * 1000)),
                                )
                                if outcome_unknown:
                                    event = replace(event, error_code="outcome_unknown")
                                elif partial_effects:
                                    event = replace(event, error_code="partial_effects")
                            write_event(event)
                            await asyncio.sleep(0)
                    finally:
                        await event_stream.aclose()

                async def run_until_cancelled() -> None:
                    from jat.agent.pydantic_runtime import AgentEvent

                    stream_task = asyncio.create_task(send_events())

                    def emit_cancelled_terminal() -> None:
                        current_task = agent_state_store.get_task(task_id)
                        if not current_task["terminal"]:
                            previous_plan = current_task.get("plan") or []
                            current_task = agent_state_store.settle_plan_for_cancellation(
                                task_id, int(current_task["revision"]),
                            )
                            settled_by_id = {item["step_id"]: item["state"] for item in current_task.get("plan") or []}
                            for step in previous_plan:
                                state = settled_by_id.get(step["step_id"])
                                if state is not None and state != step["state"]:
                                    write_event(AgentEvent(
                                        "task.step", conversation_id=conversation_id, run_id=run_id,
                                        seq=last_event_seq + 1, task_id=task_id,
                                        step_id=step["step_id"], step_state=state,
                                    ))
                            has_unknown_effect, partial_effects = _task_effect_flags(current_task)
                            current_task = agent_state_store.transition_task(
                                task_id, int(current_task["revision"]), "cancelled", error_code="cancelled",
                                outcome_unknown=has_unknown_effect,
                                partial_effects_possible=partial_effects,
                            )
                            audit_agent_event(
                                run_id, str(task_id), "request.terminal",
                                state="cancelled",
                                error_code="outcome_unknown" if has_unknown_effect else "cancelled",
                                duration_ms=max(0, int((time.monotonic() - run_started) * 1000)),
                            )
                        if current_task["state"] == "cancelled":
                            has_unknown_effect, partial_effects = _task_effect_flags(current_task)
                            write_event(AgentEvent(
                                "run.failed", conversation_id=conversation_id, run_id=run_id,
                                seq=last_event_seq + 1, task_id=task_id,
                                error_code="outcome_unknown" if has_unknown_effect else "partial_effects" if partial_effects else "cancelled",
                            ))

                    while not stream_task.done():
                        if cancellation.is_set():
                            stream_task.cancel()
                            await asyncio.gather(stream_task, return_exceptions=True)
                            try:
                                emit_cancelled_terminal()
                            except (BrokenPipeError, ConnectionResetError, OSError):
                                pass
                            return
                        await asyncio.sleep(0.05)
                    await stream_task
                    if cancellation.is_set():
                        emit_cancelled_terminal()

                try:
                    asyncio.run(run_until_cancelled())
                except (BrokenPipeError, ConnectionResetError, OSError):
                    # Never convert a disconnected stream into a successful delivery.
                    return
                except Exception:
                    # Persist only a safe terminal category; never include provider or tool exception text.
                    return
                finally:
                    if task_id:
                        try:
                            persisted_task = agent_state_store.get_task(task_id)
                            if not persisted_task["terminal"] and persisted_task["state"] != "awaiting_clarification":
                                with active_v2_lock:
                                    for approval_id, pending in list(active_v2_approvals.items()):
                                        if pending.get("task_id") == task_id and pending.get("decision") is None:
                                            agent_state_store.expire_approval(approval_id)
                                            pending["decision"] = "expired"
                                            signal = pending.get("signal")
                                            if isinstance(signal, threading.Event):
                                                signal.set()
                                persisted_task = agent_state_store.get_task(task_id)
                                unknown, partial_effects = _task_effect_flags(persisted_task)
                                agent_state_store.transition_task(
                                    task_id, int(persisted_task["revision"]), "interrupted",
                                    error_code="outcome_unknown" if unknown else "connection_lost",
                                    outcome_unknown=unknown, partial_effects_possible=partial_effects,
                                )
                        except Exception:
                            pass
                    with active_v2_lock:
                        active_v2_conversations.discard(conversation_id)
                        if task_id:
                            active_v2_tasks.pop(task_id, None)
                try:
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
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
                        "table": read_dashboard_table(),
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
                    job_id, company = str(payload.get("job_id") or ""), str(payload.get("company") or "")
                    catalog_row = next((row for row in read_catalog(job_catalog_path, job_marks_path).get("rows", []) if str(row.get("id")) == job_id), None)
                    if not catalog_row or catalog_row.get("company") != company:
                        raise ValueError("岗位机会已变化，请刷新后重试。")
                    apply_url = str(catalog_row.get("apply_url") or "")
                    try:
                        parsed_apply_url = urlsplit(apply_url)
                        _ = parsed_apply_url.port
                    except ValueError:
                        raise ValueError("该岗位没有可用的招聘链接。") from None
                    if (
                        parsed_apply_url.scheme not in {"http", "https"}
                        or not parsed_apply_url.hostname
                        or parsed_apply_url.username is not None
                        or parsed_apply_url.password is not None
                    ):
                        raise ValueError("该岗位没有可用的招聘链接。")
                    result = create_job_application_intent(database_path, job_id, company)
                    company_key = default_catalog().resolve_company_key(company) or normalize_company_key(company)
                    self._send_json(200, {
                        "ok": True, **result, "company_key": company_key,
                        "apply_url": apply_url,
                    })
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
                            "table": read_dashboard_table(),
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
                        "table": read_dashboard_table(),
                        "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
                    })
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "更新投递记录失败，请刷新后重试。"})
                return

            if route == "/api/table/integrate":
                try:
                    payload = self._read_json_body(max_bytes=2_000)
                    result = integrate_saved_capture(
                        company_key=str(payload.get("company_key") or ""),
                        captures_dir=captures_dir,
                        sessions_path=sessions_path,
                        database_path=database_path,
                        llm_config_path=llm_config_path,
                    )
                    self._send_json(
                        200 if result.get("ok") else 422,
                        {
                            **result,
                            "table": read_dashboard_table(),
                            "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
                        },
                    )
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception:
                    self._send_json(500, {"ok": False, "error": "无法解析本机已保存的捕获，请查看本地诊断日志。"})
                return

            if route == "/api/table/query":
                store_job_id = ""
                try:
                    payload = self._read_json_body()
                    record_uuid = str(payload.get("record_uuid") or "").strip()
                    table = read_dashboard_table()
                    try:
                        row_index = table["row_uuids"].index(record_uuid)
                    except (ValueError, AttributeError) as exc:
                        raise ValueError("找不到这条投递记录，请刷新页面后重试。") from exc
                    if not record_uuid or not table["query_enabled"][row_index]:
                        raise ValueError("该公司没有可用的主动查询配置。")
                    preview = sync_tools.build_record_query_preview(
                        database_path, sessions_path, record_uuid,
                    )
                    legacy_job = sync_job_store.create_job(
                        "dashboard_sync", uuid4().hex, uuid4().hex, uuid4().hex,
                        "company_status_query", preview.target_digest,
                        preview.total_records, preview.total_companies,
                    )
                    store_job_id = str(legacy_job["job_id"])
                    sync_job_store.update_progress(
                        store_job_id, 0, preview.total_companies, 0, 0, "queued",
                    )
                    summary = sync_database(
                        database_path=database_path,
                        sessions_path=sessions_path,
                        captures_dir=captures_dir,
                        record_uuid=record_uuid,
                        opportunity_catalog_path=job_catalog_path,
                        llm_config_path=llm_config_path,
                    )
                    failure_count = len(summary.failure_details or []) + int(getattr(summary, "database_write_failures", 0) or 0)
                    sync_job_store.update_progress(
                        store_job_id, preview.total_companies, preview.total_companies,
                        int(summary.rows_updated), failure_count, "completed",
                    )
                    sync_job_store.finish_job(
                        store_job_id,
                        "partial_failure" if failure_count and summary.rows_updated else "failed" if failure_count else "succeeded",
                        int(summary.rows_updated), failure_count, "tool" if failure_count else None,
                    )
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "summary": summary_to_payload(summary),
                            "table": read_dashboard_table(),
                            "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
                        },
                    )
                except (SyncJobActiveError, SyncAlreadyRunning):
                    self._send_json(409, {"ok": False, "error": "已有同步任务正在运行，请先等待完成。"})
                except ValueError as exc:
                    if store_job_id:
                        try: sync_job_store.finish_job(store_job_id, "failed", 0, 1, "tool")
                        except Exception: pass
                    self._send_json(400, {"ok": False, "error": str(exc)})
                except Exception as exc:
                    if store_job_id:
                        try: sync_job_store.finish_job(store_job_id, "failed", 0, 1, "tool")
                        except Exception: pass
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
                        thinking_mode=str(payload.get("thinking_mode") or "non_thinking"),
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

            try:
                preview = sync_tools.build_batch_sync_preview(database_path)
                with sync_jobs_lock:
                    if any(job.get("state") == "running" for job in sync_jobs.values()):
                        self._send_json(409, {"ok": False, "error": "已有同步任务正在运行，请稍后再试。"})
                        return
                    legacy_job = sync_job_store.create_job(
                        "dashboard_sync", uuid4().hex, uuid4().hex, uuid4().hex,
                        "batch_sync", preview.target_digest,
                        preview.total_records, preview.total_companies,
                    )
                    store_job_id = str(legacy_job["job_id"])
                    cancel_token = SyncCancellationToken()
                    sync_worker_cancellations[store_job_id] = cancel_token
                    sync_job_store.update_progress(
                        store_job_id, 0, preview.total_companies, 0, 0, "queued",
                    )
                    job_id = uuid4().hex
                    sync_jobs[job_id] = {
                        "state": "running", "progress": {"completed": 0, "total": preview.total_companies, "company": ""},
                    }
                    completed_ids = [key for key, job in sync_jobs.items() if job.get("state") != "running"]
                    for stale_id in completed_ids[:-24]:
                        sync_jobs.pop(stale_id, None)
                worker = threading.Thread(
                    target=run_sync_job,
                    kwargs={
                        "store_job_id": store_job_id,
                        "dashboard_job_id": job_id,
                        "total_records": preview.total_records,
                        "total_companies": preview.total_companies,
                        "cancellation_token": cancel_token,
                    },
                    daemon=True, name=f"jat-sync-{job_id[:8]}",
                )
                worker.start()
                self._send_json(202, {"ok": True, "job_id": job_id, "state": "running"})
            except SyncJobActiveError:
                self._send_json(409, {"ok": False, "error": "已有同步任务正在运行，请稍后再试。"})
            except Exception:
                if "store_job_id" in locals():
                    sync_worker_cancellations.pop(str(store_job_id), None)
                if "store_job_id" in locals():
                    try: sync_job_store.finish_job(store_job_id, "failed", 0, 1, "tool")
                    except Exception: pass
                self._send_json(500, {"ok": False, "error": "同步任务无法启动。"})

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
                if host_name not in allowed_hosts or host.port != self.server.server_address[1]:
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
