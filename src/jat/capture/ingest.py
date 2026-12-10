from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
import hashlib
import json
import threading
import time
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


from jat.capture import applications_from_capture, capture_path, load_capture
from jat.capture.discovery import discover_candidates
from jat.capture.importer import import_capture_payload, normalize_capture_payload
from jat.capture.llm_discovery import RuleProposalLlm
from jat.capture.llm_discovery import propose_rule_with_llm
from jat.capture.rules import CaptureRule, applications_from_rules, applications_from_rule, empty_rule, load_all_rules
from jat.capture.title_validation import is_valid_job_title
from jat.capture.session_import import import_session_payload_to_sessions
from jat.capture.session_import import SessionImportError
from jat.core.config import load_session_configs
from jat.core.models import RawApplication
from jat.executor import DiagnosticError, current_operation, diagnosed, operation, record_exception, record_issue, record_stage, record_step, recover_issues, stage
from jat.capture.diagnostics import ISSUES, inspect_responses
from jat.executor.diagnostics.store import default_directory
from jat.sync.diagnostics import ISSUES as SYNC_ISSUES
from jat.storage import (database_session, enqueue_capture_rule_proposal, get_capture_rule_proposal,
                         company_uuid_for_key, load_user_capture_rules, pending_capture_rule_proposals, save_user_capture_rule,
                         update_capture_rule_proposal, upsert_capture_applications)
from jat.company import validate_company_key
import re
from jat.core.response import classify_response
from uuid import uuid4


_proposal_threads_lock = threading.Lock()
_proposal_threads: set[tuple[str, str]] = set()


SUMMARY_MESSAGES = {
    "synced": "解析成功",
    "no_applications": "未识别到投递记录，请重新捕获",
    "missing_response_body": "缺少响应数据，请重新捕获",
    "llm_failed": "规则识别失败，请检查模型配置",
    "rule_failed": "规则校验失败，请检查模型配置",
    "save_failed": "保存失败，请启动本地助手后重试",
    "helper_error": "保存失败，请启动本地助手后重试",
    "network_error": "保存失败，请启动本地助手后重试",
    "capture_saved_only": "抓包和会话已保存；投递数据库未更新",
    "empty": "官网暂无投递记录",
    "session_import_failed": "记录已解析，会话配置未保存；请重新登录后捕获",
    "database_write_failed": "记录已解析，数据库保存失败；请检查本地存储后重试",
    "database_write_partial": "部分投递记录写入数据库失败，其余成功记录已保留；请查看本地诊断日志",
    "parse_partial": "部分投递记录未能解析，已写入成功识别的记录；请查看本地诊断日志",
    "site_status_write_failed": "投递记录已写入，但同步状态未更新；请刷新后重试",
    "endpoint_conflict": "接口结果冲突，记录未更新；请重新捕获",
    "response_not_json": "响应格式不符，请重新捕获投递记录",
    "json_invalid": "响应格式无效，请重新捕获",
    "items_path_mismatch": "接口结构已变化，请重新捕获",
}



@dataclass(frozen=True)
class CaptureIngestSummary:
    status: str
    message: str
    requests_seen: int
    json_responses: int
    applications_found: int
    database_rows_written: int
    database_path: str | None = None
    diagnostics_id: str = ""
    diagnostics_status: str = ""
    diagnostics_saved: bool = True
    capture_status: str = "saved"
    parse_status: str = "not_started"
    session_status: str = "not_applicable"
    database_status: str = "not_started"
    sync_state_status: str = "not_applicable"
    database_written: bool = False
    rule_status: str = "not_attempted"
    workflow_status: str = ""
    validation_status: str = "not_started"
    workflow_events: tuple[str, ...] = ()

    def to_payload(self) -> dict[str, object]:
        return asdict(self)


def integrate_saved_capture(
    *, company_key: str, captures_dir: Path, sessions_path: Path, database_path: Path,
    llm_config_path: Path | None = None, llm: RuleProposalLlm | None = None,
    timeout_seconds: float = 90,
) -> dict[str, object]:
    """Replay a saved capture and wait for its isolated rule proposal to finish."""
    key = validate_company_key(company_key)
    saved_capture_path = capture_path(captures_dir, key)
    if not saved_capture_path.is_file():
        raise ValueError("没有找到该公司的已保存捕获；请先导入一次投递记录捕获。")
    payload = load_capture(saved_capture_path)
    captured_key = validate_company_key(str(payload.get("company") or ""))
    if captured_key != key:
        raise ValueError("已保存捕获的公司标识与当前记录不匹配。")

    _, summary = ingest_capture_payload(
        payload=payload, captures_dir=captures_dir, sessions_path=sessions_path,
        database_path=database_path, llm_config_path=llm_config_path, llm=llm,
    )
    capture_uuid = _capture_uuid(payload)
    proposal_id = hashlib.sha256(f"{key}|{capture_uuid}".encode()).hexdigest()[:24]
    task = get_capture_rule_proposal(database_path, proposal_id)
    if task and task["status"] not in {"enabled", "parsed"}:
        _start_rule_proposal(database_path, proposal_id, llm=llm)
        deadline = time.monotonic() + max(0.1, timeout_seconds)
        while time.monotonic() < deadline:
            task = get_capture_rule_proposal(database_path, proposal_id)
            if not task or task["status"] in {"enabled", "parsed", "rejected", "failed"}:
                break
            time.sleep(0.1)

    proposal_status = str(task.get("status") or "") if task else ""
    if proposal_status == "enabled" or (
        summary.session_status == "saved" and summary.sync_state_status == "updated" and summary.database_written
    ):
        return {
            "ok": True, "status": "enabled",
            "message": "接入完成；当前自动查询仅覆盖捕获的首页记录，后续分页暂不支持。",
            "proposal_status": proposal_status or "built_in_rule",
            "capture_summary": {"status": summary.status, "database_rows_written": summary.database_rows_written},
        }
    if proposal_status in {"queued", "running"}:
        return {
            "ok": True, "status": "running", "proposal_status": proposal_status,
            "message": "已读取本机保存的捕获，规则仍在验证中；完成后刷新工作台查看接入状态。",
            "capture_summary": {"status": summary.status, "database_rows_written": summary.database_rows_written},
        }
    if proposal_status == "parsed":
        return {
            "ok": True, "status": "parsed", "proposal_status": proposal_status,
            "message": "已用本次捕获修正投递记录；当前没有可用于主动查询的登录会话。记录已保存，查询接入需完成会话配置。",
            "capture_summary": {"status": summary.status, "database_rows_written": summary.database_rows_written},
        }

    reason = str(task.get("detail") or "") if task else summary.status
    if reason == "SessionImportError":
        message = "这份捕获的投递记录已解析，但未包含登录认证信息，本机也没有该公司的可用会话；记录已保留，自动查询尚未接入。"
    elif reason == "first_page_not_captured":
        message = "已保存的捕获没有首页请求；请从个人投递页首页重新捕获。"
    else:
        message = "未能从已保存的捕获完成自动接入；请检查模型配置和本地诊断日志。"
    return {
        "ok": False, "status": proposal_status or "failed", "proposal_status": proposal_status,
        "message": message,
        "capture_summary": {"status": summary.status, "database_rows_written": summary.database_rows_written},
    }


