from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from collections.abc import Iterator
from uuid import NAMESPACE_URL, uuid4, uuid5

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from jat.capture.title_validation import is_valid_job_title


APPLICATION_COLUMNS = [
    "公司", "岗位", "投递状态", "官网进度", "同步状态", "最近查询时间",
    "职位描述", "职责", "职位要求", "加分项", "工作地点", "招聘项目",
]


# Bump this value when adding a new schema migration and add its upgrade path
# in _initialize_database. Existing databases have user_version=0.
_DATABASE_SCHEMA_VERSION = 1
_MARKER_BACKED_MIGRATION_KEYS = (
    "company_display_preferences_v1",
    "application_identity_registry_v1",
    "capture_extra_data_minimal_v1",
)


def _create_company_identity_schema(connection: sqlite3.Connection) -> None:
    connection.execute(
        """CREATE TABLE IF NOT EXISTS companies (
            company_uuid TEXT PRIMARY KEY,
            canonical_key TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            user_display_name TEXT,
            display_name_source TEXT NOT NULL DEFAULT 'capture',
            display_name_context_hash TEXT,
            is_archived INTEGER NOT NULL DEFAULT 0 CHECK(is_archived IN (0,1)),
            sync_status TEXT,
            last_queried_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )"""
    )
    company_columns = {str(row[1]) for row in connection.execute("PRAGMA table_info(companies)")}
    for name, definition in (
        ("sync_status", "TEXT"), ("last_queried_at", "TEXT"),
        ("user_display_name", "TEXT"),
        ("display_name_source", "TEXT NOT NULL DEFAULT 'capture'"),
        ("display_name_context_hash", "TEXT"),
    ):
        if name not in company_columns:
            connection.execute(f"ALTER TABLE companies ADD COLUMN {name} {definition}")
    connection.execute(
        """CREATE TABLE IF NOT EXISTS company_aliases (
            alias_type TEXT NOT NULL,
            normalized_alias TEXT NOT NULL,
            company_uuid TEXT NOT NULL REFERENCES companies(company_uuid),
            source TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('confirmed','pending','rejected')),
            created_at TEXT NOT NULL,
            PRIMARY KEY(alias_type,normalized_alias,company_uuid)
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS application_identity_registry (
            company_uuid TEXT NOT NULL REFERENCES companies(company_uuid),
            source_system TEXT NOT NULL,
            identity_kind TEXT NOT NULL CHECK(identity_kind IN ('source_id','fingerprint')),
            identity_value TEXT NOT NULL,
            record_uuid TEXT,
            record_location TEXT CHECK(record_location IN ('active','archive') OR record_location IS NULL),
            state TEXT NOT NULL CHECK(state IN ('active','archived','conflict')),
            conflict_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(company_uuid,source_system,identity_kind,identity_value)
        )"""
    )
    connection.execute("CREATE TABLE IF NOT EXISTS app_metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL)")


def _migrate_company_display_preferences(connection: sqlite3.Connection) -> None:
    """Preserve legacy human-edited names that predate explicit preference storage."""
    from jat.company import default_catalog, normalize_company_key

    catalog = default_catalog()
    for row in connection.execute(
        "SELECT company_uuid,user_display_name FROM companies WHERE user_display_name IS NOT NULL "
        "AND display_name_source='user'"
    ).fetchall():
        preference = normalize_company_key(str(row["user_display_name"] or ""))
        identities = {
            normalize_company_key(str(item[0] or ""))
            for item in connection.execute(
                "SELECT source_system FROM applications WHERE company_uuid=? "
                "UNION SELECT company_key FROM applications WHERE company_uuid=?",
                (row["company_uuid"], row["company_uuid"]),
            ).fetchall()
        }
        if preference and preference in identities:
            connection.execute(
                "UPDATE companies SET user_display_name=NULL,display_name_source='capture',"
                "display_name_context_hash=NULL WHERE company_uuid=?",
                (row["company_uuid"],),
            )
    if connection.execute("SELECT 1 FROM app_metadata WHERE key='company_display_preferences_v1'").fetchone():
        return
    for row in connection.execute(
        "SELECT company_uuid,canonical_key,display_name FROM companies WHERE user_display_name IS NULL"
    ).fetchall():
        label = str(row["display_name"] or "").strip()
        if not label:
            continue
        canonical = str(row["canonical_key"] or "")
        rule = catalog.companies_by_key.get(canonical)
        known_labels = {canonical}
        if rule:
            known_labels.update((rule.key, rule.label, *rule.aliases))
        known = normalize_company_key(label) in {
            normalize_company_key(value) for value in known_labels
        }
        if not known:
            app_keys = {
                normalize_company_key(str(item[0] or ""))
                for item in connection.execute(
                    "SELECT company_key FROM applications WHERE company_uuid=?", (row["company_uuid"],),
                ).fetchall()
            }
            known = normalize_company_key(label) in app_keys
        if not known:
            connection.execute(
                "UPDATE companies SET user_display_name=?,display_name_source='user' WHERE company_uuid=?",
                (label, row["company_uuid"]),
            )
    connection.execute("INSERT OR IGNORE INTO app_metadata(key,value) VALUES('company_display_preferences_v1','1')")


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


def connect_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        _initialize_database(connection)
    except Exception:
        connection.rollback()
        connection.close()
        raise
    return connection


