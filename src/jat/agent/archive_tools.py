"""Typed, approval-bound company archive adapter for the job seeking Agent."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from jat.storage import agent_archive_company_if_unchanged, agent_company_archive_candidates


class ArchiveCompanyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    company: Annotated[str, Field(min_length=1, max_length=200)]


@dataclass(frozen=True)
class ArchiveCompanyPreview:
    """Server-side preview; identity fields are private approval material, not tool output."""

    company_uuid: str
    display_name: str
    record_uuids: tuple[str, ...]
    digest: str

    @property
    def display_target(self) -> str:
        return self.display_name

    @property
    def display_change(self) -> str:
        return f"归档该公司全部未归档投递记录（{len(self.record_uuids)} 条）。"


class ArchiveCompanyResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    company: Annotated[str, Field(min_length=1, max_length=500)]
    archived_count: int = Field(ge=1, le=1_000_000)
    state: str = "archived"


PrivacyChecker = Callable[[str], None]


def _scope_digest(company_uuid: str, record_uuids: tuple[str, ...]) -> str:
    payload = json.dumps(
        {"company_uuid": company_uuid, "record_uuids": list(record_uuids)},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_company_archive_preview(database_path: Path, company: str) -> ArchiveCompanyPreview:
    """Resolve an exact user-facing company label to its complete active archive scope."""
    try:
        args = ArchiveCompanyArgs.model_validate({"company": company})
    except Exception as exc:
        raise ValueError("请提供有效的公司名称。") from exc
    candidates = agent_company_archive_candidates(database_path, args.company)
    if not candidates:
        raise ValueError("找不到该公司的未归档投递记录，请核对公司名称。")
    if len(candidates) != 1:
        raise ValueError("公司名称对应多个投递主体，请补充更准确的公司名称。")
    candidate = candidates[0]
    company_uuid = candidate.get("company_uuid")
    display_name = candidate.get("display_name")
    record_uuids = candidate.get("record_uuids")
    if (not isinstance(company_uuid, str) or not company_uuid
            or not isinstance(display_name, str) or not display_name.strip()
            or not isinstance(record_uuids, list) or not record_uuids
            or any(not isinstance(item, str) or not item for item in record_uuids)):
        raise ValueError("无法安全确认该公司的归档范围。")
    ordered_ids = tuple(sorted(set(record_uuids)))
    if len(ordered_ids) != len(record_uuids):
        raise ValueError("公司归档范围数据无效，请刷新后重试。")
    return ArchiveCompanyPreview(
        company_uuid=company_uuid,
        display_name=display_name[:500],
        record_uuids=ordered_ids,
        digest=_scope_digest(company_uuid, ordered_ids),
    )


def execute_company_archive(
    args: Mapping[str, Any], context: Mapping[str, Any], *, privacy_checker: PrivacyChecker,
) -> dict[str, Any]:
    """Recompute an approved scope and atomically archive it exactly once."""
    try:
        normalized = ArchiveCompanyArgs.model_validate(dict(args))
    except Exception as exc:
        raise ValueError("公司归档参数无效。") from exc
    database = context.get("database")
    if not isinstance(database, str) or not database:
        raise ValueError("投递数据库不可用。")
    approved_company_uuid = context.get("approved_company_uuid")
    approved_record_uuids = context.get("approved_record_uuids")
    approved_digest = context.get("approved_digest")
    approved_company = context.get("approved_company")
    if (not isinstance(approved_company_uuid, str)
            or not isinstance(approved_record_uuids, (list, tuple))
            or any(not isinstance(item, str) for item in approved_record_uuids)
            or not isinstance(approved_digest, str)
            or not isinstance(approved_company, str)):
        raise ValueError("没有找到与本次归档调用匹配的确认记录。")
    if normalized.company != approved_company:
        raise ValueError("公司归档目标与已确认操作不一致。")

    current = build_company_archive_preview(Path(database), normalized.company)
    expected_ids = tuple(sorted(approved_record_uuids))
    if (current.company_uuid != approved_company_uuid or current.record_uuids != expected_ids
            or current.digest != approved_digest):
        raise ValueError("公司投递范围在确认后发生变化，请重新预览并确认。")
    result = ArchiveCompanyResult(
        company=current.display_name, archived_count=len(current.record_uuids),
    ).model_dump(mode="json")
    privacy_checker(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    archived_count = agent_archive_company_if_unchanged(
        Path(database), current.company_uuid, list(current.record_uuids), reason="user_deleted",
    )
    if archived_count != len(current.record_uuids):
        raise ValueError("归档结果数量与已确认范围不一致；请核对投递记录。")
    return result
