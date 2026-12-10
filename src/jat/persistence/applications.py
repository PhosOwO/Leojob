from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from jat.capture.title_validation import is_valid_job_title

from jat.persistence.common import _application_metadata, _company_identity, _first_metadata_value, _json_object, _minimal_application_extra, _normalize_application_time, _source_system, _text, _timestamp
from jat.persistence.database import connect_database, database_session

def list_applications(path: Path, *, include_archived: bool = False) -> list[dict[str, Any]]:
    with database_session(path) as connection:
        where = "" if include_archived else "WHERE a.is_archived=0 AND COALESCE(c.is_archived,0)=0"
        rows = connection.execute(
            f"SELECT a.*,COALESCE(NULLIF(c.user_display_name,''),c.display_name) AS _company_display_name,c.is_archived AS _company_archived, "
            f"c.created_at AS company_created_at "
            f"FROM applications a LEFT JOIN companies c ON c.company_uuid=a.company_uuid {where} ORDER BY a.rowid"
        ).fetchall()
    records = []
    for row in rows:
        record = dict(row)
        if record.get("_company_display_name"):
            record["company"] = record["_company_display_name"]
        record.pop("_company_display_name", None)
        record.pop("_company_archived", None)
        records.append(record)
    return records


def company_uuid_for_key(path: Path, company_key: str, company_label: str | None = None) -> str:
    with database_session(path) as connection:
        return _company_identity(connection, company_key, company_label)[0]


def archive_application(path: Path, record_uuid: str, *, reason: str = "user_deleted") -> None:
    with database_session(path) as connection:
        row = connection.execute("SELECT * FROM applications WHERE record_uuid=? AND is_archived=0", (record_uuid,)).fetchone()
        if row is None:
            raise ValueError("这条投递记录已不存在，请刷新后重试。")
        rows = connection.execute(
            "SELECT * FROM applications WHERE company_uuid=? AND is_archived=0",
            (row["company_uuid"],),
        ).fetchall()
        now = datetime.now().isoformat(timespec="seconds")
        for item in rows:
            _archive_row(connection, dict(item), reason=reason)
        connection.execute(
            "UPDATE applications SET is_archived=1,archive_scope='company',archived_at=?,archive_reason=? "
            "WHERE company_uuid=? AND is_archived=0",
            (now, reason, row["company_uuid"]),
        )
        connection.execute(
            "UPDATE companies SET is_archived=1,updated_at=? WHERE company_uuid=?",
            (now, row["company_uuid"]),
        )
        connection.execute(
            "UPDATE application_identity_registry SET state='archived',record_location='active',updated_at=? "
            "WHERE company_uuid=? AND record_uuid IN (SELECT record_uuid FROM applications WHERE company_uuid=?)",
            (now, row["company_uuid"], row["company_uuid"]),
        )


def agent_company_archive_candidates(path: Path, company: str) -> list[dict[str, Any]]:
    """Find exact active company identities and their active records for an Agent preview."""
    if not isinstance(company, str) or not company.strip() or len(company) > 200:
        raise ValueError("请提供公司名称。")
    wanted = " ".join(company.casefold().split())
    with database_session(path) as connection:
        rows = connection.execute(
            "SELECT a.record_uuid,a.company_uuid,a.company,a.company_key,c.display_name,c.canonical_key "
            "FROM applications a JOIN companies c ON c.company_uuid=a.company_uuid "
            "WHERE a.is_archived=0 AND c.is_archived=0 ORDER BY a.record_uuid"
        ).fetchall()
        alias_rows = connection.execute(
            "SELECT normalized_alias,company_uuid FROM company_aliases WHERE status='confirmed' "
            "AND alias_type IN ('company_key','display_label')"
        ).fetchall()
    aliases: dict[str, set[str]] = {}
    for row in alias_rows:
        alias = " ".join(str(row["normalized_alias"] or "").casefold().split())
        if alias:
            aliases.setdefault(alias, set()).add(str(row["company_uuid"]))
    candidates: dict[str, dict[str, Any]] = {}
    for row in rows:
        uuid = str(row["company_uuid"] or "")
        names = {
            " ".join(str(row[field] or "").casefold().split())
            for field in ("company", "company_key", "display_name", "canonical_key")
        }
        alias_matches = aliases.get(wanted, set())
        if wanted in names or uuid in alias_matches:
            item = candidates.setdefault(uuid, {
                "company_uuid": uuid,
                "display_name": str(row["display_name"] or row["company"] or ""),
                "record_uuids": [],
            })
            item["record_uuids"].append(str(row["record_uuid"]))
    return [candidates[key] for key in sorted(candidates)]