def _initialize_database(connection: sqlite3.Connection) -> None:
    """Apply schema setup and legacy migrations once per database version."""
    version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if version > _DATABASE_SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema version {version} is newer than supported version "
            f"{_DATABASE_SCHEMA_VERSION}"
        )
    if version == _DATABASE_SCHEMA_VERSION:
        if _pending_marker_backed_migrations(connection):
            connection.execute("BEGIN IMMEDIATE")
            _apply_pending_marker_backed_migrations(connection)
            connection.commit()
        return

    # Acquire the write lock, then recheck the version so concurrent first
    # connections cannot both run the one-time data migrations.
    connection.execute("BEGIN IMMEDIATE")
    version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if version > _DATABASE_SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema version {version} is newer than supported version "
            f"{_DATABASE_SCHEMA_VERSION}"
        )
    if version < _DATABASE_SCHEMA_VERSION:
        _initialize_database_v1(connection)
        connection.execute(f"PRAGMA user_version = {_DATABASE_SCHEMA_VERSION}")
    else:
        _apply_pending_marker_backed_migrations(connection)
    connection.commit()


def _pending_marker_backed_migrations(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute(
        "SELECT key FROM app_metadata WHERE key IN (?, ?, ?)",
        _MARKER_BACKED_MIGRATION_KEYS,
    ).fetchall()
    present = {str(row[0]) for row in rows}
    return set(_MARKER_BACKED_MIGRATION_KEYS) - present


def _apply_pending_marker_backed_migrations(connection: sqlite3.Connection) -> None:
    """Run only marker-backed data migrations whose completion marker is absent."""
    pending = _pending_marker_backed_migrations(connection)
    if "company_display_preferences_v1" in pending:
        _migrate_company_display_preferences(connection)
    if "application_identity_registry_v1" in pending:
        _migrate_application_identity(connection)
    if "capture_extra_data_minimal_v1" in pending:
        _migrate_capture_extra_data_v1(connection)


def _initialize_database_v1(connection: sqlite3.Connection) -> None:
    """Create the current schema and migrate databases without a schema version."""
    _create_company_identity_schema(connection)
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
            applied_at TEXT NOT NULL DEFAULT 'NONE',
            company_uuid TEXT REFERENCES companies(company_uuid),
            source_system TEXT,
            source_application_id TEXT,
            source_fingerprint TEXT,
            is_archived INTEGER NOT NULL DEFAULT 0 CHECK(is_archived IN (0,1)),
            archive_scope TEXT,
            archived_at TEXT,
            archive_reason TEXT
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS resume_fill_profiles (
            profile_id TEXT PRIMARY KEY,
            source_resume_id TEXT NOT NULL UNIQUE,
            profile_json TEXT NOT NULL,
            confirmed_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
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
    _migrate_company_display_preferences(connection)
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
            status TEXT NOT NULL CHECK(status IN ('queued','running','parsed','enabled','rejected','failed')),
            detail TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            UNIQUE(company_key, source_capture_uuid)
        )"""
    )
    _migrate_capture_rule_proposal_status(connection)
    connection.execute(
        """CREATE TABLE IF NOT EXISTS application_change_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )"""
    )
    connection.execute(
        """CREATE TRIGGER IF NOT EXISTS applications_changed_insert
            AFTER INSERT ON applications BEGIN
                INSERT INTO application_change_events(created_at) VALUES(datetime('now'));
                DELETE FROM application_change_events WHERE id <= (SELECT MAX(id)-5000 FROM application_change_events);
            END"""
    )
    connection.execute(
        """CREATE TRIGGER IF NOT EXISTS applications_changed_update
            AFTER UPDATE ON applications BEGIN
                INSERT INTO application_change_events(created_at) VALUES(datetime('now'));
                DELETE FROM application_change_events WHERE id <= (SELECT MAX(id)-5000 FROM application_change_events);
            END"""
    )
    connection.execute(
        """CREATE TRIGGER IF NOT EXISTS applications_changed_delete
            AFTER DELETE ON applications BEGIN
                INSERT INTO application_change_events(created_at) VALUES(datetime('now'));
                DELETE FROM application_change_events WHERE id <= (SELECT MAX(id)-5000 FROM application_change_events);
            END"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS archived_applications (
            record_uuid TEXT PRIMARY KEY,
            company_key TEXT NOT NULL,
            archived_at TEXT NOT NULL,
            reason TEXT NOT NULL,
            record_json TEXT NOT NULL,
            company_uuid TEXT REFERENCES companies(company_uuid),
            source_system TEXT,
            source_application_id TEXT,
            source_fingerprint TEXT
        )"""
    )
    _migrate_application_identity(connection)
    _migrate_capture_extra_data_v1(connection)
    connection.execute("CREATE INDEX IF NOT EXISTS idx_applications_company_uuid ON applications(company_uuid)")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_archived_company_uuid ON archived_applications(company_uuid)")
    connection.execute("CREATE TABLE IF NOT EXISTS job_catalog_application_links (job_id TEXT PRIMARY KEY, record_uuid TEXT NOT NULL REFERENCES applications(record_uuid) ON DELETE RESTRICT, linked_at TEXT NOT NULL)")
    connection.execute("""CREATE TABLE IF NOT EXISTS job_application_intents (
        intent_id TEXT PRIMARY KEY, job_id TEXT NOT NULL, company TEXT NOT NULL, job_title TEXT NOT NULL,
        status TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', tab_id INTEGER, created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL)""")
    connection.execute("DROP INDEX IF EXISTS idx_applications_one_current_per_company")
    # A company can have several simultaneous applications for the same title.
    # Keep the title index non-unique; identity is source_id when available.
    connection.execute("DROP INDEX IF EXISTS idx_applications_one_current_per_company_title")


def _migrate_application_identity(connection: sqlite3.Connection) -> None:
    app_columns = {str(row[1]) for row in connection.execute("PRAGMA table_info(applications)")}
    for name, definition in (
        ("company_uuid", "TEXT REFERENCES companies(company_uuid)"),
        ("source_system", "TEXT"),
        ("source_application_id", "TEXT"),
        ("source_fingerprint", "TEXT"),
        ("is_archived", "INTEGER NOT NULL DEFAULT 0 CHECK(is_archived IN (0,1))"),
        ("archive_scope", "TEXT"),
        ("archived_at", "TEXT"),
        ("archive_reason", "TEXT"),
    ):
        if name not in app_columns:
            connection.execute(f"ALTER TABLE applications ADD COLUMN {name} {definition}")

    archived_columns = {str(row[1]) for row in connection.execute("PRAGMA table_info(archived_applications)")}
    for name, definition in (
        ("company_uuid", "TEXT REFERENCES companies(company_uuid)"),
        ("source_system", "TEXT"),
        ("source_application_id", "TEXT"),
        ("source_fingerprint", "TEXT"),
    ):
        if name not in archived_columns:
            connection.execute(f"ALTER TABLE archived_applications ADD COLUMN {name} {definition}")

    migrated = connection.execute(
        "SELECT 1 FROM app_metadata WHERE key='application_identity_registry_v1'"
    ).fetchone()
    if migrated:
        return

    # Backfill durable company identities and normalized capture identity fields.
    for row in connection.execute("SELECT * FROM applications").fetchall():
        extra = _json_object(row["extra_data"])
        company_uuid, _ = _company_identity(connection, str(row["company_key"]), str(row["company"] or ""))
        system = _source_system(extra, str(row["company_key"]))
        source_id = _text(extra.get("source_id"))
        fingerprint = _text(extra.get("source_fingerprint"))
        connection.execute(
            "UPDATE applications SET company_uuid=COALESCE(company_uuid,?),source_system=COALESCE(source_system,?),"
            "source_application_id=COALESCE(source_application_id,?),source_fingerprint=COALESCE(source_fingerprint,?) "
            "WHERE record_uuid=? AND (company_uuid IS NULL OR source_system IS NULL "
            "OR (source_application_id IS NULL AND ? IS NOT NULL) "
            "OR (source_fingerprint IS NULL AND ? IS NOT NULL))",
            (company_uuid, system, source_id or None, fingerprint or None, row["record_uuid"],
             source_id or None, fingerprint or None),
        )


    for row in connection.execute("SELECT * FROM archived_applications").fetchall():
        try:
            record = json.loads(row["record_json"] or "{}")
        except (TypeError, ValueError):
            record = {}
        extra = _json_object(record.get("extra_data")) if isinstance(record, dict) else {}
        label = str(record.get("company") or row["company_key"]) if isinstance(record, dict) else str(row["company_key"])
        company_uuid, _ = _company_identity(connection, str(row["company_key"]), label)
        system = _source_system(extra, str(row["company_key"]))
        source_id = _text(extra.get("source_id"))
        fingerprint = _text(extra.get("source_fingerprint"))
        connection.execute(
            "UPDATE archived_applications SET company_uuid=COALESCE(company_uuid,?),source_system=COALESCE(source_system,?),"
            "source_application_id=COALESCE(source_application_id,?),source_fingerprint=COALESCE(source_fingerprint,?) "
            "WHERE record_uuid=? AND (company_uuid IS NULL OR source_system IS NULL "
            "OR (source_application_id IS NULL AND ? IS NOT NULL) "
            "OR (source_fingerprint IS NULL AND ? IS NOT NULL))",
            (company_uuid, system, source_id or None, fingerprint or None, row["record_uuid"],
             source_id or None, fingerprint or None),
        )
    claims: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for row in connection.execute("SELECT * FROM applications").fetchall():
        for kind, value in (("source_id", row["source_application_id"]), ("fingerprint", row["source_fingerprint"])):
            if value:
                key = (str(row["company_uuid"]), str(row["source_system"]), kind, str(value))
                claims.setdefault(key, []).append({"record_uuid": str(row["record_uuid"]), "location": "active",
                                                   "archived": bool(row["is_archived"]),
                                                   "updated_at": str(row["updated_at"] or "")})
    for row in connection.execute("SELECT * FROM archived_applications").fetchall():
        for kind, value in (("source_id", row["source_application_id"]), ("fingerprint", row["source_fingerprint"])):
            if value:
                key = (str(row["company_uuid"]), str(row["source_system"]), kind, str(value))
                claims.setdefault(key, []).append({"record_uuid": str(row["record_uuid"]), "location": "archive",
                                                   "archived": True,
                                                   "updated_at": str(row["archived_at"] or "")})

    now = datetime.now().isoformat(timespec="seconds")
    for key, entries in claims.items():
        company_uuid, system, kind, value = key
        archive_entries = [entry for entry in entries if entry["archived"] or entry["location"] == "archive"]
        active_entries = [entry for entry in entries if not entry["archived"] and entry["location"] == "active"]
        if archive_entries:
            canonical = max(archive_entries, key=lambda entry: entry["updated_at"])
            state = "archived"
            for entry in active_entries:
                active = connection.execute("SELECT * FROM applications WHERE record_uuid=?", (entry["record_uuid"],)).fetchone()
                if active is None:
                    continue
                _archive_row(connection, dict(active), reason="source_identity_archived")
                connection.execute(
                    "UPDATE applications SET is_archived=1,archive_scope='identity',archived_at=?,archive_reason='source_identity_archived' WHERE record_uuid=?",
                    (now, entry["record_uuid"]),
                )
            location = canonical["location"]
        elif len(active_entries) > 1:
            canonical = None
            state = "conflict"
            location = None
        elif active_entries:
            canonical = active_entries[0]
            state = "active"
            location = "active"
        else:
            continue
        connection.execute(
            "INSERT OR REPLACE INTO application_identity_registry "
            "(company_uuid,source_system,identity_kind,identity_value,record_uuid,record_location,state,conflict_count,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (company_uuid, system, kind, value, canonical["record_uuid"] if canonical else None, location,
             state, max(len(entries) - 1, 0), now),
        )
    connection.execute(
        "INSERT OR REPLACE INTO app_metadata(key,value) VALUES('application_identity_registry_v1','1')"
    )


