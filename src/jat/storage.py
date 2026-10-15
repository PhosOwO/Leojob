from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from collections.abc import Iterator
from uuid import NAMESPACE_URL, uuid4, uuid5

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


APPLICATION_COLUMNS = [
    "公司", "岗位", "投递状态", "官网进度", "同步状态", "最近查询时间",
    "职位描述", "职责", "职位要求", "加分项", "工作地点", "招聘项目",
]


def connect_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(
        """CREATE TABLE IF NOT EXISTS applications (
            record_uuid TEXT PRIMARY KEY,
            company_key TEXT NOT NULL,
            company TEXT NOT NULL,
            job_title TEXT NOT NULL,
            application_status TEXT,
            official_progress TEXT,
            sync_status TEXT,
            last_queried_at TEXT,
            jd_source INTEGER CHECK (jd_source IN (0, 1, 3) OR jd_source IS NULL),
            jd_description TEXT,
            jd_responsibilities TEXT,
            jd_requirements TEXT,
            jd_bonus TEXT,
            jd_location TEXT,
            jd_project TEXT,
            jd_data TEXT NOT NULL DEFAULT '{}',
            extra_data TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            job_id TEXT NOT NULL DEFAULT 'NONE',
            applied_at TEXT NOT NULL DEFAULT 'NONE'
        )"""
    )
    _migrate_application_metadata_columns(connection)
    connection.execute("CREATE INDEX IF NOT EXISTS idx_applications_company_title ON applications(company_key, job_title)")
    connection.execute(
        """CREATE TABLE IF NOT EXISTS app_metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS user_capture_rules (
            rule_id TEXT NOT NULL, company_key TEXT NOT NULL, version INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('active','disabled')),
            rule_json TEXT NOT NULL, source_capture_uuid TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            PRIMARY KEY(rule_id, version)
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS capture_rule_proposals (
            proposal_id TEXT PRIMARY KEY, company_key TEXT NOT NULL, source_capture_uuid TEXT NOT NULL,
            capture_path TEXT NOT NULL, sessions_path TEXT NOT NULL, llm_config_path TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL CHECK(status IN ('queued','running','enabled','rejected','failed')),
            detail TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            UNIQUE(company_key, source_capture_uuid)
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS application_change_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )"""
    )
    connection.executescript(
        """CREATE TRIGGER IF NOT EXISTS applications_changed_insert
            AFTER INSERT ON applications BEGIN
                INSERT INTO application_change_events(created_at) VALUES(datetime('now'));
                DELETE FROM application_change_events WHERE id <= (SELECT MAX(id)-5000 FROM application_change_events);
            END;
        CREATE TRIGGER IF NOT EXISTS applications_changed_update
            AFTER UPDATE ON applications BEGIN
                INSERT INTO application_change_events(created_at) VALUES(datetime('now'));
                DELETE FROM application_change_events WHERE id <= (SELECT MAX(id)-5000 FROM application_change_events);
            END;
        CREATE TRIGGER IF NOT EXISTS applications_changed_delete
            AFTER DELETE ON applications BEGIN
                INSERT INTO application_change_events(created_at) VALUES(datetime('now'));
                DELETE FROM application_change_events WHERE id <= (SELECT MAX(id)-5000 FROM application_change_events);
            END;"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS archived_applications (
            record_uuid TEXT PRIMARY KEY,
            company_key TEXT NOT NULL,
            archived_at TEXT NOT NULL,
            reason TEXT NOT NULL,
            record_json TEXT NOT NULL
        )"""
    )
    connection.execute("CREATE TABLE IF NOT EXISTS job_catalog_application_links (job_id TEXT PRIMARY KEY, record_uuid TEXT NOT NULL REFERENCES applications(record_uuid) ON DELETE RESTRICT, linked_at TEXT NOT NULL)")
    connection.execute("""CREATE TABLE IF NOT EXISTS job_application_intents (
        intent_id TEXT PRIMARY KEY, job_id TEXT NOT NULL, company TEXT NOT NULL, job_title TEXT NOT NULL,
        status TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', tab_id INTEGER, created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL)""")
    connection.execute("DROP INDEX IF EXISTS idx_applications_one_current_per_company")
    # A company can have several simultaneous applications for the same title.
    # Keep the title index non-unique; identity is source_id when available.
    connection.execute("DROP INDEX IF EXISTS idx_applications_one_current_per_company_title")
    connection.commit()
    return connection