def agent_archive_company_if_unchanged(
    path: Path, company_uuid: str, expected_record_uuids: list[str], *, reason: str = "user_deleted",
) -> int:
    """Atomically recheck an approved company scope, snapshot, and archive all records."""
    if (not isinstance(company_uuid, str) or not company_uuid.strip() or len(company_uuid) > 80
            or not isinstance(expected_record_uuids, list) or not expected_record_uuids
            or any(not isinstance(item, str) or not item or len(item) > 80 for item in expected_record_uuids)):
        raise ValueError("公司归档范围无效，请重新确认。")
    expected = sorted(set(expected_record_uuids))
    if len(expected) != len(expected_record_uuids):
        raise ValueError("公司归档范围无效，请重新确认。")
    connection = connect_database(path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        company = connection.execute(
            "SELECT company_uuid FROM companies WHERE company_uuid=? AND is_archived=0", (company_uuid,),
        ).fetchone()
        current_rows = connection.execute(
            "SELECT * FROM applications WHERE company_uuid=? AND is_archived=0 ORDER BY record_uuid",
            (company_uuid,),
        ).fetchall()
        current = [str(row["record_uuid"]) for row in current_rows]
        if company is None or current != expected:
            raise ValueError("公司投递范围在确认期间已变化，请重新预览并确认。")
        now = datetime.now().isoformat(timespec="seconds")
        for row in current_rows:
            _archive_row(connection, dict(row), reason=reason)
        cursor = connection.execute(
            "UPDATE applications SET is_archived=1,archive_scope='company',archived_at=?,archive_reason=? "
            "WHERE company_uuid=? AND is_archived=0",
            (now, reason, company_uuid),
        )
        if cursor.rowcount != len(expected):
            raise ValueError("公司投递范围在归档期间已变化，请重新预览并确认。")
        company_cursor = connection.execute(
            "UPDATE companies SET is_archived=1,updated_at=? WHERE company_uuid=? AND is_archived=0",
            (now, company_uuid),
        )
        if company_cursor.rowcount != 1:
            raise ValueError("公司状态在归档期间已变化，请重新预览并确认。")
        connection.execute(
            "UPDATE application_identity_registry SET state='archived',record_location='active',updated_at=? "
            "WHERE company_uuid=? AND record_uuid IN (SELECT record_uuid FROM applications "
            "WHERE company_uuid=? AND archived_at=? AND archive_reason=? AND archive_scope='company')",
            (now, company_uuid, company_uuid, now, reason),
        )
        connection.commit()
        return len(expected)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def restore_company_applications(path: Path, company_uuid: str) -> int:
    now = datetime.now().isoformat(timespec="seconds")
    with database_session(path) as connection:
        company = connection.execute("SELECT 1 FROM companies WHERE company_uuid=?", (company_uuid,)).fetchone()
        if company is None:
            raise ValueError("公司记录不存在，请刷新后重试。")
        connection.execute("UPDATE companies SET is_archived=0,updated_at=? WHERE company_uuid=?", (now, company_uuid))
        cursor = connection.execute(
            "UPDATE applications SET is_archived=0,archive_scope=NULL,archived_at=NULL,archive_reason=NULL "
            "WHERE company_uuid=? AND is_archived=1 AND archive_scope='company'",
            (company_uuid,),
        )
        connection.execute(
            "UPDATE application_identity_registry SET state='active',record_location='active',updated_at=? "
            "WHERE company_uuid=? AND record_uuid IN (SELECT record_uuid FROM applications WHERE company_uuid=? AND is_archived=0)",
            (now, company_uuid, company_uuid),
        )
        return int(cursor.rowcount)


def _archive_duplicate_applications(connection: sqlite3.Connection) -> None:
    keys = connection.execute(
        "SELECT company_key, job_title FROM applications GROUP BY company_key, job_title HAVING COUNT(*) > 1"
    ).fetchall()
    for item in keys:
        rows = connection.execute(
            "SELECT * FROM applications WHERE company_key=? AND job_title=? ORDER BY updated_at DESC, created_at DESC, rowid DESC",
            (item[0], item[1]),
        ).fetchall()
        for row in rows[1:]:
            _archive_row(connection, dict(row), reason="duplicate_company_consolidation")
            connection.execute("DELETE FROM applications WHERE record_uuid=?", (row["record_uuid"],))


def _archive_row(connection: sqlite3.Connection, row: dict[str, Any], *, reason: str) -> None:
    company_uuid = str(row.get("company_uuid") or _company_identity(
        connection, str(row.get("company_key") or ""), str(row.get("company") or ""),
    )[0])
    extra = _minimal_application_extra(_json_object(row.get("extra_data")))
    source_system = str(row.get("source_system") or _source_system(extra, str(row.get("company_key") or "")))
    source_id = str(row.get("source_application_id") or extra.get("source_id") or "")
    fingerprint = str(row.get("source_fingerprint") or extra.get("source_fingerprint") or "")
    archived_at = datetime.now().isoformat(timespec="seconds")
    snapshot = dict(row)
    snapshot["extra_data"] = json.dumps(extra, ensure_ascii=False, default=str)
    snapshot.update({"company_uuid": company_uuid, "source_system": source_system,
                     "source_application_id": source_id or None, "source_fingerprint": fingerprint or None,
                     "is_archived": 1, "archived_at": archived_at, "archive_reason": reason})
    connection.execute(
        "INSERT OR IGNORE INTO archived_applications(record_uuid,company_key,archived_at,reason,record_json,company_uuid,source_system,source_application_id,source_fingerprint) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (row["record_uuid"], row["company_key"], archived_at, reason,
         json.dumps(snapshot, ensure_ascii=False, default=str), company_uuid, source_system, source_id or None, fingerprint or None),
    )