def _migrate_capture_rule_proposal_status(connection: sqlite3.Connection) -> None:
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='capture_rule_proposals'"
    ).fetchone()
    if not row or "'parsed'" in str(row[0] or ""):
        return
    connection.execute("ALTER TABLE capture_rule_proposals RENAME TO capture_rule_proposals_legacy")
    connection.execute(
        """CREATE TABLE capture_rule_proposals (
            proposal_id TEXT PRIMARY KEY, company_key TEXT NOT NULL, source_capture_uuid TEXT NOT NULL,
            capture_path TEXT NOT NULL, sessions_path TEXT NOT NULL, llm_config_path TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL CHECK(status IN ('queued','running','parsed','enabled','rejected','failed')),
            detail TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            UNIQUE(company_key, source_capture_uuid)
        )"""
    )
    connection.execute("INSERT INTO capture_rule_proposals SELECT * FROM capture_rule_proposals_legacy")
    connection.execute("DROP TABLE capture_rule_proposals_legacy")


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


def save_resume_fill_profile(path: Path, source_resume_id: str, profile: dict[str, Any]) -> dict[str, Any]:
    source_resume_id = str(source_resume_id or "").strip()
    if not source_resume_id or len(source_resume_id) > 120:
        raise ValueError("简历标识无效。")
    serialized = json.dumps(profile, ensure_ascii=False, separators=(",", ":"))
    if len(serialized) > 1_000_000:
        raise ValueError("简历资料过大。")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with database_session(path) as connection:
        connection.execute(
            """INSERT INTO resume_fill_profiles(profile_id,source_resume_id,profile_json,confirmed_at,updated_at)
               VALUES(?,?,?,?,?) ON CONFLICT(source_resume_id) DO UPDATE SET
               profile_json=excluded.profile_json,confirmed_at=excluded.confirmed_at,updated_at=excluded.updated_at""",
            (source_resume_id, source_resume_id, serialized, now, now),
        )
        connection.execute(
            "INSERT INTO app_metadata(key,value) VALUES('active_resume_fill_profile_id',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (source_resume_id,),
        )
    return {
        "profile_id": source_resume_id,
        "source_resume_id": source_resume_id,
        "profile": profile,
        "confirmed_at": now,
        "updated_at": now,
        "confirmed": True,
    }


