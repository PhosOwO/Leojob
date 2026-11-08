"""Remove only the retired Agent SQLite session files and SQLite sidecars."""
from __future__ import annotations

import stat
from pathlib import Path


_LEGACY_AGENT_STORE = "agent-sessions.sqlite3"
_SUFFIXES = ("", "-wal", "-shm", "-journal")


def discard_legacy_agent_session_store(path: Path) -> tuple[str, ...]:
    """Delete the retired dedicated Agent database and its sidecars.

    This is intentionally destructive: the product decision is to discard old
    SQLite conversations, tasks, and approvals instead of migrating or backing
    them up. The filename check prevents this helper from targeting the job DB.
    """
    if path.name != _LEGACY_AGENT_STORE:
        raise ValueError("Refusing to remove a non-Agent database.")

    removed: list[str] = []
    for suffix in _SUFFIXES:
        candidate = path if not suffix else path.with_name(path.name + suffix)
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)):
            raise OSError("Retired Agent database path is not a regular file.")
        candidate.unlink()
        removed.append(candidate.name)
    return tuple(removed)
