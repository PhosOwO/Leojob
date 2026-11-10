from __future__ import annotations

from pathlib import Path

import pytest

from jat.agent.legacy_cleanup import discard_legacy_agent_session_store


def test_discard_removes_only_legacy_agent_database_and_sqlite_sidecars(tmp_path: Path) -> None:
    agent_store = tmp_path / "agent-sessions.sqlite3"
    business_database = tmp_path / "applications.sqlite3"
    removed_files = [agent_store, *(tmp_path / f"{agent_store.name}{suffix}" for suffix in ("-wal", "-shm", "-journal"))]
    for path in removed_files:
        path.write_bytes(b"temporary fixture")
    business_database.write_bytes(b"business data")

    assert set(discard_legacy_agent_session_store(agent_store)) == {path.name for path in removed_files}
    assert all(not path.exists() for path in removed_files)
    assert business_database.read_bytes() == b"business data"
    assert discard_legacy_agent_session_store(agent_store) == ()


def test_discard_rejects_a_database_path_with_a_different_name(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        discard_legacy_agent_session_store(tmp_path / "applications.sqlite3")


def test_discard_does_not_recursively_remove_a_directory_at_agent_path(tmp_path: Path) -> None:
    agent_store = tmp_path / "agent-sessions.sqlite3"
    agent_store.mkdir()
    (agent_store / "keep.txt").write_text("fixture", encoding="utf-8")
    with pytest.raises(OSError):
        discard_legacy_agent_session_store(agent_store)
    assert (agent_store / "keep.txt").exists()