def migrate_legacy_internships(profile: dict[str, Any]) -> bool:
    """Move explicitly marked internships and merge records duplicated across legacy/current paths."""
    legacy = profile.get("experience")

    def explicitly_internship(row: object) -> bool:
        if not isinstance(row, dict):
            return False
        marker = str(row.get("work_type") or "").strip().casefold()
        if any(negation in marker for negation in ("非实习", "非 internship", "not intern", "non-intern")):
            return False
        return "实习" in marker or "intern" in marker

    moved = [row for row in legacy if explicitly_internship(row)] if isinstance(legacy, list) else []
    current = profile.get("internships")
    if current is not None and not isinstance(current, list):
        return False
    existing = current if isinstance(current, list) else []

    def normalized(item: object) -> str:
        return re.sub(r"\s+", " ", str(item or "")).strip().casefold()

    def record_summary(row: dict[str, Any]) -> str:
        return normalized(row.get("achievements") or row.get("summary"))

    def is_same_record(left: object, right: object) -> bool:
        if not isinstance(left, dict) or not isinstance(right, dict):
            return False
        company = normalized(left.get("company"))
        if not company or company != normalized(right.get("company")):
            return False
        left_role = normalized(left.get("role") or left.get("title"))
        right_role = normalized(right.get("role") or right.get("title"))
        left_summary = record_summary(left)
        right_summary = record_summary(right)
        if left_summary and left_summary == right_summary:
            return not left_role or not right_role or left_role == right_role
        left_time = normalized(left.get("time_range")) or "|".join(
            normalized(left.get(key)) for key in ("start_date", "end_date")
        )
        right_time = normalized(right.get("time_range")) or "|".join(
            normalized(right.get(key)) for key in ("start_date", "end_date")
        )
        return bool(left_role and left_role == right_role and left_time and left_time == right_time)

    merged: list[object] = []
    changed = False
    for row in [*existing, *moved]:
        duplicate = next((item for item in merged if is_same_record(item, row)), None)
        if duplicate is None:
            merged.append(row)
            continue
        changed = True
        if isinstance(duplicate, dict) and isinstance(row, dict):
            for key, item in row.items():
                if not str(duplicate.get(key) or "").strip() and str(item or "").strip():
                    duplicate[key] = item

    if merged != existing or moved:
        profile["internships"] = merged
    if moved and isinstance(legacy, list):
        profile["experience"] = [row for row in legacy if not explicitly_internship(row)]
        changed = True
    return changed