@diagnosed("capture", "capture_import")
def ingest_capture_payload(
    *,
    payload: dict[str, object],
    captures_dir: Path,
    sessions_path: Path,
    database_path: Path,
    builtin_rules_path: Path | None = None,
    llm_config_path: Path | None = None,
    llm: RuleProposalLlm | None = None,
) -> tuple[Path, CaptureIngestSummary]:
    with stage("capture_read"):
        payload = normalize_capture_payload(payload)
        plugin_events = payload.get("diagnostics")
        for event in (plugin_events if isinstance(plugin_events, list) else [])[:20]:
            if isinstance(event, dict):
                code = str(event.get("code") or "").removeprefix("capture.")
                if code in {"LISTENER_FAILED", "BUFFER_TRUNCATED", "HELPER_UNREACHABLE", "HELPER_AUTH_REJECTED"}:
                    record_issue(ISSUES[code], company=str(event.get("company") or ""),
                                 evidence={"source": "plugin"}, resolved=code.startswith("HELPER_"),
                                 action="本次已重新连接" if code.startswith("HELPER_") else "查看捕获完整性")
        inspect_responses(payload)
        capture_path = import_capture_payload(payload=payload, captures_dir=captures_dir)
        record_step("捕获已保存", evidence={"capture_uuid": payload.get("capture_uuid")})

    company = str(payload.get("company") or "").strip().lower()
    provider = str(payload.get("provider") or "").strip() or None
    requests_seen, json_responses = _capture_counts(payload)
    session_imported = False
    with stage("application_parse", company=company):
        record_step("开始识别投递记录", evidence={"requests_seen": requests_seen, "json_responses": json_responses})
        applications, failure_status, query_session_payload = _extract_applications(
            payload,
            company=company,
            provider=provider,
            builtin_rules_path=builtin_rules_path,
            llm_config_path=llm_config_path,
            llm=llm,
            database_path=database_path,
        )
    if query_session_payload is not None:
        try:
            with stage("session_save", company=company):
                import_session_payload_to_sessions(payload=query_session_payload, sessions_path=sessions_path)
                session_imported = True
                record_step("会话配置已导入本地文件")
        except Exception as exc:
            record_exception(exc, issue=ISSUES["SESSION_IMPORT_FAILED"])
            failure_status = "session_import_failed"
    else:
        record_stage("session_save", "skipped", company=company)
    session_status = "saved" if session_imported else ("failed" if failure_status == "session_import_failed" else "not_applicable")
    parse_issue_codes = {
        event.code for event in (current_operation().events if current_operation() else [])
        if event.severity == "warning" and not event.resolved
    }
    partial_parse_codes = {
        "capture.RECORDS_PARTIALLY_PARSED", "capture.JOB_FIELD_MISSING",
        "capture.APPLICATION_ID_MISSING", "capture.STATUS_FIELD_MISSING",
    }
    parse_status = (
        "partial" if applications and parse_issue_codes & partial_parse_codes
        else "success" if applications
        else "empty" if failure_status == "empty"
        else "partial" if failure_status == "partial"
        else "failed"
    )

    if not applications:
        record_stage("field_validation", "skipped", company=company)
        record_stage("database_write", "skipped", company=company)
        queued_rule_status = "not_attempted"
        if discover_candidates(payload):
            proposal_id = _queue_rule_proposal(
                payload=payload, capture_path=capture_path, company=company,
                database_path=database_path, sessions_path=sessions_path,
                llm_config_path=llm_config_path, llm=llm,
            )
            queued_rule_status = "queued"
            record_issue(ISSUES["RULE_PROPOSAL_PENDING"], company=company,
                         evidence={"proposal_id": proposal_id, "capture_uuid": _capture_uuid(payload),
                                   "applications_found": 0, "database_rows_written": 0})
        if failure_status == "empty":
            status = "empty"
        elif failure_status in {"llm_failed", "rule_failed", "session_import_failed", "endpoint_conflict"}:
            status = failure_status
        else:
            status = _diagnostic_failure_status() or ("missing_response_body" if _has_suspicious_request_without_body(payload) else (failure_status or "no_applications"))
        return capture_path, CaptureIngestSummary(
            status=status,
            message=("捕获已保存；当前尚未识别出可写入记录，规则正在后台提议并回放验证"
                     if queued_rule_status == "queued" else summary_message(status)),
            requests_seen=requests_seen,
            json_responses=json_responses,
            applications_found=0,
            database_rows_written=0,
            parse_status=parse_status, session_status=session_status, database_status="skipped",
            rule_status=queued_rule_status,
            workflow_status="proposal_queued" if queued_rule_status == "queued" else "capture_saved",
            validation_status="pending" if queued_rule_status == "queued" else "not_run",
            workflow_events=("captured", "rule_proposal_queued") if queued_rule_status == "queued" else ("captured",),
        )

    recover_issues({"capture.ITEMS_PATH_MISMATCH", "capture.ENDPOINT_CONFLICT"},
                   stage_name="builtin_rule_parse", evidence={"fallback": "valid_applications"}, company=company)
    with stage("field_validation", company=company):
        if "." in _company_label(payload) and " " not in _company_label(payload):
            record_issue(ISSUES["COMPANY_UNCERTAIN"], action="保留公司绑定，允许修正显示名称")
    applications_to_sync = applications
    try:
        with stage("database_write", company=company):
            updated, write_failures = upsert_capture_applications(
                database_path, applications_to_sync, company_label=_company_label(payload),
                capture_uuid=_capture_uuid(payload), capture_host=_capture_host(payload), captures_dir=captures_dir,
            )
            if updated == 0 and not write_failures:
                raise ValueError("解析结果中没有有效岗位写入数据库")
            record_step("投递记录写入完成", evidence={"applications_found": len(applications), "rows_updated": updated})
    except Exception as exc:
        record_exception(exc, issue=SYNC_ISSUES["WRITE_FAILED"])
        return capture_path, CaptureIngestSummary(status="database_write_failed", message=summary_message("database_write_failed"),
            requests_seen=requests_seen, json_responses=json_responses, applications_found=len(applications),
            database_rows_written=0, parse_status=parse_status, session_status=session_status, database_status="failed")
    rule_status = "not_attempted"
    parsed_with_unverified_rule = any(
        isinstance(item.extra, dict)
        and isinstance(item.extra.get("_capture_evidence"), dict)
        and item.extra["_capture_evidence"].get("rule_source") not in {"builtin", "user"}
        for item in applications
    )
    repairable_parse_warning = parse_status == "partial" and bool(parse_issue_codes & partial_parse_codes)
    if parsed_with_unverified_rule or repairable_parse_warning:
        proposal_id = _queue_rule_proposal(
            payload=payload, capture_path=capture_path, company=company,
            database_path=database_path, sessions_path=sessions_path,
            llm_config_path=llm_config_path, llm=llm,
        )
        rule_status = "queued"
        record_issue(ISSUES["RULE_PROPOSAL_PENDING"], company=company,
                     evidence={"proposal_id": proposal_id, "capture_uuid": _capture_uuid(payload),
                               "applications_found": len(applications), "database_rows_written": updated,
                               "repair_reason": "partial_parse" if repairable_parse_warning else "unverified_parse"})
    sync_state_status = "not_applicable"
    result_status = (failure_status if failure_status == "session_import_failed" else
                     "database_write_partial" if write_failures else
                     "parse_partial" if parse_status == "partial" else "synced")
    try:
        with stage("site_status_write", company=company):
            queried_at = datetime.now().replace(microsecond=0).isoformat(sep=" ")
            fallback_company_uuid = company_uuid_for_key(database_path, company, _company_label(payload))
            with database_session(database_path) as connection:
                capture_host = _capture_host(payload).lower().rstrip(".")
                company_uuids = [str(row[0]) for row in connection.execute(
                    "SELECT DISTINCT company_uuid FROM applications WHERE source_system=? AND company_uuid IS NOT NULL",
                    (capture_host,),
                ).fetchall()]
                if not company_uuids:
                    company_uuids = [fallback_company_uuid]
                changed = 0
                company_changed = 0
                for company_uuid in company_uuids:
                    if session_imported:
                        company_cursor = connection.execute("UPDATE companies SET sync_status='queryable',last_queried_at=?,updated_at=datetime('now') WHERE company_uuid=?", (queried_at, company_uuid))
                    else:
                        company_cursor = connection.execute("UPDATE companies SET last_queried_at=?,updated_at=datetime('now') WHERE company_uuid=?", (queried_at, company_uuid))
                    company_changed += company_cursor.rowcount
                    if session_imported:
                        cursor = connection.execute("UPDATE applications SET sync_status='queryable',last_queried_at=?,updated_at=datetime('now') WHERE company_uuid=?", (queried_at, company_uuid))
                    else:
                        cursor = connection.execute("UPDATE applications SET last_queried_at=?,updated_at=datetime('now') WHERE company_uuid=?", (queried_at, company_uuid))
                    changed += cursor.rowcount
                if company_changed == 0:
                    raise ValueError("没有找到可更新的公司记录")
            record_step("抓包已入库，站点同步状态已单独刷新")
            sync_state_status = "updated"
    except Exception as exc:
        record_exception(exc, issue=ISSUES["SITE_STATUS_UPDATE_FAILED"])
        sync_state_status = "failed"
        result_status = "site_status_write_failed"
    if updated > 0:
        _schedule_application_maintenance(database_path, llm_config_path)
    return capture_path, CaptureIngestSummary(
        status=result_status,
        message=(summary_message(result_status)
                 + ("；自动查询规则正在后台提议并验证" if rule_status == "queued" else "")
                 + ("；当前自动接入仅支持首页记录，后续分页暂不自动同步"
                    if _applications_have_pagination(applications) else "")),
        requests_seen=requests_seen,
        json_responses=json_responses,
        applications_found=len(applications),
        database_rows_written=updated,
        database_path=str(database_path),
        parse_status=parse_status, session_status=session_status,
        database_status="partial" if write_failures else "written",
        sync_state_status=sync_state_status,
        database_written=updated > 0,
        rule_status=rule_status,
        workflow_status="recorded" if updated > 0 else "write_failed",
        validation_status="passed" if updated > 0 else "failed",
        workflow_events=("captured", "candidate_parsed", "validated", "database_written",
                         *(("rule_proposal_queued",) if rule_status == "queued" else
                           ("rule_draft_created", "rule_replay_verified", "rule_enabled") if rule_status == "enabled" else ("rule_not_enabled",))),
    )


