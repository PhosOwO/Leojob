from __future__ import annotations

import json
from pathlib import Path

import pytest

from jat.agent import jd_import_tools
from jat.storage import connect_database, database_session, list_applications


def _database(path: Path, records: list[dict[str, object]] | None = None) -> Path:
    connect_database(path).close()
    with database_session(path) as connection:
        for index, record in enumerate(records or [{"record_uuid": "record-1", "company": "Example Co", "job_title": "Backend"}]):
            connection.execute(
                """INSERT INTO applications(
                    record_uuid,company_key,company,job_title,created_at,updated_at,
                    jd_source,jd_description,jd_responsibilities,jd_requirements,jd_bonus,
                    jd_location,jd_project,jd_data
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    str(record.get("record_uuid", f"record-{index + 1}")),
                    str(record.get("company_key", "exampleco")), str(record.get("company", "Example Co")),
                    str(record.get("job_title", "Backend")), "2026-01-01", str(record.get("updated_at", "2026-01-01")),
                    record.get("jd_source"), record.get("jd_description"), record.get("jd_responsibilities"),
                    record.get("jd_requirements"), record.get("jd_bonus"), record.get("jd_location"),
                    record.get("jd_project"), str(record.get("jd_data", "{}")),
                ),
            )
    return path


def _preview(path: Path, *, text: str = "Backend JD: Python and APIs"):
    return jd_import_tools.build_jd_import_preview(
        path, "Example Co", "Backend", "message-current", text,
    )


def _context(path: Path, preview) -> dict[str, str]:
    return {
        "database_path": str(path),
        "approved_record_uuid": preview.record_uuid,
        "approved_digest": preview.digest,
        "approved_source_message_id": preview.source_message_id,
        "approved_source_sha256": preview.source_sha256,
    }


def test_preview_requires_one_active_target_and_rejects_manual_jd(tmp_path: Path):
    path = _database(tmp_path / "applications.sqlite3")
    preview = _preview(path)
    assert preview.display_target == "Example Co · Backend"
    assert "发送到已配置模型" in preview.display_change
    assert "record-1" not in preview.display_target

    ambiguous = _database(tmp_path / "ambiguous.sqlite3", [
        {"record_uuid": "record-1"}, {"record_uuid": "record-2"},
    ])
    with pytest.raises(ValueError, match="唯一"):
        _preview(ambiguous)

    manual = _database(tmp_path / "manual.sqlite3", [{"record_uuid": "record-1", "jd_source": 0}])
    with pytest.raises(ValueError, match="手工维护"):
        _preview(manual)


def test_preview_rejects_missing_target(tmp_path: Path):
    path = _database(tmp_path / "applications.sqlite3")
    with pytest.raises(ValueError, match="唯一"):
        jd_import_tools.build_jd_import_preview(path, "Missing Co", "Unknown", "message-current", "JD")


def test_approval_and_source_digest_must_match_before_model_call(tmp_path: Path, monkeypatch):
    path = _database(tmp_path / "applications.sqlite3")
    preview = _preview(path)
    called = False

    def parser(**_kwargs):
        nonlocal called
        called = True
        return {"responsibilities": "Build services"}

    monkeypatch.setattr(jd_import_tools, "complete_json", parser)
    args = {"company": "Example Co", "job_title": "Backend", "source_message_id": "message-current"}
    with pytest.raises(ValueError, match="确认后"):
        jd_import_tools.execute_jd_import(args, _context(path, preview), "different JD", tmp_path / "llm.toml", lambda _s: None)
    assert called is False

    bad_context = _context(path, preview)
    bad_context["approved_digest"] = "0" * 64
    with pytest.raises(ValueError, match="确认后"):
        jd_import_tools.execute_jd_import(args, bad_context, "Backend JD: Python and APIs", tmp_path / "llm.toml", lambda _s: None)
    assert called is False


def test_success_saves_once_reads_back_and_returns_no_jd_body(tmp_path: Path, monkeypatch):
    path = _database(tmp_path / "applications.sqlite3")
    source = "Backend JD: Python and APIs"
    preview = _preview(path, text=source)
    calls = []

    def parser(**kwargs):
        calls.append(kwargs)
        return {
            "responsibilities": "Build reliable services",
            "requirements": "Python experience",
            "location": "Remote",
        }

    monkeypatch.setattr(jd_import_tools, "complete_json", parser)
    checked = []
    args = {"company": "Example Co", "job_title": "Backend", "source_message_id": "message-current"}
    result = jd_import_tools.execute_jd_import(
        args, _context(path, preview), source, tmp_path / "llm.toml", checked.append,
    )
    row = list_applications(path)[0]
    assert row["jd_source"] == 3
    assert row["jd_responsibilities"] == "Build reliable services"
    assert row["jd_requirements"] == "Python experience"
    assert result["saved_fields"] == ["responsibilities", "requirements", "location"]
    assert "Build reliable services" not in json.dumps(result)
    assert "pasted_content" in calls[0]["user_prompt"]
    assert len(calls) == 1
    assert len(checked) == 1


def test_parse_or_concurrent_change_failure_does_not_overwrite_existing_jd(tmp_path: Path, monkeypatch):
    path = _database(tmp_path / "applications.sqlite3")
    source = "Backend JD: Python and APIs"
    preview = _preview(path, text=source)
    args = {"company": "Example Co", "job_title": "Backend", "source_message_id": "message-current"}

    monkeypatch.setattr(jd_import_tools, "complete_json", lambda **_kwargs: {"description": ""})
    with pytest.raises(ValueError, match="没有从粘贴内容"):
        jd_import_tools.execute_jd_import(args, _context(path, preview), source, tmp_path / "llm.toml", lambda _s: None)
    assert list_applications(path)[0]["jd_source"] is None

    preview = _preview(path, text=source)

    def parser_that_changes_target(**_kwargs):
        with database_session(path) as connection:
            connection.execute(
                "UPDATE applications SET jd_description='Concurrent update',updated_at='2026-02-01' WHERE record_uuid='record-1'",
            )
        return {"description": "Parsed JD content"}

    monkeypatch.setattr(jd_import_tools, "complete_json", parser_that_changes_target)
    with pytest.raises(ValueError, match="解析期间发生变化"):
        jd_import_tools.execute_jd_import(args, _context(path, preview), source, tmp_path / "llm.toml", lambda _s: None)
    assert list_applications(path)[0]["jd_description"] == "Concurrent update"