def get_resume_fill_profile(path: Path, source_resume_id: str) -> dict[str, Any] | None:
    with database_session(path) as connection:
        row = connection.execute(
            "SELECT profile_id,source_resume_id,profile_json,confirmed_at,updated_at "
            "FROM resume_fill_profiles WHERE source_resume_id=?",
            (str(source_resume_id or "").strip(),),
        ).fetchone()
    if not row:
        return None
    try:
        profile = json.loads(str(row["profile_json"]))
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(profile, dict):
        return None
    return {
        "profile_id": str(row["profile_id"]),
        "source_resume_id": str(row["source_resume_id"]),
        "profile": profile,
        "confirmed_at": str(row["confirmed_at"]),
        "updated_at": str(row["updated_at"]),
        "confirmed": True,
    }


def get_active_resume_fill_profile(path: Path) -> dict[str, Any] | None:
    with database_session(path) as connection:
        active = connection.execute(
            "SELECT value FROM app_metadata WHERE key='active_resume_fill_profile_id'"
        ).fetchone()
        if not active:
            return None
        row = connection.execute(
            "SELECT profile_id,source_resume_id,profile_json,confirmed_at,updated_at "
            "FROM resume_fill_profiles WHERE profile_id=?",
            (str(active["value"]),),
        ).fetchone()
    if not row:
        return None
    try:
        profile = json.loads(str(row["profile_json"]))
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(profile, dict):
        return None
    return {
        "profile_id": str(row["profile_id"]),
        "source_resume_id": str(row["source_resume_id"]),
        "profile": profile,
        "confirmed_at": str(row["confirmed_at"]),
        "updated_at": str(row["updated_at"]),
        "confirmed": True,
    }