def _extract_applications(
    payload: dict[str, object],
    *,
    company: str,
    provider: str | None,
    builtin_rules_path: Path | None,
    llm_config_path: Path | None,
    llm: RuleProposalLlm | None,
    database_path: Path,
) -> tuple[list[RawApplication], str, dict[str, object] | None]:
    try:
        rules = load_all_rules(builtin_path=builtin_rules_path)
        rules.extend(load_user_capture_rules(database_path, company))
    except Exception as exc:
        record_exception(exc, issue=ISSUES["BUILTIN_RULES_INVALID"])
        rules = []
    record_step("开始尝试已验证 builtin 规则", evidence={"candidate_count": sum(rule.company == company for rule in rules)})
    try:
        with stage("builtin_rule_parse", company=company):
            applications, rule = applications_from_rules(payload, company=company, rules=rules)
    except Exception as exc:
        record_exception(exc, issue=ISSUES["ENDPOINT_CONFLICT"] if isinstance(exc, DiagnosticError) else None)
        applications, rule = [], None
    if applications and rule is not None:
        try:
            generic = applications_from_capture(payload, company=company, provider=provider)
        except DiagnosticError:
            generic = []
        rule_request_index = _application_request_index(applications)
        rule_by_id = {item.source_id: item for item in applications if item.source_id}
        for item in generic:
            evidence = item.extra.get("_capture_evidence") if isinstance(item.extra, dict) else None
            generic_request_index = evidence.get("request_index") if isinstance(evidence, dict) else None
            # The generic parser may infer a different set of fields from the exact
            # same response (for example atsPositionId/stageId instead of the
            # verified positionName/stageName). That is parser disagreement, not an
            # independent endpoint contradiction; the validated rule is authoritative.
            if rule_request_index is not None and generic_request_index == rule_request_index:
                continue
            prior = rule_by_id.get(item.source_id) if item.source_id else None
            if prior and (prior.job_title != item.job_title or (item.raw_status != "UNKNOWN" and prior.raw_status != item.raw_status)):
                record_issue(ISSUES["ENDPOINT_CONFLICT"], company=company,
                             evidence={"source_id": item.source_id, "rule_title": prior.job_title,
                                       "generic_title": item.job_title, "rule_status": prior.raw_status,
                                       "generic_status": item.raw_status})
                return [], "endpoint_conflict", None
        record_step("builtin 规则命中", evidence={"items_path": rule.items_path, "job_title_path": rule.job_title_path,
                    "status_path": rule.status_path, "applications_found": len(applications)})
        source_evidence = next((item.extra.get("_capture_evidence") for item in applications
                                if isinstance(item.extra, dict) and isinstance(item.extra.get("_capture_evidence"), dict)), {})
        return applications, "", _session_payload_from_rule(payload, rule,
            request_index=source_evidence.get("request_index") if isinstance(source_evidence, dict) else None)
    record_step("builtin 规则未能解析，尝试通用解析")
    known_empty = empty_rule(payload, company, rules)
    if known_empty is not None:
        recover_issues({"capture.ITEMS_PATH_MISMATCH", "capture.RECORDS_PARTIALLY_PARSED",
                        "capture.JOB_FIELD_MISSING", "capture.STATUS_FIELD_MISSING",
                        "capture.APPLICATION_ID_MISSING", "capture.ENDPOINT_CONFLICT"},
                       stage_name="builtin_rule_parse", evidence={"fallback": "known_empty_result"}, company=company)
        record_step("已验证的个人投递接口返回空列表，保留历史数据")
        return [], "empty", _session_payload_from_rule(payload, known_empty, require_empty=True)

    try:
        with stage("generic_parse", company=company):
            applications = applications_from_capture(payload, company=company, provider=provider)
    except DiagnosticError as exc:
        record_exception(exc, issue=ISSUES["ENDPOINT_CONFLICT"])
        return [], "endpoint_conflict", None
    except Exception as exc:
        record_exception(exc)
        applications = []
    if applications:
        recover_issues({"capture.ITEMS_PATH_MISMATCH", "capture.RECORDS_PARTIALLY_PARSED",
                        "capture.JOB_FIELD_MISSING", "capture.STATUS_FIELD_MISSING",
                        "capture.APPLICATION_ID_MISSING", "capture.ENDPOINT_CONFLICT",
                        "capture.BUILTIN_RULES_INVALID"},
                       stage_name="builtin_rule_parse", evidence={"fallback": "generic_parse"}, company=company)
        record_step("通用解析回退成功，前序规则失败已恢复", evidence={"applications_found": len(applications)})
        source_evidence = next((item.extra.get("_capture_evidence") for item in applications
                                if isinstance(item.extra, dict) and isinstance(item.extra.get("_capture_evidence"), dict)), {})
        # Generic parsing is sufficient for this capture's immediate database write.
        # Query configuration is saved later, only after the asynchronous rule proposal replays.
        return applications, "", None

    candidates = discover_candidates(payload)
    record_step("候选接口筛选完成，进入规则发现回退", evidence={"candidate_count": len(candidates), "fallback": "rule_discovery"})
    for candidate in candidates:
        record_step("候选接口证据", evidence={"url_path": candidate.url_path, "method": candidate.method,
                    "items_path": candidate.array_path, "request_index": candidate.request_index,
                    "score": candidate.score, "confidence": "high" if candidate.score >= 90 else "medium" if candidate.score >= 60 else "low"})
    if not candidates:
        confirmed_failure = _matching_failed_response(payload, company, rules)
        if confirmed_failure:
            return [], confirmed_failure, None
        record_issue(ISSUES["APPLICATION_ENDPOINT_NOT_FOUND"])
        return [], "no_applications", None

    record_issue(ISSUES["APPLICATION_ENDPOINT_NOT_FOUND"], evidence={"candidate_count": len(candidates)})
    return [], "no_applications", None


