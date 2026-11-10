from __future__ import annotations

import json
from pathlib import Path

import pytest

from jat.agent import archive_tools
from jat.storage import company_uuid_for_key, connect_database, database_session, list_applications


def _add_record(path: Path, record_uuid: str, title: str) -> str:
    company_uuid = company_uuid_for_key(path, "exampleco", "Example Co")
    with database_session(path) as connection:
        connection.execute(
            "INSERT INTO applications(record_uuid,company_key,company,job_title,application_status,created_at,updated_at,company_uuid) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (record_uuid, "exampleco", "Example Co", title, "已投", "2026-01-01", "2026-01-01", company_uuid),
        )
    return company_uuid


def test_archive_preview_rejects_missing_or_ambiguous_target(tmp_path: Path, monkeypatch) -> None:
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    monkeypatch.setattr(archive_tools, "agent_company_archive_candidates", lambda *_: [])
    with pytest.raises(ValueError, match="找不到"):
        archive_tools.build_company_archive_preview(database, "Example Co")

    monkeypatch.setattr(archive_tools, "agent_company_archive_candidates", lambda *_: [
        {"company_uuid": "a", "display_name": "Example Co", "record_uuids": ["one"]},
        {"company_uuid": "b", "display_name": "Example Co", "record_uuids": ["two"]},
    ])
    with pytest.raises(ValueError, match="多个"):
        archive_tools.build_company_archive_preview(database, "Example Co")


def test_archive_preview_and_executor_bind_complete_scope(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    company_uuid = _add_record(database, "record-one", "Backend")
    _add_record(database, "record-two", "Data Engineer")
    preview = archive_tools.build_company_archive_preview(database, "Example Co")
    assert preview.company_uuid == company_uuid
    assert preview.record_uuids == ("record-one", "record-two")
    assert preview.display_target == "Example Co"
    assert preview.display_change == "归档该公司全部未归档投递记录（2 条）。"

    checked: list[str] = []
    result = archive_tools.execute_company_archive(
        {"company": "Example Co"},
        {
            "database": str(database),
            "approved_company_uuid": preview.company_uuid,
            "approved_record_uuids": list(preview.record_uuids),
            "approved_digest": preview.digest,
            "approved_company": "Example Co",
        },
        privacy_checker=checked.append,
    )
    assert result == {"company": "Example Co", "archived_count": 2, "state": "archived"}
    assert len(checked) == 1
    assert json.loads(checked[0]) == result
    assert "record-one" not in checked[0] and "record-two" not in checked[0]
    assert list_applications(database) == []


def test_archive_executor_rejects_changed_scope_before_writing(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    company_uuid = _add_record(database, "record-one", "Backend")
    preview = archive_tools.build_company_archive_preview(database, "Example Co")
    _add_record(database, "record-two", "Data Engineer")

    with pytest.raises(ValueError, match="发生变化"):
        archive_tools.execute_company_archive(
            {"company": "Example Co"},
            {
                "database": str(database),
                "approved_company_uuid": company_uuid,
                "approved_record_uuids": list(preview.record_uuids),
                "approved_digest": preview.digest,
                "approved_company": "Example Co",
            },
            privacy_checker=lambda _value: None,
        )
    assert len(list_applications(database)) == 2


def test_archive_executor_strict_args_and_privacy_block_prevent_side_effects(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    company_uuid = _add_record(database, "record-one", "Backend")
    preview = archive_tools.build_company_archive_preview(database, "Example Co")
    context = {
        "database": str(database),
        "approved_company_uuid": company_uuid,
        "approved_record_uuids": list(preview.record_uuids),
        "approved_digest": preview.digest,
        "approved_company": "Example Co",
    }
    with pytest.raises(ValueError, match="参数无效"):
        archive_tools.execute_company_archive(
            {"company": "Example Co", "record_uuid": "record-one"}, context,
            privacy_checker=lambda _value: None,
        )
    with pytest.raises(RuntimeError, match="blocked"):
        archive_tools.execute_company_archive(
            {"company": "Example Co"}, context,
            privacy_checker=lambda _value: (_ for _ in ()).throw(RuntimeError("blocked")),
        )
    assert len(list_applications(database)) == 1
