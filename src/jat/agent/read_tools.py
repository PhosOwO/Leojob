"""Typed, read-only adapters for local job application data."""
from __future__ import annotations

import json
import ipaddress
import re
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Callable, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from jat.dashboard.job_catalog import company_group_key, read_catalog
from jat.metrics import collect_metrics
from jat.storage import job_application_companies, job_application_links, job_intent_states, list_applications


ShortText = Annotated[str, Field(max_length=300)]
QueryText = Annotated[str, Field(max_length=500)]
Limit = Annotated[int, Field(ge=1, le=50)]
PrivacyChecker = Callable[[str], None]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ApplicationsSearchArgs(_StrictModel):
    query: QueryText = ""
    status: Annotated[str, Field(max_length=100)] = ""
    limit: Limit = 20


class JobsSearchArgs(_StrictModel):
    query: ShortText = ""
    industry: ShortText = ""
    location: ShortText = ""
    limit: Limit = 20


class JobsRecommendArgs(JobsSearchArgs):
    pass


class JobDetailArgs(_StrictModel):
    job_id: Annotated[str, Field(min_length=1, max_length=300)]


class DiagnosticsSummaryArgs(_StrictModel):
    since: Annotated[str, Field(pattern=r"^(?:[1-9][0-9]{0,2}[dh]|[0-9]{4}-[0-9]{2}-[0-9]{2})$")] = "7d"


class ApplicationRecord(_StrictModel):
    company: Annotated[str, Field(max_length=500)] = ""
    job_title: Annotated[str, Field(max_length=500)] = ""
    application_status: Annotated[str, Field(max_length=500)] = ""
    official_progress: Annotated[str, Field(max_length=500)] = ""
    sync_status: Annotated[str, Field(max_length=500)] = ""


class ApplicationsSearchResult(_StrictModel):
    mode: Literal["latest_per_company", "history"] = "latest_per_company"
    total: int = Field(ge=0)
    status_summary: dict[Annotated[str, Field(max_length=500)], int]
    records: list[ApplicationRecord] = Field(max_length=50)


class JobSummary(_StrictModel):
    id: ShortText
    company: ShortText = ""
    job: ShortText = ""
    industry: ShortText = ""
    location: ShortText = ""
    apply_url: Annotated[str, Field(max_length=2000)] = ""
    project: ShortText = ""
    deadline: ShortText = ""
    application_status: ShortText = ""
    intent_status: ShortText | None = None
    intent_detail: ShortText | None = None


class JobsSearchResult(_StrictModel):
    total: int = Field(ge=0)
    jobs: list[JobSummary] = Field(max_length=50)
    target_label: ShortText = ""
    total_companies: int = Field(default=0, ge=0)


class JobDetail(_StrictModel):
    id: ShortText
    company: ShortText = ""
    job: ShortText = ""
    industry: ShortText = ""
    location: ShortText = ""
    apply_url: Annotated[str, Field(max_length=2000)] = ""
    project: ShortText = ""
    deadline: ShortText = ""
    application_status: ShortText = ""
    description: Annotated[str, Field(max_length=3000)] = ""
    responsibilities: Annotated[str, Field(max_length=3000)] = ""
    requirements: Annotated[str, Field(max_length=3000)] = ""
    bonus: Annotated[str, Field(max_length=3000)] = ""
    intent_status: ShortText | None = None
    intent_detail: ShortText | None = None


class JobDetailResult(_StrictModel):
    job: JobDetail


class DurationDistribution(_StrictModel):
    n: int = Field(ge=0)
    p50: float | None
    p95: float | None


class DiagnosticStage(_StrictModel):
    succeeded: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    skipped: int = Field(default=0, ge=0)
    duration_ms: DurationDistribution


class DiagnosticIssue(_StrictModel):
    code: Annotated[str, Field(max_length=32)]
    batches: int = Field(ge=0)


class DiagnosticFeature(_StrictModel):
    operations: int = Field(ge=0)
    normal_return: int = Field(ge=0)
    exception_end: int = Field(ge=0)
    business_outcomes: dict[Annotated[str, Field(max_length=32)], int] = Field(max_length=5)
    stages: dict[Annotated[str, Field(max_length=32)], DiagnosticStage] = Field(max_length=5)
    issue_batches: list[DiagnosticIssue] = Field(max_length=5)
    omitted_stage_count: int = Field(default=0, ge=0)
    omitted_outcome_count: int = Field(default=0, ge=0)
    omitted_issue_count: int = Field(default=0, ge=0)