def _matching_failed_response(payload: dict[str, object], company: str, rules: list[CaptureRule]) -> str:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        return ""
    for rule in rules:
        if rule.company != company:
            continue
        for request in requests:
            if not isinstance(request, dict):
                continue
            if str(request.get("method") or "GET").upper() != rule.method or rule.url_contains not in str(request.get("url") or ""):
                continue
            kind = classify_response(request).get("kind")
            status = {"required_field_missing": "request_field_missing", "login_invalid": "login_invalid",
                      "permission_denied": "permission_denied", "http_error": "http_error",
                      "business_rejected": "response_rejected", "undetermined": "response_undetermined",
                      "invalid_json": "json_invalid", "non_json": "response_not_json"}.get(str(kind), "")
            if status:
                return status
    return ""


def _application_request_index(applications: list[RawApplication]) -> int | None:
    for application in applications:
        evidence = application.extra.get("_capture_evidence") if isinstance(application.extra, dict) else None
        index = evidence.get("request_index") if isinstance(evidence, dict) else None
        if isinstance(index, int):
            return index
    return None


def _queue_rule_proposal(
    *, payload: dict[str, object], capture_path: Path, company: str,
    database_path: Path, sessions_path: Path, llm_config_path: Path | None,
    llm: RuleProposalLlm | None,
) -> str:
    capture_uuid = _capture_uuid(payload)
    proposal_id = hashlib.sha256(f"{company}|{capture_uuid}".encode()).hexdigest()[:24]
    proposal_id = enqueue_capture_rule_proposal(
        database_path, proposal_id=proposal_id, company_key=company, source_capture_uuid=capture_uuid,
        capture_path=capture_path, sessions_path=sessions_path, llm_config_path=llm_config_path,
    )
    if llm_config_path is not None or llm is not None:
        # Keep authenticated headers only in the short-lived worker closure.
        # The durable latest-capture file is intentionally credential-free.
        _start_rule_proposal(database_path, proposal_id, llm=llm, capture_payload=payload)
    return proposal_id