def collect_resume_fill_fields(path: Path, *, source_host: str, fields: list[dict[str, Any]]) -> dict[str, Any]:
    """Append reviewed page fields to the active local resume profile without replacing populated values."""
    normalized_host = str(source_host or "").strip().lower().rstrip(".")[:253]
    try:
        ipaddress.ip_address(normalized_host.strip("[]"))
        valid_host = True
    except ValueError:
        labels = normalized_host.split(".")
        valid_host = bool(normalized_host) and all(
            len(label) <= 63 and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
            for label in labels
        )
    if not valid_host:
        raise ValueError("来源网站无效。")
    if not isinstance(fields, list) or not fields or len(fields) > 200:
        raise ValueError("待保存字段数量无效。")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    allowed_modules = {"basic", "job_intent", "education", "experience", "internships", "projects",
                       "campus_experience", "language_skills", "computer_skills", "certificates", "family_members",
                       "awards", "publications", "patents", "portfolio", "competitions", "skills",
                       "self_evaluation", "hobbies", "other"}
    record_modules = {"education", "experience", "internships", "projects", "campus_experience",
                      "language_skills", "computer_skills", "certificates", "family_members", "awards",
                      "publications", "patents", "portfolio", "competitions", "skills"}
    saved = skipped = 0
    results: list[dict[str, Any]] = []
    with database_session(path) as connection:
        # Serialize read/merge/write so concurrent helper requests cannot both
        # base a whole-profile update on the same stale JSON snapshot.
        connection.execute("BEGIN IMMEDIATE")
        active = connection.execute(
            "SELECT value FROM app_metadata WHERE key='active_resume_fill_profile_id'"
        ).fetchone()
        if not active:
            raise ValueError("Dashboard 尚未保存简历资料。")
        row = connection.execute(
            "SELECT profile_id,source_resume_id,profile_json,confirmed_at,updated_at "
            "FROM resume_fill_profiles WHERE profile_id=?", (str(active["value"]),)
        ).fetchone()
        if not row:
            raise ValueError("当前简历资料不存在，请在 Dashboard 重新确认资料。")
        try:
            profile = json.loads(str(row["profile_json"]))
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("当前简历资料无法读取。") from exc
        if not isinstance(profile, dict):
            raise ValueError("当前简历资料格式无效。")
        extra = profile.setdefault("application_extra", {})
        if not isinstance(extra, dict):
            extra = {}
            profile["application_extra"] = extra
        custom = extra.setdefault("custom_fields", {})
        if not isinstance(custom, dict):
            custom = {}
            extra["custom_fields"] = custom
        existing: dict[str, str] = {}
        for field_id, field in custom.items():
            if not isinstance(field, dict):
                continue
            signature = _collected_field_signature(field.get("label"), field.get("module"), field.get("scope"), field.get("record_index"), field.get("source_section"))
            if signature:
                existing[signature] = str(field_id)
            legacy_signature = _collected_field_signature(
                field.get("label"), field.get("module"), field.get("scope"), field.get("record_index"), "",
            )
            # Older records used a sectionless signature. Recognize that form
            # only when the stored ID proves it was generated by that scheme.
            if legacy_signature and str(field_id) == hashlib.sha256(legacy_signature.encode("utf-8")).hexdigest()[:24]:
                existing[legacy_signature] = str(field_id)
        for index, item in enumerate(fields):
            if not isinstance(item, dict):
                results.append({"index": index, "status": "error", "reason": "字段格式无效"})
                continue
            if not isinstance(item.get("label"), str) or not isinstance(item.get("value"), str):
                results.append({"index": index, "status": "error", "reason": "字段名称或值格式无效"})
                continue
            label = item["label"].strip()[:100]
            value = item["value"].strip()[:5000]
            raw_section = item.get("section", item.get("source_section", ""))
            if raw_section is not None and not isinstance(raw_section, str):
                results.append({"index": index, "status": "error", "reason": "来源区块格式无效"})
                continue
            source_section = str(raw_section or "").strip()[:100]
            frame_host = str(item.get("frameHost") or item.get("frame_host") or "").strip().lower()[:253]
            if frame_host and not re.fullmatch(r"[a-z0-9.-]+", frame_host):
                results.append({"index": index, "status": "error", "reason": "来源页面标识无效"})
                continue
            module = str(item.get("module") or "other").strip().lower()
            if module not in allowed_modules:
                results.append({"index": index, "status": "error", "reason": "资料模块不受支持"})
                continue
            requested_scope = item.get("scope")
            if requested_scope not in (None, "", "module", "record"):
                results.append({"index": index, "status": "error", "reason": "字段范围无效"})
                continue
            scope = "record" if requested_scope == "record" or (requested_scope in (None, "") and module in record_modules) else "module"
            raw_index = item.get("recordIndex", item.get("record_index", 0))
            if isinstance(raw_index, bool):
                results.append({"index": index, "status": "error", "reason": "记录序号无效"})
                continue
            try:
                record_index = int(raw_index) if scope == "record" else 0
            except (TypeError, ValueError):
                results.append({"index": index, "status": "error", "reason": "记录序号无效"})
                continue
            if scope == "record" and (record_index < 0 or record_index > 29):
                results.append({"index": index, "status": "error", "reason": "记录序号超出范围"})
                continue
            if not label or not value:
                skipped += 1
                results.append({"index": index, "status": "skipped", "reason": "字段名称或值为空"})
                continue
            signature = _collected_field_signature(label, module, scope, record_index, source_section)
            legacy_signature = _collected_field_signature(label, module, scope, record_index, "")
            # Preserve legacy matching for sectionless inputs only. A sectioned
            # input must not collapse into an older sectionless field because
            # that row could belong to a different page section.
            field_id = existing.get(signature)
            if not field_id and not source_section:
                field_id = existing.get(legacy_signature)
            if field_id:
                current = custom.get(field_id)
                if isinstance(current, dict) and not str(current.get("value") or "").strip():
                    current.update({"label": label, "value": value, "module": module, "scope": scope,
                                    "record_index": record_index, "source_host": normalized_host, "source_section": source_section,
                                    "collected_at": now})
                    if frame_host:
                        current["source_frame_host"] = frame_host
                    saved += 1
                    results.append({"index": index, "status": "saved", "reason": "补全了已有空字段", "field_id": field_id})
                else:
                    skipped += 1
                    results.append({"index": index, "status": "skipped", "reason": "相同字段已有资料", "field_id": field_id})
                continue
            if len(custom) >= 80:
                skipped += 1
                results.append({"index": index, "status": "skipped", "reason": "自定义资料数量已达上限"})
                continue
            field_id = hashlib.sha256(signature.encode("utf-8")).hexdigest()[:24]
            custom[field_id] = {"label": label, "value": value, "module": module, "scope": scope,
                                "record_index": record_index, "values": {},
                                "source_host": normalized_host, "source_section": source_section, "collected_at": now}
            if frame_host:
                custom[field_id]["source_frame_host"] = frame_host
            existing[signature] = field_id
            saved += 1
            results.append({"index": index, "status": "saved", "reason": "已新增资料", "field_id": field_id})
        if saved:
            serialized = json.dumps(profile, ensure_ascii=False, separators=(",", ":"))
            if len(serialized) > 1_000_000:
                for result in results:
                    if result["status"] == "saved":
                        result["status"] = "error"
                        result["reason"] = "资料总量超限，本次未保存"
                        result.pop("field_id", None)
                saved = 0
            else:
                connection.execute(
                    "UPDATE resume_fill_profiles SET profile_json=?,confirmed_at=?,updated_at=? WHERE profile_id=?",
                    (serialized, now, now, str(row["profile_id"])),
                )
    return {"saved": saved, "skipped": skipped, "results": results, "profile": get_active_resume_fill_profile(path)}


def _collected_field_signature(label: object, module: object, scope: object, record_index: object, source_section: object = "") -> str:
    normalized_label = re.sub(r"[\s\u3000：:()（）]+", "", str(label or "")).casefold()
    if not normalized_label:
        return ""
    normalized_module = str(module or "other").strip().lower()
    normalized_scope = "record" if scope == "record" else "module"
    try:
        index = max(0, int(record_index or 0)) if normalized_scope == "record" else 0
    except (TypeError, ValueError):
        index = 0
    base = f"{normalized_module}|{normalized_scope}|{index}|{normalized_label}"
    normalized_section = unicodedata.normalize("NFKC", str(source_section or "")).casefold()
    normalized_section = re.sub(r"[\W_]+", "", normalized_section, flags=re.UNICODE)
    return f"{base}|section:{normalized_section}" if normalized_section else base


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