def reconcile_invalid_capture_titles(path: Path) -> int:
    """Archive legacy status-as-title rows only when one real source row proves the match."""
    archived = 0
    with database_session(path) as connection:
        rows = connection.execute(
            "SELECT * FROM applications WHERE is_archived=0 AND source_application_id IS NULL"
        ).fetchall()
        for legacy in rows:
            archived += _reconcile_invalid_title_row(connection, legacy)
    return archived


def _reconcile_invalid_title_row(connection: sqlite3.Connection, legacy: sqlite3.Row) -> int:
    extra = _json_object(legacy["extra_data"])
    evidence = extra.get("_capture_evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    if is_valid_job_title(
        str(legacy["job_title"] or ""),
        field_path=str(evidence.get("job_title_path") or ""),
        raw_status=str(legacy["official_progress"] or legacy["application_status"] or ""),
    ):
        return 0
    applied_at = str(legacy["applied_at"] or "")
    status = str(legacy["official_progress"] or legacy["application_status"] or "")
    if not applied_at or not status:
        return 0
    matches = connection.execute(
        "SELECT * FROM applications WHERE is_archived=0 AND source_application_id IS NOT NULL "
        "AND company_uuid=? AND source_system=? AND applied_at=? "
        "AND COALESCE(official_progress,application_status,'')=?",
        (legacy["company_uuid"], legacy["source_system"], applied_at, status),
    ).fetchall()
    if len(matches) != 1:
        return 0
    _archive_row(connection, dict(legacy), reason="invalid_capture_title_reconciled")
    now = datetime.now().isoformat(timespec="seconds")
    connection.execute(
        "UPDATE applications SET is_archived=1,archive_scope='identity',archived_at=?,archive_reason=? "
        "WHERE record_uuid=?",
        (now, "invalid_capture_title_reconciled", legacy["record_uuid"]),
    )
    connection.execute(
        "UPDATE application_identity_registry SET state='archived',record_location='archive',updated_at=? "
        "WHERE record_uuid=?",
        (now, legacy["record_uuid"]),
    )
    return 1


def _archive_invalid_title_duplicates(connection: sqlite3.Connection, record_uuid: str) -> None:
    canonical = connection.execute(
        "SELECT * FROM applications WHERE record_uuid=? AND is_archived=0 AND source_application_id IS NOT NULL",
        (record_uuid,),
    ).fetchone()
    if canonical is None or not canonical["applied_at"]:
        return
    legacy_rows = connection.execute(
        "SELECT * FROM applications WHERE is_archived=0 AND source_application_id IS NULL "
        "AND company_uuid=? AND source_system=? AND applied_at=? "
        "AND COALESCE(official_progress,application_status,'')=?",
        (canonical["company_uuid"], canonical["source_system"], canonical["applied_at"],
         canonical["official_progress"] or canonical["application_status"] or ""),
    ).fetchall()
    for legacy in legacy_rows:
        _reconcile_invalid_title_row(connection, legacy)