class DiagnosticsSummaryResult(_StrictModel):
    since: ShortText
    files_read: int = Field(ge=0)
    features: dict[Annotated[str, Field(max_length=32)], DiagnosticFeature] = Field(max_length=8)
    omitted_feature_count: int = Field(default=0, ge=0)


def _serialize_checked(
    result: BaseModel, privacy_checker: PrivacyChecker, *, max_chars: int | None = None,
) -> dict[str, Any]:
    data = result.model_dump(mode="json")
    serialized = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if max_chars is not None and len(serialized) > max_chars:
        raise ValueError("诊断汇总超过安全长度上限")
    privacy_checker(serialized)
    return data


def _safe_application(row: dict[str, Any]) -> dict[str, str]:
    """Select display facts only; do not expose business record UUIDs to the model."""
    from jat.agent.tools import _safe_record

    safe = _safe_record(row)
    return {key: safe[key] for key in (
        "company", "job_title", "application_status", "official_progress", "sync_status"
    )}


def applications_search(
    args: ApplicationsSearchArgs,
    *,
    database_path: Path,
    privacy_checker: PrivacyChecker,
    history_requested: bool = False,
) -> dict[str, Any]:
    """Search local applications; default to each company's most recent submission."""
    rows = list_applications(database_path)
    query = args.query.casefold()
    status = args.status.casefold()
    matching_company_records = [
        row for row in rows
        if (not query or query in f"{row.get('company', '')} {row.get('job_title', '')}".casefold())
    ]
    if history_requested:
        selected = matching_company_records
    else:
        latest_by_company: dict[str, tuple[tuple[float, int], dict[str, Any]]] = {}
        for index, row in enumerate(matching_company_records):
            company_key = str(
                row.get("company_uuid") or row.get("company_key") or row.get("company") or ""
            ).strip().casefold()
            if not company_key:
                company_key = f"unknown-company-{index}"
            raw_extra = row.get("extra_data", row.get("extra", {}))
            try:
                extra = json.loads(raw_extra) if isinstance(raw_extra, str) else raw_extra
            except (TypeError, ValueError):
                extra = {}
            extra_applied_at = extra.get("applied_at") if isinstance(extra, dict) else None
            applied_at = row.get("applied_at") or extra_applied_at
            created_at = row.get("created_at")
            timestamp = None
            for value in (applied_at, created_at):
                if not value or str(value).upper() == "NONE":
                    continue
                try:
                    timestamp = float(value)
                    if timestamp > 10_000_000_000:
                        timestamp /= 1000
                except (TypeError, ValueError):
                    try:
                        timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
                    except (TypeError, ValueError, OverflowError):
                        timestamp = None
                if timestamp is not None:
                    break
            recency = (timestamp if timestamp is not None else float("-inf"), index)
            previous = latest_by_company.get(company_key)
            if previous is None or recency > previous[0]:
                latest_by_company[company_key] = (recency, row)
        selected = [row for _recency, row in sorted(
            latest_by_company.values(), key=lambda item: item[0], reverse=True,
        )]
    picked = [
        row for row in selected
        if not status or status in f"{row.get('application_status', '')} {row.get('official_progress', '')}".casefold()
    ]
    counts: dict[str, int] = {}
    for row in picked:
        key = str(row.get("application_status") or row.get("official_progress") or "未分类")[:500]
        counts[key] = counts.get(key, 0) + 1
    result = ApplicationsSearchResult(
        mode="history" if history_requested else "latest_per_company",
        total=len(picked),
        status_summary=counts,
        records=[_safe_application(row) for row in picked[:args.limit]],
    )
    return _serialize_checked(result, privacy_checker)


def _catalog_rows(database_path: Path, catalog_path: Path, marks_path: Path) -> list[dict[str, Any]]:
    catalog = read_catalog(
        catalog_path,
        marks_path,
        job_application_links(database_path),
        job_application_companies(database_path),
        job_intent_states(database_path),
    )
    return [row for row in catalog.get("rows", []) if isinstance(row, dict) and row.get("active") is not False]


def _safe_job_data(row: dict[str, Any], *, include_jd: bool = False) -> dict[str, Any]:
    from jat.agent.tools import _safe_job

    safe = _safe_job(row, include_jd=include_jd)
    result: dict[str, Any] = {key: safe.get(key, "") for key in (
        "id", "company", "job", "industry", "location", "project", "deadline", "application_status"
    )}
    apply_url = safe.get("apply_url", "")
    if _is_public_http_url(apply_url):
        result["apply_url"] = apply_url[:2000]
    if include_jd:
        for key in ("description", "responsibilities", "requirements", "bonus"):
            result[key] = safe.get(key, "")
    intent_status = safe.get("intent_status")
    intent_detail = safe.get("intent_detail")
    if intent_status:
        result["intent_status"] = intent_status
    if intent_detail:
        result["intent_detail"] = intent_detail
    return result