def link_job_application(path: Path, job_id: str, company: str, title: str) -> str:
    from jat.company.identity import normalize_company_key
    company_key = normalize_company_key(company) or company.strip()
    with database_session(path) as connection:
        current = connection.execute("SELECT record_uuid FROM job_catalog_application_links WHERE job_id=?", (job_id,)).fetchone()
        if current:
            return str(current[0])
        company_uuid, _ = _company_identity(connection, company_key, company)
        matches = connection.execute(
            "SELECT record_uuid FROM applications WHERE company_uuid=? AND is_archived=0 AND lower(job_title)=lower(?)",
            (company_uuid, title),
        ).fetchall()
        if not matches:
            matches = connection.execute(
                "SELECT record_uuid FROM applications WHERE is_archived=0 AND lower(company)=lower(?) AND lower(job_title)=lower(?)",
                (company, title),
            ).fetchall()
        if len(matches) > 1:
            raise ValueError("找到多条同公司同岗位投递记录，请先在投递表处理冲突。")
        record_uuid = str(matches[0][0]) if matches else str(uuid4())
        if not matches:
            _upsert_row(connection, {"record_uuid": record_uuid, "company_key": company_key, "company": company, "job_title": title, "application_status": "已投", "official_progress": None, "sync_status": None, "last_queried_at": None, "extra_data": {}, "company_uuid": company_uuid})
        connection.execute("INSERT INTO job_catalog_application_links VALUES(?,?,?)", (job_id, record_uuid, datetime.now().isoformat(timespec="seconds")))
        return record_uuid


def job_application_links(path: Path) -> dict[str, str]:
    with database_session(path) as connection:
        return {str(row[0]): str(row[1]) for row in connection.execute(
            "SELECT l.job_id,l.record_uuid FROM job_catalog_application_links l "
            "JOIN applications a ON a.record_uuid=l.record_uuid LEFT JOIN companies c ON c.company_uuid=a.company_uuid "
            "WHERE a.is_archived=0 AND COALESCE(c.is_archived,0)=0"
        )}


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
        rows = connection.execute("SELECT job_id,intent_id,status,detail FROM job_application_intents ORDER BY updated_at DESC").fetchall()
    states: dict[str, dict[str, str]] = {}
    for row in rows:
        states.setdefault(str(row["job_id"]), {"intent_id": str(row["intent_id"]), "status": str(row["status"]), "detail": str(row["detail"])})
    return states


def create_job_application_intent(path: Path, job_id: str, company: str, title: str = "") -> dict[str, Any]:
    from uuid import uuid4
    if not all(value.strip() for value in (job_id, company)):
        raise ValueError("岗位机会信息不完整，无法开始跟踪。")
    now = datetime.now().isoformat(timespec="seconds")
    intent_id = str(uuid4())
    with database_session(path) as connection:
        existing = connection.execute("SELECT intent_id FROM job_application_intents WHERE job_id=? ORDER BY updated_at DESC, created_at DESC LIMIT 1", (job_id,)).fetchone()
        if existing:
            intent_id = str(existing[0])
            connection.execute("UPDATE job_application_intents SET company=?,job_title=?,status='待确认',detail='已重新打开官网，等待个人投递记录',tab_id=NULL,updated_at=? WHERE intent_id=?",
                               (company, title.strip(), now, intent_id))
            return {"intent_id": intent_id, "status": "待确认"}
        connection.execute("INSERT INTO job_application_intents VALUES(?,?,?,?,?,?,?,?,?)",
                           (intent_id, job_id, company, title.strip(), "待确认", "已打开官网，等待个人投递记录", None, now, now))
    return {"intent_id": intent_id, "status": "待确认"}


def update_job_application_intent(path: Path, intent_id: str, status: str, detail: str = "", tab_id: int | None = None) -> dict[str, str]:
    if status not in {"待确认", "已记录", "需要处理"}:
        raise ValueError("无效的投递意图状态")
    with database_session(path) as connection:
        intent = connection.execute("SELECT company FROM job_application_intents WHERE intent_id=?", (intent_id,)).fetchone()
        if intent is None:
            raise ValueError("投递意图不存在，请重新从岗位机会启动。")
        if status == "已记录":
            # A job opportunity tracks the company-level capture attempt only.
            # Captured application roles are not linked back to an opportunity.
            detail = "官网投递记录已捕获并保存。"
        cursor = connection.execute("UPDATE job_application_intents SET status=?,detail=?,tab_id=COALESCE(?,tab_id),updated_at=? WHERE intent_id=?",
                                    (status, detail[:300], tab_id, datetime.now().isoformat(timespec="seconds"), intent_id))
        if cursor.rowcount != 1:
            raise ValueError("投递意图不存在，请重新从岗位机会启动。")
    return {"status": status, "detail": detail[:300]}


def agent_application_intent_snapshot(path: Path, intent_id: str) -> dict[str, str]:
    """Return only the fields needed to present a local Agent status change."""
    if not isinstance(intent_id, str) or not intent_id.strip() or len(intent_id) > 80:
        raise ValueError("投递跟踪记录无效。")
    with database_session(path) as connection:
        row = connection.execute(
            "SELECT intent_id,company,job_title,status FROM job_application_intents WHERE intent_id=?",
            (intent_id,),
        ).fetchone()
    if row is None:
        raise ValueError("投递跟踪记录已不存在，请刷新后重试。")
    return {key: str(row[key] or "") for key in ("intent_id", "company", "job_title", "status")}