def resume_pending_capture_rule_proposals(database_path: Path) -> None:
    """Resume durable proposal jobs after the local helper starts."""
    marker = "capture_rule_retry_optional_fingerprint_v1"
    with database_session(database_path) as connection:
        completed = connection.execute("SELECT 1 FROM app_metadata WHERE key=?", (marker,)).fetchone()
        if completed is None:
            retryable = connection.execute(
                "SELECT proposal_id,capture_path FROM capture_rule_proposals "
                "WHERE status='failed' AND detail IN ('ValueError','ResumeLlmError')"
            ).fetchall()
            for row in retryable:
                if Path(str(row["capture_path"])).is_file():
                    connection.execute(
                        "UPDATE capture_rule_proposals SET status='queued',detail='',updated_at=datetime('now') "
                        "WHERE proposal_id=?",
                        (row["proposal_id"],),
                    )
            connection.execute("INSERT OR REPLACE INTO app_metadata(key,value) VALUES(?,?)", (marker, "1"))
    for task in pending_capture_rule_proposals(database_path):
        _start_rule_proposal(database_path, str(task["proposal_id"]))


def auto_process_unintegrated_captures(
    *, captures_dir: Path, sessions_path: Path, database_path: Path,
    llm_config_path: Path | None = None,
) -> None:
    """Replay saved captures for active companies that lack query configuration."""
    def run() -> None:
        sessions = load_session_configs(sessions_path)
        with database_session(database_path) as connection:
            company_keys = {
                str(row[0]).strip().lower()
                for row in connection.execute(
                    "SELECT DISTINCT company_key FROM applications WHERE is_archived=0"
                ).fetchall()
                if str(row[0] or "").strip()
            }

        for path in sorted(captures_dir.glob("*-latest.json")):
            try:
                capture = normalize_capture_payload(load_capture(path))
                company = validate_company_key(str(capture.get("company") or ""))
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            if company.lower() not in company_keys:
                continue
            session = sessions.get(company.lower())
            if session and (not session.enabled or session.mode == "manual_query"):
                continue
            if session and session.applications is not None:
                continue

            capture_uuid = _capture_uuid(capture)
            proposal_id = hashlib.sha256(f"{company}|{capture_uuid}".encode()).hexdigest()[:24]
            prior = get_capture_rule_proposal(database_path, proposal_id)
            # Retry the earlier model-only failure once through the structural
            # fallback; leave missing-auth and unsupported captures for user action.
            if prior and prior.get("status") in {"failed", "rejected"} and prior.get("detail") != "ResumeLlmError":
                continue
            ingest_capture_payload(
                payload=capture, captures_dir=captures_dir, sessions_path=sessions_path,
                database_path=database_path, llm_config_path=llm_config_path,
            )

    threading.Thread(target=run, daemon=True, name="jat-unintegrated-capture-replay").start()


def _start_rule_proposal(
    database_path: Path, proposal_id: str, *, llm: RuleProposalLlm | None = None,
    capture_payload: dict[str, object] | None = None,
) -> None:
    key = (str(database_path.resolve()), proposal_id)
    with _proposal_threads_lock:
        if key in _proposal_threads:
            return
        _proposal_threads.add(key)

    def run() -> None:
        try:
            _process_rule_proposal(database_path, proposal_id, llm=llm, capture_payload=capture_payload)
        finally:
            with _proposal_threads_lock:
                _proposal_threads.discard(key)

    threading.Thread(target=run, daemon=True, name=f"jat-rule-proposal-{proposal_id[:8]}").start()


