from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5


APPLICATION_COLUMNS = [
    "公司", "岗位", "投递状态", "官网进度", "同步状态", "最近查询时间",
    "职位描述", "职责", "职位要求", "加分项", "工作地点", "招聘项目",
]

def _company_identity(
    connection: sqlite3.Connection, company_key: str, company_label: str | None = None,
) -> tuple[str, str]:
    from jat.company import default_catalog, normalize_company_key

    normalized = normalize_company_key(company_key)
    catalog = default_catalog()
    canonical = catalog.resolve_company_key(normalized) or normalized
    if not canonical:
        canonical = normalize_company_key(company_label) or "unknown-company"
    alias_rows = connection.execute(
        "SELECT DISTINCT company_uuid FROM company_aliases WHERE alias_type='company_key' "
        "AND normalized_alias=? AND status='confirmed'", (normalized,),
    ).fetchall()
    if len(alias_rows) == 1:
        company_uuid = str(alias_rows[0][0])
        row = connection.execute("SELECT canonical_key FROM companies WHERE company_uuid=?", (company_uuid,)).fetchone()
        if row:
            canonical = str(row[0])
    else:
        company_uuid = str(uuid5(NAMESPACE_URL, f"jat:company:{canonical}"))

    rule = catalog.companies_by_key.get(canonical)
    display_name = (rule.label if rule else (company_label or company_key).strip()) or canonical
    now = datetime.now().isoformat(timespec="seconds")
    connection.execute(
        "INSERT OR IGNORE INTO companies(company_uuid,canonical_key,display_name,created_at,updated_at) VALUES(?,?,?,?,?)",
        (company_uuid, canonical, display_name, now, now),
    )
    connection.execute(
        "INSERT OR IGNORE INTO company_aliases(alias_type,normalized_alias,company_uuid,source,status,created_at) VALUES('company_key',?,?,?,'confirmed',?)",
        (normalized or canonical, company_uuid, "catalog" if rule else "legacy_key", now),
    )
    if rule:
        for alias in (rule.key, rule.label, *rule.aliases):
            value = normalize_company_key(alias)
            if value:
                connection.execute(
                    "INSERT OR IGNORE INTO company_aliases(alias_type,normalized_alias,company_uuid,source,status,created_at) VALUES('company_key',?,?,?,'confirmed',?)",
                    (value, company_uuid, "catalog", now),
                )
    if company_label:
        label_key = normalize_company_key(company_label)
        label_company = catalog.resolve_company_key(company_label)
        if label_key:
            connection.execute(
                "INSERT OR IGNORE INTO company_aliases(alias_type,normalized_alias,company_uuid,source,status,created_at) VALUES('display_label',?,?,?,?,?)",
                (label_key, company_uuid, "catalog" if label_company == canonical else "observed", "confirmed" if label_company == canonical else "pending", now),
            )
    return company_uuid, canonical


def _source_system(extra: dict[str, Any], company_key: str) -> str:
    host = _text(extra.get("capture_host")).lower().strip().rstrip(".")
    return host or f"legacy:{company_key}"


def _timestamp(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        numeric = float(value)
        if numeric > 10_000_000_000:
            numeric /= 1000
        return numeric
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


def _minimal_application_extra(value: dict[str, Any]) -> dict[str, Any]:
    """Keep normalized provenance, JD lookup hints and bounded parsing evidence in SQL."""
    allowed = {
        "applied_at", "source_id", "source_fingerprint", "capture_uuid", "capture_host",
        "capture_observation_id", "_capture_evidence",
        # JD collectors use these stable job attributes as lookup context.
        "recruitSubProjectCode", "applyPositionId", "virtualPositionId", "positionNatureCode",
        "applyPositionName", "intentionLocation", "applyCode", "applyStageCode", "ifArchive",
        "positionId", "projectId", "projectName", "applyPosition", "applyDept", "workPlaceName",
        "recruiProjectTxt", "resumeId", "personId", "statusName",
    }
    result = {key: value[key] for key in allowed if key in value}
    resume_profile = value.get("resumeProfile")
    if isinstance(resume_profile, dict) and resume_profile.get("recruiProjectTxt") is not None:
        result["resumeProfile"] = {"recruiProjectTxt": resume_profile["recruiProjectTxt"]}
    evidence = result.get("_capture_evidence")
    if isinstance(evidence, dict):
        evidence_keys = {
            "request_index", "item_index", "items_path", "job_title_path",
            "status_path", "id_path", "applied_at_path", "rule_source",
        }
        result["_capture_evidence"] = {key: evidence[key] for key in evidence_keys if key in evidence}
    else:
        result.pop("_capture_evidence", None)
    return result


def _application_metadata(extra: dict[str, Any]) -> tuple[str, str]:
    fields: list[tuple[str, Any]] = []

    def visit(value: Any, prefix: str = "") -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                path = f"{prefix}.{key}" if prefix else str(key)
                fields.append((path, child))
                visit(child, path)
        elif isinstance(value, list):
            for child in value:
                visit(child, prefix)

    visit(extra)
    job_id_keys = ("applypositionid", "positionid", "jobid", "jobadid", "jobcode")
    job_id = _first_metadata_value(fields, job_id_keys)
    applied_at_keys = (
        "appliedat", "applicationtime", "applytime", "createtime", "submitdate",
        "deliverydate", "addtime", "createdate",
    )
    applied_at = _first_metadata_value(fields, applied_at_keys)
    return job_id or "NONE", _normalize_application_time(applied_at) if applied_at else "NONE"


def _first_metadata_value(fields: list[tuple[str, Any]], keys: tuple[str, ...]) -> str:
    normalized = lambda value: "".join(char.lower() for char in value if char.isalnum())
    for key in keys:
        for path, value in fields:
            if normalized(path.rsplit(".", 1)[-1]) != key:
                continue
            if isinstance(value, (str, int, float)) and not isinstance(value, bool):
                text = str(value).strip()
                if text and text.upper() != "NONE":
                    return text
    return ""


def _normalize_application_time(value: str) -> str:
    from datetime import timezone

    try:
        numeric = float(value)
        if numeric > 10_000_000_000:
            numeric /= 1000
        if numeric > 100_000_000:
            return datetime.fromtimestamp(numeric, timezone.utc).replace(microsecond=0).isoformat()
        return "NONE"
    except (ValueError, OverflowError, OSError):
        pass
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return "NONE"
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.replace(microsecond=0).isoformat(sep=" ")


def _json_object(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    try:
        data = json.loads(value or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            return {}
    return data if isinstance(data, dict) else {}


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