def agent_update_application_intent_status(
    path: Path, intent_id: str, *, expected_company: str, expected_job_title: str,
    expected_status: str, new_status: str,
) -> dict[str, str]:
    """CAS-update one intent without changing its detail or linking application rows.

    This narrow Agent adapter intentionally excludes ``已记录`` because the legacy
    domain updater may also create an application link for that status.
    """
    allowed = {"待确认", "需要处理"}
    if (not isinstance(intent_id, str) or not intent_id.strip() or len(intent_id) > 80
            or not isinstance(expected_company, str) or not isinstance(expected_job_title, str)
            or expected_status not in {"待确认", "已记录", "需要处理"}
            or new_status not in allowed):
        raise ValueError("投递跟踪状态更新参数无效。")
    with database_session(path) as connection:
        row = connection.execute(
            "SELECT company,job_title,status FROM job_application_intents WHERE intent_id=?",
            (intent_id,),
        ).fetchone()
        if row is None:
            raise ValueError("投递跟踪记录已不存在，请刷新后重试。")
        current_status = str(row["status"] or "")
        if current_status != expected_status:
            raise ValueError("投递跟踪记录在确认期间已变化，请重新发起操作。")
        cursor = connection.execute(
            "UPDATE job_application_intents SET status=?,updated_at=? "
            "WHERE intent_id=? AND company=? AND job_title=? AND status=?",
            (new_status, datetime.now().isoformat(timespec="seconds"), intent_id,
             expected_company, expected_job_title, expected_status),
        )
        if cursor.rowcount != 1:
            raise ValueError("投递跟踪记录在确认期间已变化，请重新发起操作。")
    return {"status": new_status, "previous_status": expected_status}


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
        if row is not None and row[1] in {"failed", "rejected", "parsed", "enabled"}:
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
    if status not in {"queued", "running", "parsed", "enabled", "rejected", "failed"}:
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
    unstable_counts: dict[tuple[str, str], int] = {}
    for app in applications:
        company_key = _text(getattr(app, "company", None))
        title = _text(getattr(app, "job_title", None)).casefold()
        if company_key and title and not _text(getattr(app, "source_id", None)) and not _capture_source_fingerprint(app):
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
                company_uuid, _ = _company_identity(connection, company_key, company_label)
                source_system = _source_system({"capture_host": capture_host}, company_key)
                identity = None
                if source_id:
                    identity = _identity_registry_row(connection, company_uuid, source_system, "source_id", source_id)
                if identity is None and observation_id:
                    identity = _identity_registry_row(
                        connection, company_uuid, source_system, "fingerprint", f"capture-observation:{observation_id}"
                    )
                if identity is None and source_fingerprint and not observation_id:
                    identity = _identity_registry_row(connection, company_uuid, source_system, "fingerprint", source_fingerprint)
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
                if row is None and source_fingerprint and not observation_id:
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
                        f"capture-observation:{observation_id}" if observation_id and not source_id
                        else source_fingerprint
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
        key = (company_key, f"id:{source_id}" if source_id else
               f"observation:{observation_id}" if observation_id else
               f"fingerprint:{source_fingerprint}" if source_fingerprint else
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


def _migrate_capture_extra_data_v1(connection: sqlite3.Connection) -> int:
    """Remove raw capture response fields from existing application rows and archives."""
    if connection.execute(
        "SELECT 1 FROM app_metadata WHERE key='capture_extra_data_minimal_v1'"
    ).fetchone():
        return 0
    changed = 0
    for row in connection.execute("SELECT record_uuid,extra_data FROM applications").fetchall():
        previous = _json_object(row["extra_data"])
        minimal = _minimal_application_extra(previous)
        encoded = json.dumps(minimal, ensure_ascii=False, sort_keys=True, default=str)
        if encoded != json.dumps(previous, ensure_ascii=False, sort_keys=True, default=str):
            connection.execute("UPDATE applications SET extra_data=? WHERE record_uuid=?", (encoded, row["record_uuid"]))
            changed += 1
    for row in connection.execute("SELECT record_uuid,record_json FROM archived_applications").fetchall():
        try:
            snapshot = json.loads(row["record_json"] or "{}")
        except (TypeError, ValueError):
            snapshot = {}
        if not isinstance(snapshot, dict):
            continue
        previous = _json_object(snapshot.get("extra_data"))
        minimal = _minimal_application_extra(previous)
        encoded_extra = json.dumps(minimal, ensure_ascii=False, sort_keys=True, default=str)
        if encoded_extra == json.dumps(previous, ensure_ascii=False, sort_keys=True, default=str):
            continue
        snapshot["extra_data"] = encoded_extra
        connection.execute(
            "UPDATE archived_applications SET record_json=? WHERE record_uuid=?",
            (json.dumps(snapshot, ensure_ascii=False, sort_keys=True, default=str), row["record_uuid"]),
        )
        changed += 1
    connection.execute(
        "INSERT OR REPLACE INTO app_metadata(key,value) VALUES('capture_extra_data_minimal_v1',?)",
        (datetime.now().isoformat(timespec="seconds"),),
    )
    return changed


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
        next_job_id = job_id if row["job_id"] == "NONE" else row["job_id"]
        next_applied_at = applied_at if row["applied_at"] == "NONE" else row["applied_at"]
        if next_job_id == row["job_id"] and next_applied_at == row["applied_at"]:
            continue
        connection.execute(
            "UPDATE applications SET job_id=?,applied_at=? WHERE record_uuid=?",
            (next_job_id, next_applied_at, row["record_uuid"]),
        )
    cleaned = connection.execute(
        "SELECT record_uuid,applied_at FROM applications WHERE applied_at NOT IN ('NONE','')"
    ).fetchall()
    for row in cleaned:
        normalized = _normalize_application_time(str(row["applied_at"]))
        if normalized == "NONE" and row["applied_at"] != "NONE":
            connection.execute("UPDATE applications SET applied_at='NONE' WHERE record_uuid=?", (row["record_uuid"],))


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
