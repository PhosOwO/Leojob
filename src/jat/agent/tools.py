"""Explicit, schema-checked local job-search domain tools."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jat.dashboard.job_catalog import read_catalog
from jat.metrics import collect_metrics
from jat.privacy import anonymize_text
from jat.progress.site_status import UI_STATUS
from jat.storage import job_application_companies, job_application_links, job_intent_states, list_applications
from jat.resume.category_advice import generate_category_advice
from jat.resume.parse import parse_resume_text


TOOL_SCHEMAS: dict[str, dict[str, object]] = {
    "applications_search": {"query": "string", "status": "string", "limit": "integer"},
    "jobs_search": {"query": "string", "industry": "string", "limit": "integer"},
    "jobs_recommend": {"query": "string", "industry": "string", "location": "string", "limit": "integer"},
    "job_detail": {"job_id": "string"},
    "diagnostics_summary": {"since": "string"},
    "resume_analysis": {"category_id": "string", "resume_text": "string"},
    "start_batch_sync": {},
    "sync_status": {"job_id": "string"},
    "company_status_query": {"record_uuid": "string"},
    "application_tracking_update": {"intent_id": "string", "status": "string", "detail": "string"},
    "application_archive": {"record_uuid": "string"},
    "job_mark_update": {"job_id": "string", "mark": "string"},
    "jd_import": {"record_uuid": "string", "text": "string"},
}
REQUIRED_ARGS: dict[str, set[str]] = {
    "job_detail": {"job_id"}, "resume_analysis": {"category_id", "resume_text"},
    "sync_status": {"job_id"}, "company_status_query": {"record_uuid"},
    "application_tracking_update": {"intent_id", "status"}, "application_archive": {"record_uuid"},
    "job_mark_update": {"job_id", "mark"}, "jd_import": {"record_uuid", "text"},
}


def run_tool(name: str, args: dict[str, Any], context: dict[str, str]) -> dict[str, object]:
    if name not in TOOL_SCHEMAS:
        raise ValueError("工具未注册")
    _validate_args(name, args)
    aliases = context.get("aliases", [])
    if isinstance(aliases, list):
        args = _transform_value(args, aliases, restore=True)
    database = Path(context["database"])
    if name == "applications_search":
        records = list_applications(database)
        query = str(args.get("query", "")).casefold().strip()
        status = str(args.get("status", "")).casefold().strip()
        picked = [row for row in records if (not query or query in f"{row.get('company','')} {row.get('job_title','')}".casefold()) and (not status or status in f"{row.get('application_status','')} {row.get('official_progress','')}".casefold())]
        summary: dict[str, int] = {}
        for row in picked:
            key = str(row.get("application_status") or row.get("official_progress") or "未分类")
            summary[key] = summary.get(key, 0) + 1
        safe_records = [_safe_record(row, aliases) for row in picked]
        return {
            "total": len(picked), "status_summary": summary,
            "records": safe_records[:args.get("limit", 20)],
            "presentation": build_application_presentation(safe_records),
        }
    if name in {"jobs_search", "jobs_recommend", "job_detail"}:
        catalog = read_catalog(Path(context["job_catalog"]), Path(context["job_marks"]),
            job_application_links(database), job_application_companies(database), job_intent_states(database))
        rows = [row for row in catalog.get("rows", []) if isinstance(row, dict) and row.get("active") is not False]
        if name == "job_detail":
            row = next((item for item in rows if str(item.get("id")) == args["job_id"]), None)
            if not row:
                raise ValueError("找不到该岗位，或岗位快照中已不存在")
            return {"job": _safe_job(row, aliases, include_jd=True)}
        query = str(args.get("query", "")).casefold().strip()
        industry = str(args.get("industry", "")).casefold().strip()
        location = str(args.get("location", "")).casefold().strip()
        if name == "jobs_recommend":
            rows = [row for row in rows if not row.get("applied") and row.get("mark") != "不投"]
        rows = [row for row in rows if (not query or query in f"{row.get('company','')} {row.get('job','')} {row.get('location','')} {row.get('industry','')}".casefold()) and (not industry or industry in str(row.get("industry", "")).casefold()) and (not location or location in str(row.get("location", "")).casefold())]
        return {"total": len(rows), "jobs": [_safe_job(row, aliases) for row in rows[:args.get("limit", 20)]]}
    if name == "diagnostics_summary":
        # Aggregation runs locally; no evidence, paths, or raw diagnostic lines leave the process.
        report = collect_metrics(diagnostics_dir=Path(context["diagnostics"]), since=str(args.get("since", "7d")))
        return {"since": report.get("since"), "files_read": report.get("files_read"), "features": report.get("features", {})}
    if name == "resume_analysis":
        resume_text = args["resume_text"]
        if len(resume_text) > 20_000:
            raise ValueError("简历内容过长")
        result = generate_category_advice(category_id=args["category_id"], resume_text=resume_text,
            jd_matches_path=database, categories_path=Path(context["jd_categories"]),
            llm_config_path=Path(context["llm_config"]))
        advice = result.get("advice", {})
        # Only return concise analysis fields. Never return parsed resume or source text.
        parsed = parse_resume_text(resume_text).to_dict()
        identifiers: list[str] = []
        def collect(value: object, key: str = "") -> None:
            if isinstance(value, dict):
                for child_key, child in value.items(): collect(child, str(child_key))
            elif isinstance(value, list):
                for child in value: collect(child, key)
            elif isinstance(value, str) and key in {"name", "company", "school", "project", "project_name", "location", "phone", "emails", "wechat", "birth_date"}:
                identifiers.append(value)
        collect(parsed)
        summary = {"review_summary": advice.get("review_summary"), "delivery_decision": advice.get("delivery_decision"),
            "resume_version": advice.get("resume_version"), "comments": advice.get("comments", [])}
        return json.loads(anonymize_text(json.dumps(summary, ensure_ascii=False), known_values=identifiers).text)
    if name == "start_batch_sync":
        response = _dashboard_request(context, "/api/sync", {})
        return {"state": "started", "job_id": response.get("job_id"), "message": "异步同步任务已启动；这不代表同步已完成。可用 sync_status 查询结果。"}
    if name == "sync_status":
        payload = _dashboard_request(context, f"/api/sync/jobs/{args['job_id']}")
        job = payload.get("job", {})
        state = job.get("state")
        if state == "running":
            return {"state": "running", "message": "同步仍在运行。"}
        if state == "failed":
            return {"state": "overall_failure", "message": "同步整体失败。"}
        result = job.get("result", {})
        summary = result.get("summary", {})
        outcome, rows_updated, failure_count = classify_sync_result(summary)
        return {"state": outcome, "rows_updated": rows_updated, "failure_count": failure_count, "message": {
            "partial_failure": "同步部分失败，部分记录已更新。", "success_with_updates": "同步成功，有记录更新。",
            "success_no_changes": "同步成功，没有变化。"}[outcome]}
    if name == "company_status_query":
        response = _dashboard_request(context, "/api/table/query", {"record_uuid": args["record_uuid"]})
        summary = response.get("summary", {})
        outcome, rows_updated, failure_count = classify_company_query_summary(summary)
        message = {
            "partial_failure": "公司状态查询部分失败；请检查本机诊断后重试。",
            "success_with_updates": "公司状态查询完成，有记录更新。",
            "success_no_changes": "公司状态查询完成，没有记录变化。",
            "overall_failure": "公司状态查询未能成功完成；请检查本机诊断后重试。",
        }[outcome]
        return {"state": outcome, "rows_updated": rows_updated, "failure_count": failure_count, "message": message}
    if name == "application_tracking_update":
        response = _dashboard_request(context, "/api/job-catalog/intents/update", args)
        return _safe_result({key: response.get(key) for key in ("status", "detail") if key in response}, aliases)
    if name == "application_archive":
        _dashboard_request(context, "/api/table/delete", {"record_uuid": args["record_uuid"]})
        return {"state": "archived", "message": "投递记录已归档。"}
    if name == "job_mark_update":
        catalog = read_catalog(Path(context["job_catalog"]), Path(context["job_marks"]))
        row = next((item for item in catalog.get("rows", []) if isinstance(item, dict) and str(item.get("id")) == args["job_id"]), None)
        if row is None:
            raise ValueError("岗位机会已变化，请刷新后重试")
        from jat.dashboard.job_catalog import company_group_key
        _dashboard_request(context, "/api/job-catalog/mark", {"company_key": company_group_key(row.get("company")), "mark": args["mark"]})
        return {"state": "updated", "message": "本地岗位标记已更新。"}
    if name == "jd_import":
        _dashboard_request(context, "/api/jd/manual-upload", {"record_uuid": args["record_uuid"], "text": args["text"]})
        return {"state": "imported", "message": "JD 已解析并保存到本机岗位记录。"}
    raise ValueError("工具未注册")


def _validate_args(name: str, args: dict[str, Any]) -> None:
    if name not in TOOL_SCHEMAS:
        raise ValueError("工具未注册")
    schema = TOOL_SCHEMAS[name]
    if REQUIRED_ARGS.get(name, set()) - set(args):
        raise ValueError("缺少必需工具参数")
    if set(args) - set(schema):
        raise ValueError("工具参数包含未允许字段")
    for key, kind in schema.items():
        value = args.get(key)
        if value is None:
            continue
        maximum = 20_000 if key in {"resume_text", "text"} else 300
        if kind == "string" and (not isinstance(value, str) or len(value) > maximum or (key in REQUIRED_ARGS.get(name, set()) and not value.strip())):
            raise ValueError(f"参数 {key} 格式无效")
        if kind == "integer" and (not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 50):
            raise ValueError(f"参数 {key} 格式无效")
    if name == "application_tracking_update" and args.get("status") not in {"待确认", "已记录", "需要处理"}:
        raise ValueError("参数 status 格式无效")
    if name == "job_mark_update" and args.get("mark") not in {"已投", "不投", ""}:
        raise ValueError("参数 mark 格式无效")


def assert_agent_payload(payload: str, context: dict[str, Any], *, purpose: str = "strict") -> None:
    """Apply the shared last-mile privacy guard to the exact model request payload."""
    from jat.privacy import assert_model_request_safe
    aliases = context.get("aliases", [])
    known_values = [str(pair[1]) for pair in aliases if isinstance(pair, (tuple, list)) and len(pair) == 2]
    assert_model_request_safe(payload, known_values=known_values, purpose=purpose)


def _presentation_value(value: object) -> str | None:
    text = str(value or "").strip()
    if not text or text.casefold() in {"none", "null", "nan", "n/a", "未分类"}:
        return None
    return text


def _company_presentation(value: object) -> tuple[str, str]:
    text = _presentation_value(value) or "未知公司"
    candidate = text if "://" in text else f"//{text}"
    try:
        hostname = urlsplit(candidate).hostname
    except ValueError:
        hostname = None
    labels = hostname.split(".") if hostname else []
    if len(labels) >= 2 and all(label and label.replace("-", "").isalnum() for label in labels):
        return hostname, "website"
    return text, "company"


def _count_presentation_status(rows: list[dict[str, str]], field: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        status = _presentation_value(row.get(field)) or "未记录"
        counts[status] = counts.get(status, 0) + 1
    return counts


def _presentation_sync_status(value: object) -> str:
    status = _presentation_value(value) or "未记录"
    if status in {"需手动处理", "需要手动处理", "需手动核对"}:
        return "需手动更新"
    return UI_STATUS.get(status, status)


def build_application_presentation(records: list[dict[str, str]], *, group_limit: int = 50) -> dict[str, object]:
    """Build a privacy-safe, source-aware view model for application records."""
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    companies: dict[str, dict[str, Any]] = {}
    for row in records:
        company, company_kind = _company_presentation(row.get("company"))
        company_key = company.casefold()
        company_summary = companies.setdefault(company_key, {
            "company": company,
            "company_kind": company_kind,
            "record_count": 0,
            "official_progress_summary": {},
            "manual_review_count": 0,
        })
        company_summary["record_count"] += 1
        official = _presentation_value(row.get("official_progress")) or "未记录"
        official_summary = company_summary["official_progress_summary"]
        official_summary[official] = official_summary.get(official, 0) + 1
        if _presentation_sync_status(row.get("sync_status")) == "需手动更新":
            company_summary["manual_review_count"] += 1
        title = _presentation_value(row.get("job_title")) or "岗位未记录"
        key = (company_key, title.casefold())
        group = grouped.setdefault(key, {
            "company": company,
            "company_kind": company_kind,
            "job_title": title,
            "record_count": 0,
            "local_status_summary": {},
            "official_progress_summary": {},
            "sync_status_summary": {},
        })
        group["record_count"] += 1
        for field, summary_key in (
            ("application_status", "local_status_summary"),
            ("official_progress", "official_progress_summary"),
            ("sync_status", "sync_status_summary"),
        ):
            status = _presentation_value(row.get(field)) or "未记录"
            if field == "sync_status":
                status = _presentation_sync_status(status)
            summary = group[summary_key]
            summary[status] = summary.get(status, 0) + 1

    groups = sorted(
        grouped.values(),
        key=lambda group: (-group["record_count"], group["company"].casefold(), group["job_title"].casefold()),
    )
    return {
        "record_count": len(records),
        "group_count": len(groups),
        "company_count": len(companies),
        "companies": sorted(companies.values(), key=lambda item: (-item["record_count"], item["company"].casefold())),
        "local_status_summary": _count_presentation_status(records, "application_status"),
        "official_progress_summary": _count_presentation_status(records, "official_progress"),
        "sync_status_summary": {
            status: sum(1 for row in records if _presentation_sync_status(row.get("sync_status")) == status)
            for status in sorted({_presentation_sync_status(row.get("sync_status")) for row in records})
        },
        "groups": groups[:group_limit],
        "omitted_group_count": max(0, len(groups) - group_limit),
    }


def classify_sync_result(summary: dict[str, Any]) -> tuple[str, int, int]:
    failures = summary.get("failure_details", [])
    failure_count = len(failures) if isinstance(failures, list) else 0
    rows_updated = int(summary.get("rows_updated", 0) or 0)
    outcome = "partial_failure" if failure_count else ("success_with_updates" if rows_updated else "success_no_changes")
    return outcome, rows_updated, failure_count


def classify_company_query_summary(summary: dict[str, Any]) -> tuple[str, int, int]:
    outcome, rows_updated, failure_count = classify_sync_result(summary)
    if str(summary.get("result_status") or "success") != "success" and not failure_count:
        outcome = "overall_failure"
    return outcome, rows_updated, failure_count
def _dashboard_request(context: dict[str, Any], route: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    from urllib.parse import quote
    safe_route = route
    if route.startswith("/api/sync/jobs/"):
        safe_route = "/api/sync/jobs/" + quote(route.removeprefix("/api/sync/jobs/"), safe="")
    url = str(context["dashboard_url"]) + safe_route
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8") if payload is not None else None,
        headers={"Content-Type": "application/json"}, method="POST" if payload is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=900) as response:
            result = json.loads(response.read(2_000_000).decode("utf-8"))
    except Exception:
        raise ValueError("本机工作台业务操作失败。") from None
    if not isinstance(result, dict) or not result.get("ok", True):
        raise ValueError("本机工作台业务操作失败或目标已变化。")
    return result


def _safe_result(value: Any, aliases: object) -> Any:
    value = _transform_value(value, aliases)
    if isinstance(value, dict): return {key: _safe_result(child, aliases) for key, child in value.items()}
    if isinstance(value, list): return [_safe_result(child, aliases) for child in value]
    if isinstance(value, str): return anonymize_text(value).text
    return value


def _safe_record(row: dict[str, Any], aliases: object = ()) -> dict[str, str]:
    result = {key: str(row.get(key) or "")[:500] for key in ("record_uuid", "company", "job_title", "application_status", "official_progress", "sync_status")}
    return {key: anonymize_text(_transform_value(value, aliases)).text for key, value in result.items()}


def _safe_job(row: dict[str, Any], aliases: object = (), *, include_jd: bool = False) -> dict[str, str]:
    keys = ("id", "company", "job", "industry", "location", "apply_url", "project", "deadline", "application_status")
    if include_jd:
        keys += ("description", "responsibilities", "requirements", "bonus")
    result: dict[str, str] = {}
    for key in keys:
        limit = 3000 if key in {"description", "responsibilities", "requirements", "bonus"} else 2000 if key == "apply_url" else 300
        value = str(row.get(key) or "")[:limit]
        if value:
            result[key] = anonymize_text(_transform_value(value, aliases), purpose="job_content").text
    intent = row.get("intent")
    if isinstance(intent, dict):
        for key in ("intent_id", "status", "detail"):
            value = str(intent.get(key) or "")[:300]
            if value: result[f"intent_{key}"] = anonymize_text(_transform_value(value, aliases)).text
    return result


def _transform_value(value: Any, aliases: object, *, restore: bool = False) -> Any:
    if isinstance(value, dict):
        return {key: _transform_value(child, aliases, restore=restore) for key, child in value.items()}
    if isinstance(value, list):
        return [_transform_value(child, aliases, restore=restore) for child in value]
    if isinstance(value, str):
        result = value
        for pair in aliases if isinstance(aliases, list) else []:
            if isinstance(pair, (tuple, list)) and len(pair) == 2:
                token, original = str(pair[0]), str(pair[1])
                result = result.replace(token, original) if restore else result.replace(original, token)
        return result
    return value


def main() -> int:
    try:
        request = json.loads(sys.stdin.readline())
        if request.get("operation") == "privacy_check":
            from jat.privacy import PrivacyError
            try:
                assert_agent_payload(str(request.get("payload", "")), request.get("context", {}),
                                     purpose=str(request.get("purpose", "strict")))
            except PrivacyError as exc:
                print(json.dumps({"ok": False, "categories": list(exc.categories)}, ensure_ascii=False))
                return 0
            print(json.dumps({"ok": True, "categories": []}, ensure_ascii=False))
            return 0
        result = run_tool(str(request["name"]), request.get("args", {}), request["context"])
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
        return 0
    except Exception:
        # Never print arguments or exception text; they can contain user data.
        print(json.dumps({"ok": False, "error": "本地工具执行失败或参数无效。"}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