def _identity_registry_row(
    connection: sqlite3.Connection, company_uuid: str, source_system: str,
    kind: str, value: str,
) -> sqlite3.Row | None:
    exact = connection.execute(
        "SELECT * FROM application_identity_registry WHERE company_uuid=? AND source_system=? AND identity_kind=? AND identity_value=?",
        (company_uuid, source_system, kind, value),
    ).fetchone()
    if exact is not None:
        return exact
    candidates = connection.execute(
        "SELECT * FROM application_identity_registry WHERE company_uuid=? AND identity_kind=? AND identity_value=?",
        (company_uuid, kind, value),
    ).fetchall()
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        raise ValueError("来源身份在多个招聘系统中冲突，已跳过以避免错误合并")
    return None


def _register_application_identity(
    connection: sqlite3.Connection, *, company_uuid: str, source_system: str,
    source_id: str, fingerprint: str, record_uuid: str, state: str, location: str,
) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    for kind, value in (("source_id", source_id), ("fingerprint", fingerprint)):
        if not value:
            continue
        existing = _identity_registry_row(connection, company_uuid, source_system, kind, value)
        if existing and existing["state"] == "conflict":
            raise ValueError("来源身份存在多条历史记录，已跳过以避免错误重绑")
        if existing and str(existing["record_uuid"] or "") != record_uuid:
            existing_state = str(existing["state"])
            if existing_state == "archived" or state == "archived":
                chosen_uuid = str(existing["record_uuid"] or record_uuid)
                chosen_location = str(existing["record_location"] or location)
                next_state = "archived"
            else:
                connection.execute(
                    "UPDATE application_identity_registry SET record_uuid=NULL,record_location=NULL,state='conflict',conflict_count=conflict_count+1,updated_at=? "
                    "WHERE company_uuid=? AND source_system=? AND identity_kind=? AND identity_value=?",
                    (now, company_uuid, existing["source_system"], kind, value),
                )
                raise ValueError("同一官网来源 ID 已关联其他本地记录，已标记身份冲突")
        else:
            chosen_uuid = record_uuid
            chosen_location = location
            next_state = state
        connection.execute(
            "INSERT OR REPLACE INTO application_identity_registry "
            "(company_uuid,source_system,identity_kind,identity_value,record_uuid,record_location,state,conflict_count,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (company_uuid, source_system, kind, value, chosen_uuid, chosen_location, next_state,
             int(existing["conflict_count"] or 0) if existing else 0, now),
        )


def _refresh_archived_capture(
    connection: sqlite3.Connection, registry: sqlite3.Row, *, app: Any,
    company_key: str, company_label: str, capture_uuid: str, capture_host: str,
    fingerprint: str,
) -> None:
    record_uuid = str(registry["record_uuid"] or "")
    if not record_uuid:
        raise ValueError("归档身份缺少记录标识，需要人工核对")
    active = connection.execute("SELECT * FROM applications WHERE record_uuid=?", (record_uuid,)).fetchone()
    raw_status = _text(getattr(app, "raw_status", None))
    app_extra = getattr(app, "extra", {})
    app_extra = dict(app_extra) if isinstance(app_extra, dict) else {}
    app_extra.update({"source_id": getattr(app, "source_id", None), "capture_uuid": capture_uuid,
                      "capture_host": capture_host})
    if fingerprint:
        app_extra["source_fingerprint"] = fingerprint
    now = datetime.now().isoformat(timespec="seconds")

    def restore_identity() -> None:
        connection.execute(
            "UPDATE companies SET is_archived=0,updated_at=? WHERE company_uuid=?",
            (now, registry["company_uuid"]),
        )
        connection.execute(
            "UPDATE applications SET is_archived=0,archive_scope=NULL,archived_at=NULL,archive_reason=NULL "
            "WHERE record_uuid=?",
            (record_uuid,),
        )
        connection.execute(
            "UPDATE application_identity_registry SET state='active',record_location='active',updated_at=? "
            "WHERE company_uuid=? AND record_uuid=?",
            (now, registry["company_uuid"], record_uuid),
        )

    if active is not None:
        _upsert_row(connection, {
            **dict(active), "company": company_label or company_key,
            "job_title": _text(getattr(app, "job_title", None)),
            "application_status": raw_status, "official_progress": raw_status,
            "extra_data": {**_json_object(active["extra_data"]), **app_extra},
        })
        restore_identity()
        return

    archived = connection.execute("SELECT * FROM archived_applications WHERE record_uuid=?", (record_uuid,)).fetchone()
    if archived is None:
        raise ValueError("归档身份索引找不到记录，需要人工核对")
    try:
        record = json.loads(archived["record_json"] or "{}")
    except (TypeError, ValueError):
        record = {}
    if not isinstance(record, dict):
        record = {}
    old_extra = _json_object(record.get("extra_data"))
    old_extra.update(app_extra)
    record.update({
        "company_key": str(record.get("company_key") or company_key),
        "company_uuid": str(registry["company_uuid"]),
        "company": company_label or str(record.get("company") or company_key),
        "job_title": _text(getattr(app, "job_title", None)),
        "application_status": raw_status or record.get("application_status"),
        "official_progress": raw_status or record.get("official_progress"),
        "source_system": str(registry["source_system"]),
        "source_application_id": str(getattr(app, "source_id", None) or ""),
        "source_fingerprint": fingerprint or record.get("source_fingerprint"),
        "extra_data": old_extra,
        "is_archived": False,
        "archive_scope": None,
        "archived_at": None,
        "archive_reason": None,
        "updated_at": now,
    })
    _upsert_row(connection, record)
    restore_identity()