def _process_rule_proposal(
    database_path: Path, proposal_id: str, *, llm: RuleProposalLlm | None = None,
    capture_payload: dict[str, object] | None = None,
) -> None:
    task = get_capture_rule_proposal(database_path, proposal_id)
    if not task or task["status"] in {"enabled", "parsed", "rejected", "failed"}:
        return
    update_capture_rule_proposal(database_path, proposal_id, "running")
    captures_dir = Path(str(task["capture_path"])).parent
    with operation(feature="capture", name="rule_proposal", directory=default_directory(captures_dir.parent)):
        company = str(task["company_key"])
        capture_path = Path(str(task["capture_path"]))
        try:
            capture = capture_payload if capture_payload is not None else json.loads(capture_path.read_text(encoding="utf-8"))
            if not isinstance(capture, dict):
                raise ValueError("capture payload must be an object")
            discovered = discover_candidates(capture)
            if not discovered:
                update_capture_rule_proposal(database_path, proposal_id, "rejected", "no_structural_candidates")
                record_issue(ISSUES["RULE_PROPOSAL_FAILED"], company=company,
                             evidence={"proposal_id": proposal_id, "reason": "no_structural_candidates"})
                return
            requests = capture.get("requests")
            candidates = [candidate for candidate in discovered
                          if isinstance(requests, list)
                          and 0 <= candidate.request_index < len(requests)
                          and isinstance(requests[candidate.request_index], dict)
                          and _is_first_page_request(requests[candidate.request_index])]
            if not candidates:
                update_capture_rule_proposal(database_path, proposal_id, "rejected", "first_page_not_captured")
                record_issue(ISSUES["RULE_PROPOSAL_FAILED"], company=company,
                             evidence={"proposal_id": proposal_id, "reason": "first_page_not_captured"})
                return

            # Discovery sees only this capture. No builtin or user rule is loaded
            # into candidate ranking or replay, so an existing rule cannot validate itself.
            record_step("规则提议以隔离模式开始", evidence={
                "proposal_id": proposal_id, "candidate_count": len(discovered),
                "non_first_page_candidates_excluded": len(discovered) - len(candidates),
            })
            try:
                rule = propose_rule_with_llm(
                    company=company, candidates=candidates,
                    config_path=Path(str(task["llm_config_path"])) if task.get("llm_config_path") else None,
                    llm=llm,
                )
            except Exception as exc:
                from jat.resume.llm import ResumeLlmError

                if not isinstance(exc, ResumeLlmError):
                    raise
                rule = _propose_structural_rule(company, candidates)
                record_step("模型规则提议不可用，改用高置信结构规则")
            selected = next((candidate for candidate in candidates
                             if candidate.method == rule.method
                             and candidate.array_path == rule.items_path
                             and rule.url_contains in urlparse(candidate.url).netloc + urlparse(candidate.url).path), None)
            if selected is None:
                raise ValueError("proposal lacks an evidence-backed request")
            from jat.capture.discovery import _is_identity_field
            id_is_supported = bool(
                rule.id_path and rule.id_path in selected.id_paths and _is_identity_field(rule.id_path)
            )
            if not id_is_supported and selected.applied_at_path:
                # A semantically unverified ID must not block a safe local
                # fingerprint when the captured application time is supported.
                rule = replace(
                    rule, id_path=None, id_paths=(),
                    applied_at_path=selected.applied_at_path,
                    applied_at_paths=(selected.applied_at_path,),
                )
            if (rule.job_title_path not in selected.job_title_paths
                    or rule.status_path not in selected.status_paths
                    or (rule.id_path and not id_is_supported)
                    or (not rule.id_path and (not rule.applied_at_path
                                              or rule.applied_at_path not in selected.applied_at_paths))
                    or rule.applied_at_path and rule.applied_at_path not in selected.applied_at_paths):
                raise ValueError("proposed field paths are not supported by the discovered sample structure")
            if not isinstance(requests, list) or not 0 <= selected.request_index < len(requests):
                raise ValueError("selected request is missing")
            request = requests[selected.request_index]
            if not isinstance(request, dict) or not _is_first_page_request(request):
                raise ValueError("selected request is not the first page")
            items = _capture_value_at_path(request.get("responseJson"), rule.items_path) if isinstance(request, dict) else None
            if not isinstance(items, list) or not items or any(not isinstance(item, dict) for item in items):
                raise ValueError("proposed list path does not resolve to a complete record array")
            replayed = applications_from_rule(capture, rule, diagnostics=False, request_index=selected.request_index)
            if len(replayed) != len(items) or any(
                (not app.source_id and not _capture_source_fingerprint(app))
                or not _valid_proposed_title(app.job_title) for app in replayed
            ):
                raise ValueError("proposed rule did not parse every row with a stable ID or local fingerprint")
            identities = [app.source_id or _capture_source_fingerprint(app) for app in replayed]
            if len(set(identities)) != len(replayed):
                raise ValueError("proposed record identities collide within the sample")
            session_payload = _session_payload_from_rule(capture, rule, request_index=selected.request_index)
            updated, write_failures = upsert_capture_applications(
                database_path, replayed, company_label=_company_label(capture),
                capture_uuid=str(task["source_capture_uuid"]), capture_host=_capture_host(capture),
                captures_dir=capture_path.parent,
            )
            if write_failures or updated != len(replayed):
                raise ValueError("replayed records were not all written successfully")
            _schedule_application_maintenance(
                database_path, Path(str(task["llm_config_path"])) if task.get("llm_config_path") else None,
            )
            record_step("当前捕获已通过修正规则完整回放并写入 SQL", evidence={"record_count": len(replayed)})
            parsed = urlparse(selected.url)
            rule_id = hashlib.sha256(f"{company}|{parsed.netloc}|{rule.method}|{parsed.path}".encode()).hexdigest()[:24]
            version = save_user_capture_rule(database_path, rule, rule_id=rule_id,
                                             source_capture_uuid=str(task["source_capture_uuid"]))
            session_error = "SessionImportError" if session_payload is None else ""
            if session_payload is not None:
                try:
                    if not _session_payload_has_auth(session_payload, Path(str(task["sessions_path"]))):
                        raise SessionImportError("capture and existing session config have no usable auth header")
                    import_session_payload_to_sessions(
                        payload=session_payload, sessions_path=Path(str(task["sessions_path"])),
                    )
                except (SessionImportError, OSError, ValueError) as exc:
                    session_error = type(exc).__name__
            if session_error:
                update_capture_rule_proposal(database_path, proposal_id, "parsed", f"{rule_id}:{version}:{session_error}")
                record_issue(ISSUES["RULE_PROPOSAL_PARSED"], company=company,
                             evidence={"proposal_id": proposal_id, "rule_id": rule_id,
                                       "version": version, "record_count": len(replayed),
                                       "session_status": "unavailable"})
            else:
                company_uuid = company_uuid_for_key(database_path, company, _company_label(capture))
                with database_session(database_path) as connection:
                    connection.execute("UPDATE applications SET sync_status='queryable',updated_at=datetime('now') WHERE company_uuid=?",
                                       (company_uuid,))
                update_capture_rule_proposal(database_path, proposal_id, "enabled", f"{rule_id}:{version}")
                record_issue(ISSUES["RULE_PROPOSAL_ENABLED"], company=company,
                             evidence={"proposal_id": proposal_id, "rule_id": rule_id, "version": version,
                                       "request_index": selected.request_index, "record_count": len(replayed),
                                       "pagination_detected": bool(selected.pagination_fields),
                                       "query_scope": "first_page_only"})
        except Exception as exc:
            update_capture_rule_proposal(database_path, proposal_id, "failed", type(exc).__name__)
            record_issue(ISSUES["RULE_PROPOSAL_FAILED"], company=company,
                         evidence={"proposal_id": proposal_id, "failure_type": type(exc).__name__,
                                   "failure_reason": _proposal_failure_reason(exc)})


def _proposal_failure_reason(exc: Exception) -> str:
    message = str(exc)
    reasons = {
        "proposal lacks an evidence-backed request": "request_not_selected",
        "proposed field paths are not supported by the discovered sample structure": "unsupported_field_paths",
        "selected request is missing": "selected_request_missing",
        "selected request is not the first page": "first_page_not_captured",
        "proposed list path does not resolve to a complete record array": "list_path_mismatch",
        "proposed rule did not parse every row with a stable ID or local fingerprint": "record_identity_missing",
        "proposed record identities collide within the sample": "record_identity_collision",
        "proposed rule did not parse every sample row with a stable ID and readable title": "record_replay_incomplete",
        "proposal lacks an evidence-backed request or official application ID path": "official_identity_missing",
    }
    return reasons.get(message, "proposal_or_replay_error")


