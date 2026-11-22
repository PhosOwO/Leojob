from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from openpyxl.utils import get_column_letter

from jat.persistence.common import APPLICATION_COLUMNS, _company_identity, _json_object, _text
from jat.persistence.database import database_session
from jat.persistence.applications import _upsert_row, list_applications

def export_workbook(path: Path, workbook_path: Path) -> None:
    from openpyxl import Workbook

    rows = list_applications(path)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "投递进度"
    sheet.append([
        *APPLICATION_COLUMNS, "__row_uuid", "__capture_uuid", "__company_key",
        "__capture_host", "__source_application_id",
    ])
    for row in rows:
        extra = _json_object(row.get("extra_data"))
        sheet.append([
            row["company"], row["job_title"], row["application_status"], row["official_progress"],
            row["sync_status"], row["last_queried_at"], row["jd_description"], row["jd_responsibilities"],
            row["jd_requirements"], row["jd_bonus"], row["jd_location"], row["jd_project"],
            row["record_uuid"], extra.get("capture_uuid"), row["company_key"], extra.get("capture_host"),
            row.get("source_application_id") or extra.get("source_id"),
        ])
    for index in range(len(APPLICATION_COLUMNS) + 1, len(APPLICATION_COLUMNS) + 6):
        sheet.column_dimensions[get_column_letter(index)].hidden = True
    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(workbook_path)


def applications_as_matches(path: Path) -> list[dict[str, Any]]:
    result = []
    for row in list_applications(path):
        jd = _json_object(row.get("jd_data"))
        if not any(row.get(key) for key in ("jd_description", "jd_responsibilities", "jd_requirements", "jd_bonus")) and not jd:
            continue
        result.append({
            **jd,
            "company": row["company_key"], "company_label": row["company"],
            "applied_title": row["job_title"], "jd_source": row["jd_source"],
            "responsibilities": row["jd_responsibilities"], "requirements": row["jd_requirements"],
            "bonus": row["jd_bonus"], "description": row["jd_description"],
            "location": row["jd_location"], "project": row["jd_project"],
        })
    return result


def upsert_jd_matches(path: Path, matches: list[dict[str, Any]]) -> None:
    with database_session(path) as connection:
        for match in matches:
            company_key = _text(match.get("company"))
            title = _text(match.get("applied_title"))
            if not company_key or not title:
                continue
            company_uuid, _ = _company_identity(connection, company_key, _text(match.get("company_label")))
            candidates = connection.execute(
                "SELECT * FROM applications WHERE company_uuid=? AND lower(job_title)=lower(?) AND is_archived=0 "
                "ORDER BY updated_at DESC,rowid DESC",
                (company_uuid, title),
            ).fetchall()
            if len(candidates) > 1:
                continue
            existing = candidates[0] if candidates else None
            if existing is None:
                record = {
                    "record_uuid": str(uuid4()), "company_key": company_key,
                    "company": _text(match.get("company_label")) or company_key, "job_title": title,
                    "application_status": None, "official_progress": None, "sync_status": None,
                    "last_queried_at": None, "extra_data": {}, "company_uuid": company_uuid,
                }
            else:
                record = dict(existing)
            if existing is not None and record.get("jd_source") == 0:
                continue
            jd = _jd_fields(match)
            has_body = any(match.get(key) for key in ("responsibilities", "requirements", "bonus", "description"))
            if existing is None or has_body:
                for key, value in jd.items():
                    if value is not None:
                        record[key] = value
            _upsert_row(connection, record)


def _jd_fields(match: dict[str, Any] | None) -> dict[str, Any]:
    if not match:
        return {}
    if any(match.get(key) for key in ("responsibilities", "requirements", "bonus", "description")):
        source = match.get("jd_source")
        if source not in (0, 1, 3):
            evidence = " ".join(str(item) for item in match.get("evidence", []))
            if "JD 正文来自本地抓包" in evidence or "抓包响应" in evidence:
                source = 1
            elif "接口" in evidence or "来源：" in evidence or "来源:" in evidence:
                source = 3
            else:
                source = None
    else:
        source = match.get("jd_source") if match.get("jd_source") in (0, 1, 3) else None
    return {
        "jd_source": source,
        "jd_description": match.get("description"),
        "jd_responsibilities": match.get("responsibilities"),
        "jd_requirements": match.get("requirements"),
        "jd_bonus": match.get("bonus"),
        "jd_location": match.get("location"),
        "jd_project": match.get("project"),
        "jd_data": match,
    }


def _capture_jds(database_path: Path, captures_dir: Path) -> int:
    if not captures_dir.exists():
        return 0
    saved = 0
    with database_session(database_path) as connection:
        for path in captures_dir.glob("*-latest.json"):
            try:
                capture = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(capture, dict):
                continue
            company_key = _text(capture.get("company")) or path.name.removesuffix("-latest.json")
            requests = capture.get("requests")
            if not isinstance(requests, list):
                continue
            for request in requests:
                if not isinstance(request, dict) or not isinstance(request.get("responseJson"), (dict, list)):
                    continue
                for candidate in _jd_candidates(request["responseJson"]):
                    title = _text(candidate.get("title"))
                    if not title:
                        continue
                    company_uuid, _ = _company_identity(connection, company_key)
                    jd_rows = connection.execute(
                        "SELECT * FROM applications WHERE company_uuid=? AND lower(job_title)=lower(?) AND is_archived=0",
                        (company_uuid, title),
                    ).fetchall()
                    if len(jd_rows) != 1:
                        continue
                    row = jd_rows[0]
                    existing = dict(row)
                    if existing.get("jd_source") in (0, 3) or any(
                        existing.get(field) for field in ("jd_description", "jd_responsibilities", "jd_requirements", "jd_bonus")
                    ):
                        continue
                    description = candidate.get("description")
                    requirements = candidate.get("requirements")
                    if not description and not requirements:
                        continue
                    jd_record = {
                        "jd_source": 1, "description": description,
                        "responsibilities": description, "requirements": requirements,
                        "bonus": candidate.get("bonus"), "location": candidate.get("location"),
                        "project": candidate.get("project"), "status": "matched_capture",
                        "matched_title": title, "evidence": ["JD 正文来自本地抓包响应"],
                    }
                    for key, value in _jd_fields(jd_record).items():
                        if value is not None:
                            existing[key] = value
                    _upsert_row(connection, existing)
                    saved += 1
    return saved


def _jd_candidates(value: Any) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    if isinstance(value, dict):
        title = next((_text(value.get(key)) for key in ("title", "jobTitle", "positionName", "jobName", "name", "applyPosition") if _text(value.get(key))), "")
        description = next((_text(value.get(key)) for key in ("description", "jobDescription", "responsibilities", "jobDuty", "duty") if _text(value.get(key))), "")
        requirements = next((_text(value.get(key)) for key in ("requirement", "requirements", "jobRequirement", "positionDemand", "qualification", "jobRequirements") if _text(value.get(key))), "")
        if title:
            candidates.append({
                "title": title, "description": description, "requirements": requirements,
                "bonus": _text(value.get("bonus")) or _text(value.get("bonusPoint")),
                "location": _text(value.get("location")) or _text(value.get("workPlaceName")),
                "project": _text(value.get("project")) or _text(value.get("projectName")),
            })
        for child in value.values():
            candidates.extend(_jd_candidates(child))
    elif isinstance(value, list):
        for child in value:
            candidates.extend(_jd_candidates(child))
    return candidates