def upsert_capture_applications(
    path: Path, applications: list[Any], *, company_label: str, capture_uuid: str, capture_host: str,
    captures_dir: Path | None = None,
) -> tuple[int, int]:
    applications = _latest_application_per_company_title(applications)
    count = 0
    failures = 0
    fingerprint_counts = Counter(
        value for value in (_capture_source_fingerprint(app) for app in applications) if value
    )
    unstable_counts: dict[tuple[str, str], int] = {}
    for app in applications:
        company_key = _text(getattr(app, "company", None))
        title = _text(getattr(app, "job_title", None)).casefold()
        extra = getattr(app, "extra", {})
        observation_id = _text(extra.get("capture_observation_id")) if isinstance(extra, dict) else ""
        fingerprint = _capture_source_fingerprint(app)
        fingerprint_is_unique = bool(fingerprint and fingerprint_counts.get(fingerprint) == 1)
        if (company_key and title and not _text(getattr(app, "source_id", None))
                and not observation_id and not fingerprint_is_unique):
            key = (company_key, title)
            unstable_counts[key] = unstable_counts.get(key, 0) + 1
    with database_session(path) as connection:
        for app in applications:
            title = _text(getattr(app, "job_title", None))
            company_key = _text(getattr(app, "company", None))
            if not title or not company_key:
                continue
            app_extra = getattr(app, "extra", {})
            app_extra = app_extra if isinstance(app_extra, dict) else {}
            evidence = app_extra.get("_capture_evidence")
            evidence = evidence if isinstance(evidence, dict) else {}
            if not is_valid_job_title(
                title, field_path=str(evidence.get("job_title_path") or ""),
                raw_status=_text(getattr(app, "raw_status", None)),
            ):
                failures += 1
                continue
            if unstable_counts.get((company_key, title.casefold()), 0) > 1:
                failures += 1
                from jat.executor import record_exception
                from jat.sync.diagnostics import ISSUES as SYNC_ISSUES
                record_exception(
                    ValueError("同公司同岗位缺少稳定来源身份，已保留抓包但未合并记录"),
                    issue=SYNC_ISSUES["WRITE_FAILED"], company=company_key,
                )
                continue
            connection.execute("SAVEPOINT jat_capture_record")
            row = None
            record_id = ""
            try:
                source_id = _text(getattr(app, "source_id", None))
                source_fingerprint = _capture_source_fingerprint(app)
                observation_id = _text(app_extra.get("capture_observation_id"))
                fingerprint_is_unique = bool(
                    source_fingerprint and fingerprint_counts.get(source_fingerprint) == 1
                )
                company_uuid, _ = _company_identity(connection, company_key, company_label)
                source_system = _source_system({"capture_host": capture_host}, company_key)
                identity = None
                if source_id:
                    identity = _identity_registry_row(connection, company_uuid, source_system, "source_id", source_id)
                if identity is None and not source_id and fingerprint_is_unique:
                    identity = _identity_registry_row(
                        connection, company_uuid, source_system, "fingerprint", source_fingerprint
                    )
                if identity is None and observation_id:
                    identity = _identity_registry_row(
                        connection, company_uuid, source_system, "fingerprint", f"capture-observation:{observation_id}"
                    )
                if identity is not None:
                    if identity["state"] == "conflict":
                        raise ValueError("来源身份存在多条历史记录，已跳过以避免错误重绑")
                    if identity["state"] == "archived":
                        _refresh_archived_capture(
                            connection, identity, app=app, company_key=company_key,
                            company_label=company_label, capture_uuid=capture_uuid,
                            capture_host=capture_host, fingerprint=source_fingerprint,
                        )
                        connection.execute("RELEASE SAVEPOINT jat_capture_record")
                        count += 1
                        continue
                    record_id = str(identity["record_uuid"] or "")
                    row = connection.execute("SELECT * FROM applications WHERE record_uuid=?", (record_id,)).fetchone()
                    if row is None:
                        raise ValueError("来源身份索引指向缺失记录，已跳过以避免新建重复记录")
                candidates = connection.execute(
                    "SELECT * FROM applications WHERE company_uuid=? AND is_archived=0 ORDER BY updated_at DESC, rowid DESC",
                    (company_uuid,),
                ).fetchall()
                if row is None:
                    by_source_id = [candidate for candidate in candidates
                                    if source_id and str(candidate["source_application_id"] or "") == source_id]
                    if len(by_source_id) > 1:
                        raise ValueError("官网申请 ID 对应多条本地记录，已跳过以避免重绑身份")
                    if by_source_id:
                        row = by_source_id[0]
                if row is None and source_fingerprint and fingerprint_is_unique and not source_id:
                    same_title = [candidate for candidate in candidates
                                  if candidate["job_title"].casefold() == title.casefold()
                                  and not str(candidate["source_application_id"] or "")]
                    by_fingerprint = [candidate for candidate in same_title
                                      if str(candidate["source_fingerprint"] or "") == source_fingerprint]
                    if len(by_fingerprint) > 1:
                        raise ValueError("本地投递指纹对应多条记录，已跳过以避免重绑身份")
                    if by_fingerprint:
                        row = by_fingerprint[0]
                title_changed = bool(row and row["job_title"] != title)
                extra = _json_object(row["extra_data"]) if row else {}
                if isinstance(app_extra, dict):
                    extra.update(app_extra)
                if source_id:
                    extra["source_id"] = source_id
                extra.update({"capture_uuid": capture_uuid, "capture_host": capture_host})
                if source_fingerprint:
                    extra["source_fingerprint"] = source_fingerprint
                record_id = row["record_uuid"] if row else str(uuid4())
                company_archived = connection.execute(
                    "SELECT is_archived FROM companies WHERE company_uuid=?", (company_uuid,),
                ).fetchone()
                is_archived = bool(company_archived and company_archived[0])
                _upsert_row(connection, {
                    "record_uuid": record_id,
                    "company_key": company_key, "company": company_label or company_key, "job_title": title,
                    "application_status": _text(getattr(app, "raw_status", None)),
                    "official_progress": _text(getattr(app, "raw_status", None)),
                    "sync_status": None, "last_queried_at": None, "extra_data": extra,
                    "company_uuid": company_uuid, "source_system": source_system,
                    "source_application_id": source_id, "source_fingerprint": source_fingerprint,
                    "is_archived": is_archived,
                    "archive_scope": "company" if is_archived else None,
                    "archived_at": datetime.now().isoformat(timespec="seconds") if is_archived else None,
                    "archive_reason": "company_archived" if is_archived else None,
                })
                if company_label:
                    connection.execute("UPDATE companies SET display_name=CASE WHEN user_display_name IS NOT NULL THEN user_display_name WHEN display_name_context_hash IS NOT NULL THEN display_name ELSE ? END,updated_at=? WHERE company_uuid=?",
                                       (company_label, datetime.now().isoformat(timespec="seconds"), company_uuid))
                    display_row = connection.execute("SELECT display_name FROM companies WHERE company_uuid=?", (company_uuid,)).fetchone()
                    resolved_label = str(display_row[0]) if display_row else company_label
                    connection.execute("UPDATE applications SET company=? WHERE company_uuid=?", (resolved_label, company_uuid))
                if title_changed:
                    connection.execute(
                        "UPDATE applications SET jd_source=NULL,jd_description=NULL,jd_responsibilities=NULL,jd_requirements=NULL,jd_bonus=NULL,jd_location=NULL,jd_project=NULL,jd_data='{}' WHERE record_uuid=?",
                        (record_id,),
                    )
                if is_archived:
                    archived_row = connection.execute("SELECT * FROM applications WHERE record_uuid=?", (record_id,)).fetchone()
                    if archived_row is not None:
                        _archive_row(connection, dict(archived_row), reason="company_archived")
                _register_application_identity(
                    connection, company_uuid=company_uuid, source_system=source_system,
                    source_id=source_id,
                    fingerprint=(
                        source_fingerprint if source_id or fingerprint_is_unique
                        else f"capture-observation:{observation_id}" if observation_id
                        else None
                    ),
                    record_uuid=record_id,
                    state="archived" if is_archived else "active", location="active",
                )
                _archive_invalid_title_duplicates(connection, record_id)
                connection.execute("RELEASE SAVEPOINT jat_capture_record")
                count += 1
            except Exception as exc:
                connection.execute("ROLLBACK TO SAVEPOINT jat_capture_record")
                connection.execute("RELEASE SAVEPOINT jat_capture_record")
                from jat.executor import record_exception
                from jat.sync.diagnostics import ISSUES as SYNC_ISSUES

                record_exception(exc, issue=SYNC_ISSUES["WRITE_FAILED"], company=company_key, record_uuid=record_id)
                failures += 1
    try:
        from jat.persistence.jd import _capture_jds

        _capture_jds(path, captures_dir or path.parent.parent / "config" / "captures")
    except Exception as exc:
        # Core application rows are already committed; a JD extraction issue
        # must not make capture report that those rows were rolled back.
        from jat.executor import record_exception
        from jat.sync.diagnostics import ISSUES as SYNC_ISSUES

        record_exception(exc, issue=SYNC_ISSUES["WRITE_FAILED"])
    return count, failures