def _restore_consolidated_applications(connection: sqlite3.Connection) -> None:
    migrated = connection.execute("SELECT 1 FROM app_metadata WHERE key='restored_company_consolidated_applications'").fetchone()
    if migrated:
        return
    archived = connection.execute("SELECT record_json FROM archived_applications WHERE reason='duplicate_company_consolidation'").fetchall()
    for item in archived:
        try:
            row = json.loads(item[0])
            if not isinstance(row, dict):
                continue
            exists = connection.execute("SELECT 1 FROM applications WHERE record_uuid=? OR (company_key=? AND job_title=?)", (row.get("record_uuid"), row.get("company_key"), row.get("job_title"))).fetchone()
            if not exists:
                _upsert_row(connection, row)
        except (ValueError, TypeError):
            continue
    connection.execute("INSERT OR REPLACE INTO app_metadata(key,value) VALUES('restored_company_consolidated_applications','1')")


@contextmanager
def database_session(path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect_database(path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def list_applications(path: Path) -> list[dict[str, Any]]:
    with database_session(path) as connection:
        rows = connection.execute("SELECT * FROM applications ORDER BY rowid").fetchall()
    return [dict(row) for row in rows]


def archive_application(path: Path, record_uuid: str, *, reason: str = "user_deleted") -> None:
    with database_session(path) as connection:
        row = connection.execute("SELECT * FROM applications WHERE record_uuid=?", (record_uuid,)).fetchone()
        if row is None:
            raise ValueError("这条投递记录已不存在，请刷新后重试。")
        # The dashboard shows one latest row per company. Archive the whole
        # company group so deleting that row cannot reveal a previously hidden
        # older application as the new dashboard row.
        rows = connection.execute(
            "SELECT * FROM applications WHERE company_key=?",
            (row["company_key"],),
        ).fetchall()
        record_uuids = [str(item["record_uuid"]) for item in rows]
        for item in rows:
            _archive_row(connection, dict(item), reason=reason)
        connection.executemany(
            "DELETE FROM job_catalog_application_links WHERE record_uuid=?",
            [(item,) for item in record_uuids],
        )
        connection.executemany(
            "DELETE FROM applications WHERE record_uuid=?",
            [(item,) for item in record_uuids],
        )


def link_job_application(path: Path, job_id: str, company: str, title: str) -> str:
    from jat.company.identity import normalize_company_key
    company_key = normalize_company_key(company) or company.strip()
    with database_session(path) as connection:
        current = connection.execute("SELECT record_uuid FROM job_catalog_application_links WHERE job_id=?", (job_id,)).fetchone()
        if current:
            return str(current[0])
        matches = connection.execute("SELECT record_uuid FROM applications WHERE lower(job_title)=lower(?) AND (lower(company)=lower(?) OR lower(company_key)=lower(?))", (title, company, company_key)).fetchall()
        if len(matches) > 1:
            raise ValueError("找到多条同公司同岗位投递记录，请先在投递表处理冲突。")
        record_uuid = str(matches[0][0]) if matches else str(uuid4())
        if not matches:
            _upsert_row(connection, {"record_uuid": record_uuid, "company_key": company_key, "company": company, "job_title": title, "application_status": "已投", "official_progress": None, "sync_status": None, "last_queried_at": None, "extra_data": {}})
        connection.execute("INSERT INTO job_catalog_application_links VALUES(?,?,?)", (job_id, record_uuid, datetime.now().isoformat(timespec="seconds")))
        return record_uuid


def job_application_links(path: Path) -> dict[str, str]:
    with database_session(path) as connection:
        return {str(row[0]): str(row[1]) for row in connection.execute("SELECT job_id,record_uuid FROM job_catalog_application_links")}


def job_application_companies(path: Path) -> set[str]:
    with database_session(path) as connection:
        rows = connection.execute("SELECT DISTINCT company FROM applications WHERE company IS NOT NULL AND TRIM(company)<>''").fetchall()
    return {str(row[0]) for row in rows if str(row[0]).strip()}


def application_change_event_cursor(path: Path) -> int:
    connection = sqlite3.connect(path, timeout=30)
    try:
        row = connection.execute("SELECT COALESCE(MAX(id),0) FROM application_change_events").fetchone()
        return int(row[0])
    finally:
        connection.close()


def application_change_events_after(path: Path, cursor: int) -> list[int]:
    connection = sqlite3.connect(path, timeout=30)
    try:
        rows = connection.execute(
            "SELECT id FROM application_change_events WHERE id>? ORDER BY id LIMIT 100", (cursor,)
        ).fetchall()
        return [int(row[0]) for row in rows]
    finally:
        connection.close()


def job_intent_states(path: Path) -> dict[str, dict[str, str]]:
    with database_session(path) as connection:
        rows = connection.execute("SELECT job_id,status,detail FROM job_application_intents ORDER BY updated_at DESC").fetchall()
    states: dict[str, dict[str, str]] = {}
    for row in rows:
        states.setdefault(str(row["job_id"]), {"status": str(row["status"]), "detail": str(row["detail"])})
    return states


def create_job_application_intent(path: Path, job_id: str, company: str, title: str) -> dict[str, Any]:
    from uuid import uuid4
    if not all(value.strip() for value in (job_id, company, title)):
        raise ValueError("岗位机会信息不完整，无法开始跟踪。")
    now = datetime.now().isoformat(timespec="seconds")
    intent_id = str(uuid4())
    with database_session(path) as connection:
        existing = connection.execute("SELECT intent_id FROM job_application_intents WHERE job_id=? ORDER BY updated_at DESC, created_at DESC LIMIT 1", (job_id,)).fetchone()
        if existing:
            intent_id = str(existing[0])
            connection.execute("UPDATE job_application_intents SET company=?,job_title=?,status='待确认',detail='已重新打开官网，等待个人投递记录',tab_id=NULL,updated_at=? WHERE intent_id=?",
                               (company, title, now, intent_id))
            return {"intent_id": intent_id, "status": "待确认"}
        connection.execute("INSERT INTO job_application_intents VALUES(?,?,?,?,?,?,?,?,?)",
                           (intent_id, job_id, company, title, "待确认", "已打开官网，等待个人投递记录", None, now, now))
    return {"intent_id": intent_id, "status": "待确认"}


def update_job_application_intent(path: Path, intent_id: str, status: str, detail: str = "", tab_id: int | None = None) -> dict[str, str]:
    if status not in {"待确认", "已记录", "需要处理"}:
        raise ValueError("无效的投递意图状态")
    with database_session(path) as connection:
        intent = connection.execute("SELECT job_id,company,job_title FROM job_application_intents WHERE intent_id=?", (intent_id,)).fetchone()
        if intent is None:
            raise ValueError("投递意图不存在，请重新从岗位机会启动。")
        if status == "已记录":
            from jat.company import default_catalog, normalize_company_key
            company_label = str(intent["company"])
            company_key = default_catalog().resolve_company_key(company_label) or normalize_company_key(company_label) or company_label.strip()
            matches = connection.execute(
                "SELECT record_uuid,job_title FROM applications WHERE lower(company)=lower(?) OR lower(company_key)=lower(?)",
                (intent["company"], company_key),
            ).fetchall()
            if not matches:
                status = "需要处理"
                detail = "官网记录已写入数据库，但尚未找到该公司的投递记录；请在投递表核对。"
            else:
                # Prefer the intended job title when a company has several
                # applications. Keep ambiguous matches unlinked instead of
                # associating the intent with an arbitrary role.
                application = None
                if len(matches) == 1:
                    application = matches[0]
                else:
                    intended_title = _normalize_job_title(str(intent["job_title"] or ""))
                    title_matches = [row for row in matches
                                     if _normalize_job_title(str(row["job_title"] or "")) == intended_title]
                    if len(title_matches) == 1:
                        application = title_matches[0]

                detail = "已找到该公司的官网投递记录。"
                if application is not None:
                    existing = connection.execute("SELECT record_uuid FROM job_catalog_application_links WHERE job_id=?", (intent["job_id"],)).fetchone()
                    if existing is None or str(existing[0]) == str(application["record_uuid"]):
                        connection.execute(
                            "INSERT OR IGNORE INTO job_catalog_application_links VALUES(?,?,?)",
                            (intent["job_id"], str(application["record_uuid"]), datetime.now().isoformat(timespec="seconds")),
                        )
                else:
                    detail = "已找到该公司的官网投递记录，但岗位名称无法唯一匹配，未建立岗位关联。"
        cursor = connection.execute("UPDATE job_application_intents SET status=?,detail=?,tab_id=COALESCE(?,tab_id),updated_at=? WHERE intent_id=?",
                                    (status, detail[:300], tab_id, datetime.now().isoformat(timespec="seconds"), intent_id))
        if cursor.rowcount != 1:
            raise ValueError("投递意图不存在，请重新从岗位机会启动。")
    return {"status": status, "detail": detail[:300]}


def _normalize_job_title(value: str) -> str:
    return " ".join(value.casefold().split())


def load_user_capture_rules(path: Path, company_key: str) -> list[Any]:
    from jat.capture.rules import CaptureRule

    with database_session(path) as connection:
        rows = connection.execute(
            "SELECT rule_json FROM user_capture_rules WHERE company_key=? AND status='active' ORDER BY version DESC",
            (company_key,),
        ).fetchall()
    rules = []
    for row in rows:
        try:
            item = json.loads(row[0])
            rules.append(CaptureRule(**item))
        except (ValueError, TypeError):
            continue
    return rules


def save_user_capture_rule(path: Path, rule: Any, *, rule_id: str, source_capture_uuid: str) -> int:
    """Store a validated declarative rule locally, versioning rather than overwriting it."""
    now = datetime.now().isoformat(timespec="seconds")
    with database_session(path) as connection:
        row = connection.execute(
            "SELECT COALESCE(MAX(version),0) FROM user_capture_rules WHERE rule_id=?", (rule_id,)
        ).fetchone()
        version = int(row[0])
        existing = connection.execute(
            "SELECT version,rule_json FROM user_capture_rules WHERE rule_id=? AND status='active' ORDER BY version DESC LIMIT 1",
            (rule_id,),
        ).fetchone()
        rule_json = json.dumps({
            "company": rule.company, "method": rule.method, "url_contains": rule.url_contains,
            "items_path": rule.items_path, "job_title_path": rule.job_title_path,
            "status_path": rule.status_path, "id_path": rule.id_path,
            "applied_at_path": rule.applied_at_path, "job_title_paths": list(rule.job_title_paths),
            "status_paths": list(rule.status_paths), "id_paths": list(rule.id_paths),
            "applied_at_paths": list(rule.applied_at_paths), "status_map": rule.status_map or {},
            "kind": rule.kind, "source": "user",
        }, ensure_ascii=False)
        if existing and existing[1] == rule_json:
            return int(existing[0])
        if existing:
            connection.execute("UPDATE user_capture_rules SET status='disabled',updated_at=? WHERE rule_id=? AND status='active'",
                               (now, rule_id))
        version += 1
        connection.execute(
            "INSERT INTO user_capture_rules VALUES(?,?,?,?,?,?,?,?)",
            (rule_id, rule.company, version, "active", rule_json, source_capture_uuid, now, now),
        )
    return version


def enqueue_capture_rule_proposal(
    path: Path, *, proposal_id: str, company_key: str, source_capture_uuid: str,
    capture_path: Path, sessions_path: Path, llm_config_path: Path | None,
) -> str:
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with database_session(path) as connection:
        connection.execute(
            """INSERT OR IGNORE INTO capture_rule_proposals
            (proposal_id,company_key,source_capture_uuid,capture_path,sessions_path,llm_config_path,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,'queued',?,?)""",
            (proposal_id, company_key, source_capture_uuid, str(capture_path), str(sessions_path),
             str(llm_config_path or ""), now, now),
        )
        row = connection.execute(
            "SELECT proposal_id,status FROM capture_rule_proposals WHERE company_key=? AND source_capture_uuid=?",
            (company_key, source_capture_uuid),
        ).fetchone()
        if row is not None and row[1] == "failed":
            connection.execute(
                "UPDATE capture_rule_proposals SET status='queued',detail='',updated_at=? WHERE proposal_id=?",
                (now, row[0]),
            )
    return str(row[0])


def get_capture_rule_proposal(path: Path, proposal_id: str) -> dict[str, Any] | None:
    with database_session(path) as connection:
        row = connection.execute("SELECT * FROM capture_rule_proposals WHERE proposal_id=?", (proposal_id,)).fetchone()
    return dict(row) if row is not None else None


def pending_capture_rule_proposals(path: Path) -> list[dict[str, Any]]:
    with database_session(path) as connection:
        rows = connection.execute(
            "SELECT * FROM capture_rule_proposals WHERE status IN ('queued','running') ORDER BY created_at"
        ).fetchall()
    return [dict(row) for row in rows]


def update_capture_rule_proposal(path: Path, proposal_id: str, status: str, detail: str = "") -> None:
    if status not in {"queued", "running", "enabled", "rejected", "failed"}:
        raise ValueError("invalid capture rule proposal status")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with database_session(path) as connection:
        connection.execute(
            "UPDATE capture_rule_proposals SET status=?,detail=?,updated_at=? WHERE proposal_id=?",
            (status, detail[:500], now, proposal_id),
        )


def set_user_capture_rule_status(path: Path, rule_id: str, version: int, status: str) -> None:
    if status not in {"active", "disabled"}:
        raise ValueError("invalid user rule status")
    with database_session(path) as connection:
        if status == "active":
            connection.execute("UPDATE user_capture_rules SET status='disabled',updated_at=? WHERE rule_id=?",
                               (datetime.now().isoformat(timespec="seconds"), rule_id))
        connection.execute("UPDATE user_capture_rules SET status=?,updated_at=? WHERE rule_id=? AND version=?",
                           (status, datetime.now().isoformat(timespec="seconds"), rule_id, version))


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
    connection.execute(
        "INSERT OR IGNORE INTO archived_applications(record_uuid,company_key,archived_at,reason,record_json) VALUES(?,?,?,?,?)",
        (row["record_uuid"], row["company_key"], datetime.now().isoformat(timespec="seconds"), reason,
         json.dumps(row, ensure_ascii=False, default=str)),
    )


def export_workbook(path: Path, workbook_path: Path) -> None:
    from openpyxl import Workbook

    rows = list_applications(path)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "投递进度"
    sheet.append([*APPLICATION_COLUMNS, "__row_uuid", "__capture_uuid", "__company_key", "__capture_host"])
    for row in rows:
        extra = _json_object(row.get("extra_data"))
        sheet.append([
            row["company"], row["job_title"], row["application_status"], row["official_progress"],
            row["sync_status"], row["last_queried_at"], row["jd_description"], row["jd_responsibilities"],
            row["jd_requirements"], row["jd_bonus"], row["jd_location"], row["jd_project"],
            row["record_uuid"], extra.get("capture_uuid"), row["company_key"], extra.get("capture_host"),
        ])
    for index in range(len(APPLICATION_COLUMNS) + 1, len(APPLICATION_COLUMNS) + 5):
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
            existing = connection.execute(
                "SELECT * FROM applications WHERE company_key=? AND job_title=? ORDER BY updated_at DESC, rowid DESC LIMIT 1",
                (company_key, title),
            ).fetchone()
            if existing is None:
                record = {
                    "record_uuid": str(uuid4()), "company_key": company_key,
                    "company": _text(match.get("company_label")) or company_key, "job_title": title,
                    "application_status": None, "official_progress": None, "sync_status": None,
                    "last_queried_at": None, "extra_data": {},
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


def upsert_capture_applications(
    path: Path, applications: list[Any], *, company_label: str, capture_uuid: str, capture_host: str,
    captures_dir: Path | None = None,
) -> tuple[int, int]:
    applications = _latest_application_per_company_title(applications)
    now = datetime.now().replace(microsecond=0).isoformat(sep=" ")
    count = 0
    failures = 0
    with database_session(path) as connection:
        for app in applications:
            title = _text(getattr(app, "job_title", None))
            company_key = _text(getattr(app, "company", None))
            if not title or not company_key:
                continue
            connection.execute("SAVEPOINT jat_capture_record")
            row = None
            record_id = ""
            try:
                source_id = _text(getattr(app, "source_id", None))
                source_fingerprint = _capture_source_fingerprint(app)
                candidates = connection.execute(
                    "SELECT * FROM applications WHERE company_key=? ORDER BY updated_at DESC, rowid DESC", (company_key,)
                ).fetchall()
                by_source_id = [candidate for candidate in candidates
                                if source_id and _json_object(candidate["extra_data"]).get("source_id") == source_id]
                if len(by_source_id) > 1:
                    raise ValueError("官网申请 ID 对应多条本地记录，已跳过以避免重绑身份")
                if by_source_id:
                    row = by_source_id[0]
                else:
                    same_title = [candidate for candidate in candidates
                                  if candidate["job_title"].casefold() == title.casefold()
                                  and not _json_object(candidate["extra_data"]).get("source_id")]
                    if source_fingerprint:
                        by_fingerprint = [candidate for candidate in same_title
                                          if _json_object(candidate["extra_data"]).get("source_fingerprint") == source_fingerprint]
                        if len(by_fingerprint) > 1:
                            raise ValueError("本地投递指纹对应多条记录，已跳过以避免重绑身份")
                        if by_fingerprint:
                            row = by_fingerprint[0]
                        else:
                            legacy = [candidate for candidate in same_title
                                      if not _json_object(candidate["extra_data"]).get("source_fingerprint")]
                            if len(legacy) > 1:
                                raise ValueError("同公司同岗位存在多条旧记录且无法验证本地匹配指纹，已跳过")
                            row = legacy[0] if legacy else None
                    else:
                        legacy = [candidate for candidate in same_title
                                  if not _json_object(candidate["extra_data"]).get("source_fingerprint")]
                        if len(legacy) > 1:
                            raise ValueError("同公司同岗位存在多条记录且缺少稳定匹配字段，已跳过")
                        row = legacy[0] if legacy else None
                title_changed = bool(row and row["job_title"] != title)
                extra = _json_object(row["extra_data"]) if row else {}
                app_extra = getattr(app, "extra", {})
                if isinstance(app_extra, dict):
                    extra.update(app_extra)
                extra.update({"source_id": getattr(app, "source_id", None), "capture_uuid": capture_uuid, "capture_host": capture_host})
                if source_fingerprint:
                    extra["source_fingerprint"] = source_fingerprint
                record_id = row["record_uuid"] if row else str(uuid4())
                _upsert_row(connection, {
                    "record_uuid": record_id,
                    "company_key": company_key, "company": company_label or company_key, "job_title": title,
                    "application_status": _text(getattr(app, "raw_status", None)),
                    "official_progress": _text(getattr(app, "raw_status", None)),
                    "sync_status": None, "last_queried_at": None, "extra_data": extra,
                })
                if company_label:
                    connection.execute("UPDATE applications SET company=? WHERE company_key=?", (company_label, company_key))
                if title_changed:
                    connection.execute(
                        "UPDATE applications SET jd_source=NULL,jd_description=NULL,jd_responsibilities=NULL,jd_requirements=NULL,jd_bonus=NULL,jd_location=NULL,jd_project=NULL,jd_data='{}' WHERE record_uuid=?",
                        (record_id,),
                    )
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
    for app in applications:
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
        key = (company_key, f"id:{source_id}" if source_id else
               f"fingerprint:{source_fingerprint}" if source_fingerprint else
               f"title:{_text(getattr(app, 'job_title', None)).casefold()}")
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
    identity = json.dumps(
        {"company": company, "title": title, "applied_at": applied_at, "job_fields": stable_job_fields},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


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


def _upsert_row(connection: sqlite3.Connection, row: dict[str, Any]) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    existing = connection.execute("SELECT created_at FROM applications WHERE record_uuid=?", (row["record_uuid"],)).fetchone()
    created = existing[0] if existing else now
    jd = {key: row.get(key) for key in ("jd_source", "jd_description", "jd_responsibilities", "jd_requirements", "jd_bonus", "jd_location", "jd_project", "jd_data") if row.get(key) is not None}
    extra = _json_object(row.get("extra_data", {}))
    extracted_job_id, extracted_applied_at = _application_metadata(extra)
    job_id = _text(row.get("job_id"))
    applied_at = _text(row.get("applied_at"))
    if not job_id or job_id == "NONE":
        job_id = extracted_job_id
    if not applied_at or applied_at == "NONE":
        applied_at = extracted_applied_at
    values = [
        row["record_uuid"], row["company_key"], row["company"], row["job_title"],
        row.get("application_status"), row.get("official_progress"), row.get("sync_status"), row.get("last_queried_at"),
        jd.get("jd_source"), jd.get("jd_description"), jd.get("jd_responsibilities"), jd.get("jd_requirements"),
        jd.get("jd_bonus"), jd.get("jd_location"), jd.get("jd_project"),
        json.dumps(jd.get("jd_data", {}), ensure_ascii=False, default=str),
        json.dumps(extra, ensure_ascii=False, default=str), created, now, job_id, applied_at,
    ]
    connection.execute(
        """INSERT INTO applications (
            record_uuid,company_key,company,job_title,application_status,official_progress,sync_status,last_queried_at,
            jd_source,jd_description,jd_responsibilities,jd_requirements,jd_bonus,jd_location,jd_project,jd_data,
            extra_data,created_at,updated_at,job_id,applied_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(record_uuid) DO UPDATE SET company=excluded.company,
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
        job_id=CASE WHEN excluded.job_id='NONE' THEN applications.job_id ELSE excluded.job_id END,
        applied_at=CASE WHEN excluded.applied_at='NONE' THEN applications.applied_at ELSE excluded.applied_at END,
        updated_at=excluded.updated_at""", values,
    )


def _migrate_application_metadata_columns(connection: sqlite3.Connection) -> None:
    columns = {str(row[1]) for row in connection.execute("PRAGMA table_info(applications)")}
    if "job_id" not in columns:
        connection.execute("ALTER TABLE applications ADD COLUMN job_id TEXT NOT NULL DEFAULT 'NONE'")
    if "applied_at" not in columns:
        connection.execute("ALTER TABLE applications ADD COLUMN applied_at TEXT NOT NULL DEFAULT 'NONE'")

    rows = connection.execute(
        "SELECT record_uuid,extra_data,job_id,applied_at FROM applications WHERE job_id='NONE' OR applied_at='NONE'"
    ).fetchall()
    for row in rows:
        job_id, applied_at = _application_metadata(_json_object(row["extra_data"]))
        connection.execute(
            "UPDATE applications SET job_id=?,applied_at=? WHERE record_uuid=?",
            (job_id if row["job_id"] == "NONE" else row["job_id"],
             applied_at if row["applied_at"] == "NONE" else row["applied_at"], row["record_uuid"]),
        )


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
    except (ValueError, OverflowError, OSError):
        pass
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.replace(microsecond=0).isoformat(sep=" ")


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
                    row = connection.execute(
                        "SELECT * FROM applications WHERE company_key=? AND job_title=? ORDER BY rowid LIMIT 1",
                        (company_key, title),
                    ).fetchone()
                    if not row:
                        continue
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