def _is_public_http_url(value: str) -> bool:
    if not value or any(char.isspace() for char in value):
        return False
    try:
        parsed = urlsplit(value)
        hostname = (parsed.hostname or "").casefold().rstrip(".")
        _ = parsed.port
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            address = None
        return (
            parsed.scheme in {"http", "https"} and "." in hostname
            and not hostname.endswith((".localhost", ".local", ".internal"))
            and (address is None or address.is_global)
            and parsed.username is None and parsed.password is None
        )
    except ValueError:
        return False


def _matches_job(row: dict[str, Any], *, query: str, industry: str, location: str) -> bool:
    return (
        (not query or query in f"{row.get('company', '')} {row.get('job', '')} {row.get('location', '')} {row.get('industry', '')}".casefold())
        and (not industry or industry in str(row.get("industry", "")).casefold())
        and (not location or location in str(row.get("location", "")).casefold())
    )


def jobs_search(
    args: JobsSearchArgs,
    *,
    database_path: Path,
    catalog_path: Path,
    marks_path: Path,
    privacy_checker: PrivacyChecker,
) -> dict[str, Any]:
    rows = _catalog_rows(database_path, catalog_path, marks_path)
    selected = [row for row in rows if row.get("active") is not False and _matches_job(
        row, query=args.query.casefold(), industry=args.industry.casefold(), location=args.location.casefold()
    )]
    result = JobsSearchResult(total=len(selected), jobs=[_safe_job_data(row) for row in selected[:args.limit]])
    return _serialize_checked(result, privacy_checker)


def jobs_recommend(
    args: JobsRecommendArgs,
    *,
    database_path: Path,
    catalog_path: Path,
    marks_path: Path,
    privacy_checker: PrivacyChecker,
    target_label: str = "",
    target_job_titles: tuple[str, ...] = (),
) -> dict[str, Any]:
    rows = _catalog_rows(database_path, catalog_path, marks_path)
    candidates = [row for row in rows if row.get("active") is not False
                  and not row.get("applied") and row.get("mark") != "不投"]
    selected = [row for row in candidates if _matches_job(
        row, query=args.query.casefold(), industry=args.industry.casefold(), location=args.location.casefold()
    )]
    if target_label:
        target_terms = tuple(dict.fromkeys((target_label, *target_job_titles)))
        normalized_terms = tuple(_normalize_role_text(term) for term in target_terms)
        normalized_terms = tuple(term for term in normalized_terms if len(term) >= 4)
        selected = [row for row in selected if any(
            _role_text_matches(str(row.get("job") or ""), term) for term in normalized_terms
        )]
    companies = {company_group_key(row.get("company")) for row in selected if row.get("company")}
    result = JobsSearchResult(
        total=len(selected), jobs=[_safe_job_data(row) for row in selected[:args.limit]],
        target_label=target_label, total_companies=len(companies),
    )
    return _serialize_checked(result, privacy_checker)


def _normalize_role_text(value: str) -> str:
    import unicodedata

    return re.sub(r"[^a-z0-9\u3400-\u9fff]+", "", unicodedata.normalize("NFKC", value).casefold())


def _role_text_matches(job_title: str, target_term: str) -> bool:
    title = _normalize_role_text(job_title)
    return len(title) >= 4 and (target_term in title or title in target_term)


def job_detail(
    args: JobDetailArgs,
    *,
    database_path: Path,
    catalog_path: Path,
    marks_path: Path,
    privacy_checker: PrivacyChecker,
) -> dict[str, Any]:
    row = next((item for item in _catalog_rows(database_path, catalog_path, marks_path)
                if item.get("active") is not False
                if str(item.get("id")) == args.job_id), None)
    if row is None:
        raise ValueError("找不到该岗位，或岗位快照中已不存在")
    return _serialize_checked(JobDetailResult(job=_safe_job_data(row, include_jd=True)), privacy_checker)


