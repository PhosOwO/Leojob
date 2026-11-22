from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from collections.abc import Iterator


from jat.persistence.common import _application_metadata, _company_identity, _first_metadata_value, _json_object, _minimal_application_extra, _normalize_application_time, _source_system, _text

_DATABASE_SCHEMA_VERSION = 1
_MARKER_BACKED_MIGRATION_KEYS = ("company_display_preferences_v1", "application_identity_registry_v1", "capture_extra_data_minimal_v1")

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
    from jat.persistence.applications import _archive_row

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
    from jat.persistence.applications import _upsert_row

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


