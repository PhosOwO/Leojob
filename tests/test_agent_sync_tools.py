from __future__ import annotations

import json

import pytest

from jat.agent import sync_tools
from jat.storage import connect_database, database_session


def _database(path, rows):
    connect_database(path).close()
    with database_session(path) as connection:
        for row in rows:
            connection.execute(
                """INSERT INTO applications(
                    record_uuid,company_key,company,job_title,created_at,updated_at,is_archived,jd_data
                ) VALUES(?,?,?,?,?,?,?,?)""",
                (row["id"], row.get("company_key", "example-co"), row.get("company", "Example Co"),
                 row.get("title", "Backend"), "2026-01-01", row.get("updated_at", "2026-01-01"),
                 row.get("archived", 0), "{}"),
            )
    return path


def test_batch_preview_binds_all_active_records_without_exposing_them(tmp_path):
    database = _database(tmp_path / "applications.sqlite3", [
        {"id": "row-1"}, {"id": "row-2", "company_key": "other", "company": "Other Co", "title": "Data"},
        {"id": "row-3", "archived": 1},
    ])
    preview = sync_tools.build_batch_sync_preview(database)
    assert preview.operation == "batch_sync"
    assert preview.total_records == 2
    assert preview.total_companies == 2
    assert preview.display_target == "全部未归档投递记录"
    assert "row-1" not in preview.display_target
    assert preview.record_uuids == ["row-1", "row-2"]
    assert len(preview.target_digest) == 64


def test_company_preview_requires_unique_queryable_target_and_shows_company_wide_scope(tmp_path, monkeypatch):
    database = _database(tmp_path / "applications.sqlite3", [
        {"id": "row-1"}, {"id": "row-2", "title": "Frontend"},
        {"id": "row-3", "company_key": "other", "company": "Other Co", "title": "Backend"},
    ])
    monkeypatch.setattr(
        "jat.dashboard.data.read_database_table",
        lambda *_args: {
            "row_uuids": ["row-1", "row-3"], "query_enabled": [True, False],
            "company_uuids": ["", ""], "company_keys": ["example-co", "other"],
        },
    )
    preview = sync_tools.build_company_query_preview(database, tmp_path / "sessions.toml", "Example Co", "Backend")
    assert preview.record_uuid == "row-1"
    assert preview.record_uuids == ["row-1", "row-2"]
    assert preview.total_records == 2
    assert "2 条投递记录" in preview.display_change
    assert "row-1" not in preview.display_target

    with pytest.raises(ValueError, match="唯一"):
        sync_tools.build_company_query_preview(database, tmp_path / "sessions.toml", "Example Co", "Missing")
    with pytest.raises(ValueError, match="配置"):
        sync_tools.build_company_query_preview(database, tmp_path / "sessions.toml", "Other Co", "Backend")


def test_sync_result_projection_drops_arbitrary_backend_fields():
    result = sync_tools.project_sync_result(
        "a" * 32, "partial_failure",
        {"completed_companies": 2, "total_companies": 4, "stage": "official_query",
         "company": "Sensitive Co", "database_path": "C:/private/app.sqlite", "failure_details": ["secret"]},
        3, 1, "network",
    )
    assert result["completed_companies"] == 2
    assert result["total_companies"] == 4
    assert result["state"] == "partial_failure"
    serialized = json.dumps(result)
    assert "Sensitive Co" not in serialized
    assert "private" not in serialized
    assert "secret" not in serialized
    assert "failure_details" not in serialized


@pytest.mark.parametrize(
    ("state", "cancel_requested"),
    [("cancel_requested", True), ("cancelled", True), ("succeeded", True), ("outcome_unknown", True)],
)
def test_sync_result_projection_preserves_cancellation_and_terminal_truth(state, cancel_requested):
    result = sync_tools.project_sync_result(
        "a" * 32, state,
        {"state": state, "cancel_requested": cancel_requested, "stage": "official_query"},
        0, 0, "cancelled" if state in {"cancel_requested", "cancelled"} else None,
    )
    assert result["state"] == state
    assert result["cancel_requested"] is True