def _valid_proposed_title(value: str) -> bool:
    text = " ".join(str(value or "").split())
    if not 2 <= len(text) <= 100 or text.isdigit():
        return False
    return (
        is_valid_job_title(text)
        and not bool(re.fullmatch(r"[0-9a-fA-F-]{32,}", text))
        and not text.startswith(("http://", "https://"))
    )


def _capture_source_fingerprint(application: RawApplication) -> str | None:
    from jat.persistence.applications import _capture_source_fingerprint as fingerprint

    return fingerprint(application)


def _schedule_application_maintenance(database_path: Path, llm_config_path: Path | None) -> None:
    from jat.dashboard.data import schedule_application_maintenance

    schedule_application_maintenance(
        database_path,
        opportunity_catalog_path=Path("config") / "job_catalog_snapshot.json",
        llm_config_path=llm_config_path,
    )


def _propose_structural_rule(company: str, candidates: list[object]) -> CaptureRule:
    """Create a conservative rule only when one structural candidate is decisive."""
    from jat.capture.discovery import CandidateEvidence, _is_identity_field

    usable = [candidate for candidate in candidates
              if isinstance(candidate, CandidateEvidence)
              and candidate.job_title_path and candidate.status_path
              and ((candidate.id_path and _is_identity_field(candidate.id_path))
                   or candidate.applied_at_path)]
    distinct: dict[tuple[object, ...], CandidateEvidence] = {}
    for candidate in usable:
        parsed = urlparse(candidate.url)
        key = (candidate.method, parsed.netloc.lower(), parsed.path, candidate.array_path,
               candidate.job_title_path, candidate.status_path, candidate.id_path, candidate.applied_at_path)
        existing = distinct.get(key)
        if existing is None or candidate.score > existing.score:
            distinct[key] = candidate
    ranked = sorted(distinct.values(), key=lambda item: item.score, reverse=True)
    if not ranked or ranked[0].score < 100:
        raise ValueError("no_high_confidence_structural_candidate")
    if len(ranked) > 1 and ranked[0].score - ranked[1].score < 50:
        raise ValueError("ambiguous_structural_candidates")

    selected = ranked[0]
    parsed = urlparse(selected.url)
    if not parsed.netloc or not parsed.path:
        raise ValueError("structural_candidate_has_no_stable_endpoint")
    return CaptureRule(
        company=company,
        method=selected.method,
        url_contains=parsed.netloc.lower() + parsed.path,
        items_path=selected.array_path,
        job_title_path=selected.job_title_path,
        status_path=selected.status_path,
        id_path=selected.id_path or None,
        applied_at_path=selected.applied_at_path or None,
        job_title_paths=(selected.job_title_path,),
        status_paths=(selected.status_path,),
        id_paths=(selected.id_path,) if selected.id_path else (),
        applied_at_paths=(selected.applied_at_path,) if selected.applied_at_path else (),
        status_map={},
        kind="list",
        source="llm",
    )


def _applications_have_pagination(applications: list[RawApplication]) -> bool:
    return any(
        isinstance(evidence, dict) and bool(evidence.get("pagination_fields"))
        for application in applications
        if isinstance(application.extra, dict)
        for evidence in [application.extra.get("_capture_evidence")]
    )


def _session_payload_has_auth(session_payload: dict[str, object], sessions_path: Path) -> bool:
    auth_names = {"cookie", "authorization", "csrftoken", "x-csrf", "x-csrf-token", "x-xsrf-token", "ajsessionid"}

    def has_auth(headers: object) -> bool:
        if not isinstance(headers, dict):
            return False
        return any(str(headers.get(name) or headers.get(name.title()) or "").strip() for name in auth_names)

    captured_headers = session_payload.get("headers")
    if has_auth(captured_headers):
        return True
    if session_payload.get("headers_complete") is True:
        return False
    company = str(session_payload.get("company") or "").lower()
    existing = load_session_configs(sessions_path).get(company)
    return bool(existing and has_auth(existing.headers))


def _is_first_page_request(request: dict[str, object]) -> bool:
    """Reject requests explicitly targeting a later page; accept default-page requests."""
    values: list[tuple[str, object]] = []

    def collect(value: object) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                values.append((str(key).lower().replace("_", "").replace("-", ""), child))
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    collect(request.get("requestBody"))
    parsed_url = urlparse(str(request.get("url") or ""))
    values.extend((key.lower().replace("_", "").replace("-", ""), value)
                  for key, value in parse_qsl(parsed_url.query, keep_blank_values=True))

    page_one_keys = {"page", "pageno", "pagenum", "currentpage"}
    zero_based_page_keys = {"pageindex"}
    offset_keys = {"offset", "start"}
    cursor_keys = {"cursor", "nextcursor", "pagetoken", "nextpagetoken"}
    for key, value in values:
        text = str(value).strip()
        if key in page_one_keys and text != "1":
            return False
        if key in zero_based_page_keys and text != "0":
            return False
        if key in offset_keys and text != "0":
            return False
        if key in cursor_keys and value not in (None, ""):
            return False
    return True


def _capture_value_at_path(value: object, path: str) -> object:
    current = value
    parts = re.findall(r"[^.\[\]]+", path)
    for part in parts:
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return None
    return current


def summary_message(status: str) -> str:
    return SUMMARY_MESSAGES.get(status, "解析失败，请重试")


def _diagnostic_failure_status() -> str:
    run = current_operation()
    if run is None:
        return ""
    codes = {event.code for event in run.events if event.severity == "error" and not event.resolved}
    if "capture.JSON_INVALID" in codes:
        return "json_invalid"
    if "capture.RESPONSE_NOT_JSON" in codes:
        return "response_not_json"
    if "capture.ITEMS_PATH_MISMATCH" in codes:
        return "items_path_mismatch"
    if "capture.NO_REQUESTS" in codes:
        return "no_applications"
    if "capture.REQUEST_FIELD_MISSING" in codes:
        return "request_field_missing"
    if "capture.RESPONSE_REJECTED" in codes:
        return "response_rejected"
    if "capture.HTTP_ERROR" in codes:
        return "http_error"
    if "capture.LOGIN_INVALID" in codes:
        return "login_invalid"
    if "capture.PERMISSION_DENIED" in codes:
        return "permission_denied"
    if "capture.RESPONSE_UNDETERMINED" in codes:
        return "response_undetermined"
    return ""