def _diagnostic_features(report: dict[str, Any]) -> dict[str, Any]:
    """Copy only the aggregate schema; never pass through arbitrary log-derived values."""
    result: dict[str, Any] = {}
    raw_features = report.get("features")
    if not isinstance(raw_features, dict):
        raise ValueError("诊断汇总格式无效")
    used_feature_labels: set[str] = set()
    for feature_index, (name, raw) in enumerate(sorted(raw_features.items(), key=lambda item: str(item[0]))[:8]):
        if not isinstance(name, str) or not isinstance(raw, dict):
            raise ValueError("诊断汇总格式无效")
        stages: dict[str, Any] = {}
        raw_stages = raw.get("stages") or {}
        if not isinstance(raw_stages, dict):
            raise ValueError("诊断汇总格式无效")
        used_stage_labels: set[str] = set()
        for stage_index, (stage_name, stage) in enumerate(sorted(raw_stages.items(), key=lambda item: str(item[0]))[:5]):
            if not isinstance(stage_name, str) or not isinstance(stage, dict):
                raise ValueError("诊断汇总格式无效")
            duration = stage.get("duration_ms")
            if not isinstance(duration, dict):
                raise ValueError("诊断汇总格式无效")
            stages[_unique_diagnostic_label(stage_name, used_stage_labels, f"other_stage_{stage_index + 1}")] = {
                key: int(stage.get(key, 0) or 0) for key in ("succeeded", "failed", "skipped")
            } | {"duration_ms": {key: duration.get(key) for key in ("n", "p50", "p95")}}
        issues = raw.get("issue_batches") or []
        raw_outcomes = raw.get("business_outcomes") or {}
        if not isinstance(raw_outcomes, dict):
            raise ValueError("诊断汇总格式无效")
        outcome_items = sorted(raw_outcomes.items(), key=lambda item: str(item[0]))[:5]
        used_outcome_labels: set[str] = set()
        safe_outcomes: dict[str, int] = {}
        for outcome_index, (key, value) in enumerate(outcome_items):
            if not isinstance(key, str) or not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError("诊断汇总格式无效")
            label = _unique_diagnostic_label(key, used_outcome_labels, f"other_outcome_{outcome_index + 1}")
            safe_outcomes[label] = value
        issues = raw.get("issue_batches") or []
        if not isinstance(issues, list):
            raise ValueError("诊断汇总格式无效")
        feature_data = {
            "operations": int(raw.get("operations", 0)),
            "normal_return": int(raw.get("normal_return", 0)),
            "exception_end": int(raw.get("exception_end", 0)),
            "business_outcomes": safe_outcomes,
            "stages": stages,
            "issue_batches": [
                {"code": _safe_diagnostic_label(item.get("code")), "batches": item.get("batches")}
                for item in issues[:5] if isinstance(item, dict)
            ],
            "omitted_stage_count": max(0, len(raw_stages) - 5),
            "omitted_outcome_count": max(0, len(raw_outcomes) - 5),
            "omitted_issue_count": max(0, len(issues) - 5),
        }
        result_key = _unique_diagnostic_label(name, used_feature_labels, f"other_feature_{feature_index + 1}")
        result[result_key] = feature_data
    return result


def _safe_diagnostic_label(value: object) -> str:
    text = str(value or "")
    # These labels originate in local diagnostic logs; keep them inert and bounded.
    if len(text) > 32 or not re.fullmatch(r"[\w.:-]{1,32}", text, flags=re.UNICODE):
        return "其他"
    return text


def _unique_diagnostic_label(value: object, used: set[str], fallback: str) -> str:
    label = _safe_diagnostic_label(value)
    if label in used:
        label = fallback[:32]
        suffix = 2
        while label in used:
            label = f"{fallback[:26]}_{suffix}"
            suffix += 1
    used.add(label)
    return label


def diagnostics_summary(
    args: DiagnosticsSummaryArgs,
    *,
    diagnostics_path: Path,
    privacy_checker: PrivacyChecker,
) -> dict[str, Any]:
    report = collect_metrics(diagnostics_dir=diagnostics_path, since=args.since)
    result = DiagnosticsSummaryResult(
        since=str(report.get("since", args.since)),
        files_read=int(report.get("files_read", 0)),
        features=_diagnostic_features(report),
        omitted_feature_count=max(0, len(report.get("features", {})) - 8),
    )
    return _serialize_checked(result, privacy_checker, max_chars=12_000)


def validate_tool_result(tool_name: str, result: dict[str, Any]) -> dict[str, Any]:
    """Validate an adapter result against its public result schema before model use."""
    result_models: dict[str, type[BaseModel]] = {
        "applications_search": ApplicationsSearchResult,
        "jobs_search": JobsSearchResult,
        "jobs_recommend": JobsSearchResult,
        "job_detail": JobDetailResult,
        "diagnostics_summary": DiagnosticsSummaryResult,
    }
    model = result_models.get(tool_name)
    if model is None:
        raise ValueError("只读工具未注册")
    return model.model_validate(result).model_dump(mode="json")