def _latest_application_per_company_title(applications: list[Any]) -> list[Any]:
    selected: dict[str, Any] = {}
    selected_times: dict[str, float | None] = {}
    fingerprint_counts = Counter(
        value for value in (_capture_source_fingerprint(app) for app in applications) if value
    )
    for index, app in enumerate(applications):
        company_key = _text(getattr(app, "company", None))
        if not company_key:
            continue
        extra = getattr(app, "extra", {})
        applied_at = extra.get("applied_at") if isinstance(extra, dict) else None
        timestamp = _timestamp(applied_at)
        source_id = _text(getattr(app, "source_id", None))
        source_fingerprint = _capture_source_fingerprint(app)
        # Official IDs remain authoritative. A local fingerprint can distinguish
        # no-ID records without pretending that a job ID is an application ID.
        observation_id = _text(extra.get("capture_observation_id")) if isinstance(extra, dict) else ""
        fingerprint_is_unique = bool(source_fingerprint and fingerprint_counts.get(source_fingerprint) == 1)
        key = (company_key, f"id:{source_id}" if source_id else
               f"fingerprint:{source_fingerprint}" if fingerprint_is_unique else
               f"observation:{observation_id}" if observation_id else
               f"unidentified:{index}")
        previous = selected_times.get(key)
        if key not in selected or (timestamp is not None and (previous is None or timestamp > previous)):
            selected[key] = app
            selected_times[key] = timestamp
    return list(selected.values())


