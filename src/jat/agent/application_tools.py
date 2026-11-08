"""Narrow domain adapters exposed by the PydanticAI application runtime."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from jat.storage import agent_application_intent_snapshot, agent_update_application_intent_status


class ApplicationIntentNotFound(ValueError):
    pass


class ApplicationIntentAmbiguous(ValueError):
    pass


def resolve_application_intent_for_update(database_path: Path, company: str, job_title: str, new_status: str) -> dict[str, str]:
    """Resolve a human-readable target only when company and title match uniquely."""
    if (not isinstance(company, str) or not company.strip() or len(company) > 200
            or not isinstance(job_title, str) or not job_title.strip() or len(job_title) > 200):
        raise ValueError("请提供准确的公司名称和岗位名称。")
    if new_status not in {"待确认", "需要处理"}:
        raise ValueError("该投递跟踪状态暂不支持由求职助手更新。")

    def key(value: str) -> str:
        return " ".join(value.casefold().split())

    from jat.storage import database_session
    with database_session(database_path) as connection:
        rows = connection.execute(
            "SELECT intent_id,company,job_title,status FROM job_application_intents",
        ).fetchall()
    matches = [row for row in rows if key(str(row["company"] or "")) == key(company)
               and key(str(row["job_title"] or "")) == key(job_title)]
    if not matches:
        raise ApplicationIntentNotFound("找不到完全匹配的投递跟踪记录，请核对公司和岗位名称。")
    if len(matches) != 1:
        raise ApplicationIntentAmbiguous("匹配到多条投递跟踪记录，请补充准确的公司和岗位名称后重试。")
    row = matches[0]
    return {
        "intent_id": str(row["intent_id"]),
        "company": str(row["company"] or ""),
        "job_title": str(row["job_title"] or ""),
        "current_status": str(row["status"] or ""),
        "new_status": new_status,
    }


def preview_application_intent_update(database_path: Path, intent_id: str, new_status: str) -> dict[str, str]:
    """Build the user-facing, server-derived target and change preview."""
    if new_status not in {"待确认", "需要处理"}:
        raise ValueError("该投递跟踪状态暂不支持由求职助手更新。")
    current = agent_application_intent_snapshot(database_path, intent_id)
    return {
        "intent_id": current["intent_id"],
        "company": current["company"][:200],
        "job_title": current["job_title"][:200],
        "current_status": current["status"],
        "new_status": new_status,
    }


def execute_application_intent_update(args: dict[str, Any], context: dict[str, Any]) -> dict[str, str]:
    """Execute exactly one approved status update, preserving all other fields."""
    database = context.get("database")
    intent_id = context.get("approved_intent_id")
    new_status = args.get("status")
    expected_status = context.get("approved_expected_status")
    company = args.get("company")
    job_title = args.get("job_title")
    if not isinstance(database, str) or not isinstance(intent_id, str):
        raise ValueError("投递跟踪更新目标无效。")
    if (not isinstance(expected_status, str) or not isinstance(new_status, str)
            or not isinstance(company, str) or not isinstance(job_title, str)):
        raise ValueError("投递跟踪更新状态无效。")
    target = agent_application_intent_snapshot(Path(database), intent_id)
    if (target["status"] != expected_status or target["company"] != company
            or target["job_title"] != job_title):
        raise ValueError("投递跟踪记录在确认期间已变化，请重新发起操作。")
    result = agent_update_application_intent_status(
        Path(database), intent_id, expected_company=company, expected_job_title=job_title,
        expected_status=expected_status, new_status=new_status,
    )
    return {
        "company": target["company"],
        "job_title": target["job_title"],
        "previous_status": result["previous_status"],
        "status": result["status"],
    }
