from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


from jat.persistence.database import database_session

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


