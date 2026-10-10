from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse


from jat.capture import applications_from_capture
from jat.capture.discovery import discover_candidates
from jat.capture.importer import import_capture_payload, normalize_capture_payload, session_payload_from_capture
from jat.capture.llm_discovery import RuleProposalLlm, propose_rule_with_llm
from jat.capture.rules import CaptureRule, applications_from_rules, empty_rule, load_all_rules, save_builtin_rule, validate_rule
from jat.capture.session_import import import_session_payload_to_sessions
from jat.core.models import RawApplication
from jat.resume.llm import ResumeLlmError
from jat.executor import DiagnosticError, current_operation, diagnosed, record_exception, record_issue, record_stage, record_step, recover_issues, stage
from jat.capture.diagnostics import ISSUES, display_status, inspect_responses, model_failure_kind
from jat.sync.diagnostics import ISSUES as SYNC_ISSUES
from jat.storage import database_session, upsert_capture_applications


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

    def to_payload(self) -> dict[str, object]:
        return asdict(self)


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
        if failure_status == "empty":
            status = "empty"
        elif failure_status in {"llm_failed", "rule_failed", "session_import_failed", "endpoint_conflict"}:
            status = failure_status
        else:
            status = _diagnostic_failure_status() or ("missing_response_body" if _has_suspicious_request_without_body(payload) else (failure_status or "no_applications"))
        return capture_path, CaptureIngestSummary(
            status=status,
            message=summary_message(status),
            requests_seen=requests_seen,
            json_responses=json_responses,
            applications_found=0,
            database_rows_written=0,
            parse_status=parse_status, session_status=session_status, database_status="skipped",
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
    sync_state_status = "not_applicable"
    result_status = (failure_status if failure_status == "session_import_failed" else
                     "database_write_partial" if write_failures else
                     "parse_partial" if parse_status == "partial" else "synced")
    try:
        with stage("site_status_write", company=company):
            queried_at = datetime.now().replace(microsecond=0).isoformat(sep=" ")
            with database_session(database_path) as connection:
                if session_imported:
                    cursor = connection.execute("UPDATE applications SET sync_status='queryable',last_queried_at=?,updated_at=datetime('now') WHERE company_key=?", (queried_at, company))
                else:
                    cursor = connection.execute("UPDATE applications SET last_queried_at=?,updated_at=datetime('now') WHERE company_key=?", (queried_at, company))
                if cursor.rowcount == 0:
                    raise ValueError("没有找到可更新的公司记录")
            record_step("抓包已入库，站点同步状态已单独刷新")
            sync_state_status = "updated"
    except Exception as exc:
        record_exception(exc, issue=ISSUES["SITE_STATUS_UPDATE_FAILED"])
        sync_state_status = "failed"
        result_status = "site_status_write_failed"
    return capture_path, CaptureIngestSummary(
        status=result_status,
        message=summary_message(result_status),
        requests_seen=requests_seen,
        json_responses=json_responses,
        applications_found=len(applications),
        database_rows_written=updated,
        database_path=str(database_path),
        parse_status=parse_status, session_status=session_status,
        database_status="partial" if write_failures else "written",
        sync_state_status=sync_state_status,
        database_written=updated > 0,
    )


def _extract_applications(
    payload: dict[str, object],
    *,
    company: str,
    provider: str | None,
    builtin_rules_path: Path | None,
    llm_config_path: Path | None,
    llm: RuleProposalLlm | None,
) -> tuple[list[RawApplication], str, dict[str, object] | None]:
    try:
        rules = load_all_rules(builtin_path=builtin_rules_path)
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
        record_step("builtin 规则命中", evidence={"items_path": rule.items_path, "job_title_path": rule.job_title_path,
                    "status_path": rule.status_path, "applications_found": len(applications)})
        return applications, "", _session_payload_from_rule(payload, rule)
    record_step("builtin 规则未能解析，尝试通用解析")
    known_empty = empty_rule(payload, company, rules)
    if known_empty is not None:
        recover_issues({"capture.ITEMS_PATH_MISMATCH", "capture.RECORDS_PARTIALLY_PARSED",
                        "capture.JOB_FIELD_MISSING", "capture.STATUS_FIELD_MISSING",
                        "capture.APPLICATION_ID_MISSING", "capture.ENDPOINT_CONFLICT"},
                       stage_name="builtin_rule_parse", evidence={"fallback": "known_empty_result"}, company=company)
        record_step("已验证的个人投递接口返回空列表，保留历史数据")
        return [], "empty", _session_payload_from_rule(payload, known_empty)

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
        return applications, "", session_payload_from_capture(payload)

    candidates = discover_candidates(payload)
    record_step("候选接口筛选完成，进入规则发现回退", evidence={"candidate_count": len(candidates), "fallback": "rule_discovery"})
    for candidate in candidates:
        record_step("候选接口证据", evidence={"url": candidate.url, "method": candidate.method,
                    "items_path": candidate.array_path, "request_index": candidate.request_index,
                    "score": candidate.score, "confidence": "high" if candidate.score >= 90 else "medium" if candidate.score >= 60 else "low"})
    if not candidates:
        record_issue(ISSUES["APPLICATION_ENDPOINT_NOT_FOUND"])
        return [], "no_applications", None

    try:
        proposed = propose_rule_with_llm(
            company=company,
            candidates=candidates,
            config_path=llm_config_path,
            llm=llm,
        )
    except ResumeLlmError as exc:
        record_exception(exc, issue=ISSUES["RULE_DISCOVERY_FAILED"], evidence={"failure_kind": model_failure_kind(exc)})
        return [], "llm_failed", None

    try:
        applications = validate_rule(payload, proposed)
    except ValueError as exc:
        record_exception(exc, issue=ISSUES["RULE_VALIDATION_FAILED"], evidence={"items_path": proposed.items_path,
                         "job_title_path": proposed.job_title_path, "status_path": proposed.status_path})
        return [], "rule_failed", None

    try:
        save_builtin_rule(proposed, builtin_rules_path)
    except Exception as exc:
        record_exception(exc, issue=ISSUES["RULE_SAVE_FAILED"],
                         evidence={"items_path": proposed.items_path, "job_title_path": proposed.job_title_path,
                                   "status_path": proposed.status_path})
        return applications, "", _session_payload_from_rule(payload, proposed)
    recover_issues({"capture.BUILTIN_RULES_INVALID", "executor.UNEXPECTED_ERROR"},
                   stage_name="generic_parse", evidence={"fallback": "validated_discovered_rule"}, company=company)
    record_step("规则发现回退成功，前序解析失败已恢复", evidence={"items_path": proposed.items_path,
                "job_title_path": proposed.job_title_path, "status_path": proposed.status_path,
                "applications_found": len(applications)})
    return applications, "", _session_payload_from_rule(payload, proposed)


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
    return ""


def _session_payload_from_rule(capture: dict[str, object], rule: CaptureRule) -> dict[str, object] | None:
    request = _request_for_rule(capture, rule)
    if request is None:
        return None

    url = str(request.get("url") or "")
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return None

    applications: dict[str, object] = {
        "method": rule.method,
        "url": parsed.path + (f"?{parsed.query}" if parsed.query else ""),
        "items_path": rule.items_path,
        "job_title_path": rule.job_title_path,
        "status_path": rule.status_path,
        "source_url": str(capture.get("pageUrl") or ""),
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
    if isinstance(request_body, dict):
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
        clean_headers = {str(key).lower(): str(value) for key, value in headers.items() if str(value).strip()}
        if _has_auth_header(clean_headers):
            session_payload["headers"] = clean_headers

    return session_payload


def _request_for_rule(capture: dict[str, object], rule: CaptureRule) -> dict[str, object] | None:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return None
    for request in requests:
        if not isinstance(request, dict):
            continue
        method = str(request.get("method") or "GET").upper()
        url = str(request.get("url") or "")
        if method == rule.method and rule.url_contains in url:
            return request
    return None


def _has_auth_header(headers: dict[str, str]) -> bool:
    return any(
        str(headers.get(name) or "").strip()
        for name in ["cookie", "authorization", "csrftoken", "x-csrf-token", "x-xsrf-token"]
    )


def _capture_counts(payload: dict[str, object]) -> tuple[int, int]:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        return 0, 0
    json_responses = sum(1 for item in requests if isinstance(item, dict) and item.get("responseJson") is not None)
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