def _capture_source_fingerprint(app: Any) -> str | None:
    extra = getattr(app, "extra", {})
    if not isinstance(extra, dict):
        return None
    title = _text(getattr(app, "job_title", None)).casefold()
    company = _text(getattr(app, "company", None)).casefold()
    applied_at = _text(extra.get("applied_at"))
    stable_job_fields: list[tuple[str, str]] = []
    stable_keys = {"jobid", "positionid", "jobadid", "jobcode", "positioncode", "jobpostid", "applypositionid", "atspositionid"}

    def visit(value: object, prefix: str = "") -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                name = str(key)
                path = f"{prefix}.{name}" if prefix else name
                normalized = "".join(char.lower() for char in name if char.isalnum())
                parent = prefix.lower()
                nested_job_id = normalized == "id" and any(token in parent for token in ("job", "position", "jobpost"))
                if (normalized in stable_keys or nested_job_id) and isinstance(child, (str, int)) and not isinstance(child, bool):
                    text = str(child).strip()
                    if text:
                        stable_job_fields.append((path, text))
                visit(child, path)
        elif isinstance(value, list):
            for index, child in enumerate(value[:20]):
                visit(child, f"{prefix}.{index}" if prefix else str(index))

    visit(extra)
    stable_job_fields = sorted(set(stable_job_fields))
    if not title or not company or (not applied_at and not stable_job_fields):
        return None
    # Application time is the stronger discriminator when present and keeps
    # fingerprints compatible with records created before job IDs were retained.
    identity = json.dumps(
        {"company": company, "title": title, "applied_at": applied_at,
         "job_fields": stable_job_fields if not applied_at else []},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _upsert_row(connection: sqlite3.Connection, row: dict[str, Any]) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    existing = connection.execute("SELECT created_at FROM applications WHERE record_uuid=?", (row["record_uuid"],)).fetchone()
    created = existing[0] if existing else now
    jd = {key: row.get(key) for key in ("jd_source", "jd_description", "jd_responsibilities", "jd_requirements", "jd_bonus", "jd_location", "jd_project", "jd_data") if row.get(key) is not None}
    source_extra = _json_object(row.get("extra_data", {}))
    extracted_job_id, extracted_applied_at = _application_metadata(source_extra)
    extra = _minimal_application_extra(source_extra)
    job_id = _text(row.get("job_id"))
    applied_at = _text(row.get("applied_at"))
    if not job_id or job_id == "NONE":
        job_id = extracted_job_id
    if not applied_at or applied_at == "NONE":
        applied_at = extracted_applied_at
    company_uuid = str(row.get("company_uuid") or _company_identity(
        connection, str(row.get("company_key") or ""), str(row.get("company") or ""),
    )[0])
    source_system = str(row.get("source_system") or _source_system(extra, str(row.get("company_key") or "")))
    source_application_id = str(row.get("source_application_id") or extra.get("source_id") or "").strip()
    source_fingerprint = str(row.get("source_fingerprint") or extra.get("source_fingerprint") or "").strip()
    values = [
        row["record_uuid"], row["company_key"], row["company"], row["job_title"],
        row.get("application_status"), row.get("official_progress"), row.get("sync_status"), row.get("last_queried_at"),
        jd.get("jd_source"), jd.get("jd_description"), jd.get("jd_responsibilities"), jd.get("jd_requirements"),
        jd.get("jd_bonus"), jd.get("jd_location"), jd.get("jd_project"),
        json.dumps(jd.get("jd_data", {}), ensure_ascii=False, default=str),
        json.dumps(extra, ensure_ascii=False, default=str), created, now, job_id, applied_at,
        company_uuid, source_system, source_application_id or None, source_fingerprint or None,
        int(bool(row.get("is_archived", False))), row.get("archive_scope"), row.get("archived_at"), row.get("archive_reason"),
    ]
    connection.execute(
        """INSERT INTO applications (
            record_uuid,company_key,company,job_title,application_status,official_progress,sync_status,last_queried_at,
            jd_source,jd_description,jd_responsibilities,jd_requirements,jd_bonus,jd_location,jd_project,jd_data,
            extra_data,created_at,updated_at,job_id,applied_at,company_uuid,source_system,source_application_id,
            source_fingerprint,is_archived,archive_scope,archived_at,archive_reason
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(record_uuid) DO UPDATE SET company=excluded.company,company_uuid=excluded.company_uuid,
        job_title=excluded.job_title, application_status=COALESCE(excluded.application_status,applications.application_status),
        official_progress=COALESCE(excluded.official_progress,applications.official_progress),
        sync_status=COALESCE(excluded.sync_status,applications.sync_status),
        last_queried_at=COALESCE(excluded.last_queried_at,applications.last_queried_at),
        jd_source=COALESCE(excluded.jd_source,applications.jd_source),
        jd_description=COALESCE(excluded.jd_description,applications.jd_description),
        jd_responsibilities=COALESCE(excluded.jd_responsibilities,applications.jd_responsibilities),
        jd_requirements=COALESCE(excluded.jd_requirements,applications.jd_requirements),
        jd_bonus=COALESCE(excluded.jd_bonus,applications.jd_bonus), jd_location=COALESCE(excluded.jd_location,applications.jd_location),
        jd_project=COALESCE(excluded.jd_project,applications.jd_project),
        jd_data=CASE WHEN excluded.jd_data='{}' THEN applications.jd_data ELSE excluded.jd_data END,
        extra_data=CASE WHEN excluded.extra_data='{}' THEN applications.extra_data ELSE excluded.extra_data END,
        source_system=COALESCE(excluded.source_system,applications.source_system),
        source_application_id=COALESCE(excluded.source_application_id,applications.source_application_id),
        source_fingerprint=COALESCE(excluded.source_fingerprint,applications.source_fingerprint),
        job_id=CASE WHEN excluded.job_id='NONE' THEN applications.job_id ELSE excluded.job_id END,
        applied_at=CASE WHEN excluded.applied_at='NONE' THEN applications.applied_at ELSE excluded.applied_at END,
        updated_at=excluded.updated_at""", values,
    )