def _session_payload_from_rule(capture: dict[str, object], rule: CaptureRule, *, request_index: int | None = None,
                               require_empty: bool = False) -> dict[str, object] | None:
    requests = capture.get("requests")
    request = (requests[request_index] if isinstance(requests, list) and isinstance(request_index, int)
               and 0 <= request_index < len(requests) else None) if request_index is not None else None
    if request is None:
        request = _request_for_rule(capture, rule, require_empty=require_empty)
    if request is None:
        return None

    url = str(request.get("url") or "")
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return None

    applications: dict[str, object] = {
        "method": rule.method,
        "url": _safe_request_path(url),
        "items_path": rule.items_path,
        "job_title_path": rule.job_title_path,
        "status_path": rule.status_path,
        "source_url": _safe_personal_page_url(str(capture.get("pageUrl") or "")),
    }
    if rule.id_path:
        applications["id_path"] = rule.id_path
    if rule.applied_at_path:
        applications["applied_at_path"] = rule.applied_at_path
    if rule.job_title_paths:
        applications["job_title_paths"] = list(rule.job_title_paths)
    if rule.status_paths:
        applications["status_paths"] = list(rule.status_paths)
    if rule.id_paths:
        applications["id_paths"] = list(rule.id_paths)
    if rule.applied_at_paths:
        applications["applied_at_paths"] = list(rule.applied_at_paths)
    if rule.status_map:
        applications["status_map"] = rule.status_map

    request_body = request.get("requestBody")
    if (request.get("requestBodyCaptured") is True or "requestBody" in request) and isinstance(request_body, dict):
        applications["payload"] = request_body

    session_payload: dict[str, object] = {
        "company": rule.company,
        "enabled": True,
        "mode": "auto",
        "base_url": f"{parsed.scheme}://{parsed.netloc}",
        "applications": applications,
    }

    company_label = capture.get("companyLabel") or capture.get("company_label")
    if isinstance(company_label, str) and company_label.strip():
        session_payload["company_label"] = company_label.strip()

    provider = capture.get("provider")
    if isinstance(provider, str) and provider.strip():
        session_payload["provider"] = provider.strip().lower()

    headers = request.get("requestHeaders")
    if isinstance(headers, dict):
        allowed_headers = {"cookie", "authorization", "ajsessionid", "csrftoken", "x-csrf-token", "x-xsrf-token", "content-type", "accept", "accept-language", "origin", "referer", "user-agent", "sec-fetch-dest", "sec-fetch-mode", "sec-fetch-site", "sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform", "x-appkey", "x-channel", "x-csrf", "x-usertype", "x-requested-with"}
        clean_headers = {str(key).lower(): str(value) for key, value in headers.items()
                         if str(key).lower() in allowed_headers and str(value).strip()}
        if not clean_headers:
            return None
        session_payload["headers"] = clean_headers
        # Browser-generated authentication (especially Cookie) may not be
        # exposed in the captured JS request headers. For incomplete captures,
        # session import merges these safe request headers with the existing
        # local credentials instead of discarding the entire refresh.
        session_payload["headers_complete"] = request.get("requestHeadersComplete") is True
    else:
        return None

    return session_payload


def _safe_request_path(url: str) -> str:
    parsed = urlparse(url)
    query = parse_qsl(parsed.query, keep_blank_values=True)
    safe_query = [(key, value) for key, value in query if not _is_sensitive_query_key(key)]
    path = parsed.path or "/"
    return path + (f"?{urlencode(safe_query)}" if safe_query else "")


def _safe_personal_page_url(url: str) -> str:
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return ""
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def _is_sensitive_query_key(key: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", key.lower())
    return any(token in normalized for token in (
        "token", "auth", "cookie", "session", "secret", "password", "credential", "signature", "jwt",
    )) or normalized in {"code", "key"}


def _request_for_rule(capture: dict[str, object], rule: CaptureRule, *, require_empty: bool = False) -> dict[str, object] | None:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return None
    for request in requests:
        if not isinstance(request, dict):
            continue
        method = str(request.get("method") or "GET").upper()
        url = str(request.get("url") or "")
        if method == rule.method and rule.url_contains in url and classify_response(request).get("kind") == "valid":
            if require_empty and _capture_value_at_path(request.get("responseJson"), rule.items_path) != []:
                continue
            return request
    return None


def _capture_counts(payload: dict[str, object]) -> tuple[int, int]:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        return 0, 0
    json_responses = sum(1 for item in requests if isinstance(item, dict) and (
        item.get("responseParseStatus") == "json" or item.get("responseJson") is not None))
    return len(requests), json_responses


def _has_suspicious_request_without_body(payload: dict[str, object]) -> bool:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        return False
    for request in requests:
        if not isinstance(request, dict):
            continue
        if request.get("responseJson") is not None:
            continue
        url = str(request.get("url") or "").lower()
        path = urlparse(url).path.lower()
        if any(word in path for word in ["apply", "application", "deliver", "resume", "interview", "record"]):
            if any(word in path for word in ["recommend", "search", "position/list", "job/list"]):
                continue
            return True
    return False


def _company_label(payload: dict[str, object]) -> str:
    label = str(payload.get("companyLabel") or payload.get("company_label") or "").strip()
    if label:
        return label
    return str(payload.get("company") or "").strip()


def _capture_uuid(payload: dict[str, object]) -> str:
    value = payload.get("capture_uuid") or payload.get("captureUuid")
    return str(value or "").strip()


def _capture_host(payload: dict[str, object]) -> str:
    urls = [str(payload.get("pageUrl") or "")]
    requests = payload.get("requests")
    if isinstance(requests, list):
        urls.extend(str(request.get("url") or "") for request in requests if isinstance(request, dict))
    for url in urls:
        host = urlparse(url).hostname
        if host:
            return host
    return ""


def _capture_urls(payload: dict[str, object]) -> list[str]:
    urls = [str(payload.get("pageUrl") or "")]
    requests = payload.get("requests")
    if isinstance(requests, list):
        urls.extend(str(request.get("url") or "") for request in requests if isinstance(request, dict))
    return urls
