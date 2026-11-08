from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from jat.storage import (
    agent_archive_company_if_unchanged,
    agent_company_archive_candidates,
    company_uuid_for_key,
    connect_database,
    database_session,
    list_applications,
)


def _add_record(path: Path, record_uuid: str, company_key: str, company: str, title: str) -> str:
    company_uuid = company_uuid_for_key(path, company_key, company)
    with database_session(path) as connection:
        connection.execute(
            "INSERT INTO applications(record_uuid,company_key,company,job_title,application_status,created_at,updated_at,company_uuid) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (record_uuid, company_key, company, title, "已投", "2026-01-01", "2026-01-01", company_uuid),
        )
    return company_uuid


def test_company_archive_candidates_are_exact_and_active_only(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    _add_record(database, "one", "exampleco", "Example Co", "Backend")
    _add_record(database, "two", "exampleco", "Example Co", "Data Engineer")
    _add_record(database, "other", "otherco", "Other Co", "Backend")
    with database_session(database) as connection:
        connection.execute(
            "UPDATE applications SET is_archived=1,archive_scope='company' WHERE record_uuid='two'"
        )

    candidates = agent_company_archive_candidates(database, " Example Co ")
    assert len(candidates) == 1
    assert candidates[0]["display_name"] == "Example Co"
    assert candidates[0]["record_uuids"] == ["one"]


def test_company_archive_rechecks_scope_and_archives_transactionally(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    company_uuid = _add_record(database, "one", "exampleco", "Example Co", "Backend")
    _add_record(database, "two", "exampleco", "Example Co", "Data Engineer")
    with database_session(database) as connection:
        connection.execute(
            "INSERT INTO application_identity_registry(company_uuid,source_system,identity_kind,identity_value,record_uuid,record_location,state,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (company_uuid, "example.test", "source_id", "source-one", "one", "active", "active", "2026-01-01"),
        )

    assert agent_archive_company_if_unchanged(database, company_uuid, ["one", "two"]) == 2
    assert list_applications(database) == []
    with database_session(database) as connection:
        archived = connection.execute(
            "SELECT COUNT(*) FROM archived_applications WHERE company_uuid=? AND reason='user_deleted'",
            (company_uuid,),
        ).fetchone()[0]
        company_archived = connection.execute(
            "SELECT is_archived FROM companies WHERE company_uuid=?", (company_uuid,),
        ).fetchone()[0]
        registry = connection.execute(
            "SELECT state,record_location FROM application_identity_registry WHERE identity_value='source-one'",
        ).fetchone()
    assert archived == 2
    assert company_archived == 1
    assert tuple(registry) == ("archived", "active")


def test_company_archive_scope_change_is_rejected_without_side_effects(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    company_uuid = _add_record(database, "one", "exampleco", "Example Co", "Backend")
    _add_record(database, "two", "exampleco", "Example Co", "Data Engineer")

    with pytest.raises(ValueError, match="范围在确认期间已变化"):
        agent_archive_company_if_unchanged(database, company_uuid, ["one"])
    assert {row["record_uuid"] for row in list_applications(database)} == {"one", "two"}


def test_company_archive_write_failure_rolls_back_all_changes(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    company_uuid = _add_record(database, "one", "exampleco", "Example Co", "Backend")
    _add_record(database, "two", "exampleco", "Example Co", "Data Engineer")
    connection = connect_database(database)
    try:
        connection.execute(
            "CREATE TRIGGER fail_second_archive BEFORE UPDATE OF is_archived ON applications "
            "WHEN OLD.record_uuid='two' BEGIN SELECT RAISE(ABORT, 'write failed'); END"
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(sqlite3.IntegrityError):
        agent_archive_company_if_unchanged(database, company_uuid, ["one", "two"])
    assert {row["record_uuid"] for row in list_applications(database)} == {"one", "two"}
    with database_session(database) as connection:
        assert connection.execute(
            "SELECT is_archived FROM companies WHERE company_uuid=?", (company_uuid,),
        ).fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM archived_applications").fetchone()[0] == 0
