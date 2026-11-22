from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4


from jat.persistence.common import _company_identity
from jat.persistence.database import database_session
from jat.persistence.applications import _upsert_row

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


