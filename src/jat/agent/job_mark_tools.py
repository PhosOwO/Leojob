"""Typed adapter for company-scoped job catalog marks."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from jat.dashboard.job_catalog import catalog_mutation_lock, company_group_key, read_catalog, update_mark


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class JobMarkArgs(_StrictModel):
    job_id: Annotated[str, Field(min_length=1, max_length=300)]
    mark: Literal["已投", "不投", ""]


class JobMarkPreview(_StrictModel):
    job_id: str
    company_key: str
    display_companies: list[Annotated[str, Field(max_length=200)]] = Field(max_length=5)
    omitted_company_name_count: int = Field(default=0, ge=0)
    active_job_count: int = Field(ge=1)
    current_mark: Literal["已投", "不投", ""]
    new_mark: Literal["已投", "不投", ""]
    digest: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]

    @property
    def display_target(self) -> str:
        names = "、".join(self.display_companies) or "未知公司"
        if self.omitted_company_name_count:
            names += f"（另有 {self.omitted_company_name_count} 个同组名称）"
        return names

    @property
    def display_change(self) -> str:
        old = self.current_mark or "未标记"
        new = self.new_mark or "清除标记"
        return f"公司级岗位标记：{old} → {new}；影响当前 {self.active_job_count} 个在招岗位，同公司后续岗位也会继承。"


class JobMarkResult(_StrictModel):
    company: Annotated[str, Field(max_length=1000)]
    previous_mark: Literal["已投", "不投", ""]
    mark: Literal["已投", "不投", ""]
    affected_job_count: int = Field(ge=1)


PrivacyChecker = Callable[[str], None]


def build_job_mark_preview(
    catalog_path: Path, marks_path: Path, job_id: str, mark: str,
) -> JobMarkPreview:
    with catalog_mutation_lock(catalog_path, marks_path):
        return _build_job_mark_preview_locked(catalog_path, marks_path, job_id, mark)


def _build_job_mark_preview_locked(
    catalog_path: Path, marks_path: Path, job_id: str, mark: str,
) -> JobMarkPreview:
    if not isinstance(job_id, str) or not job_id.strip() or len(job_id) > 300:
        raise ValueError("岗位目标无效")
    if mark not in {"已投", "不投", ""}:
        raise ValueError("岗位标记无效")
    catalog = read_catalog(catalog_path, marks_path)
    rows = [row for row in catalog.get("rows", []) if isinstance(row, dict)]
    matches = [row for row in rows if str(row.get("id") or "") == job_id and row.get("active") is not False]
    if len(matches) != 1:
        raise ValueError("找不到唯一有效岗位，请刷新岗位列表后重试。")
    selected = matches[0]
    company_key = company_group_key(selected.get("company"))
    if not company_key:
        raise ValueError("无法确定该岗位所属公司。")
    group_rows = [row for row in rows if row.get("active") is not False
                  and company_group_key(row.get("company")) == company_key]
    names = sorted({str(row.get("company_display_name") or row.get("company") or "").strip()
                    for row in group_rows if str(row.get("company_display_name") or row.get("company") or "").strip()},
                   key=str.casefold)
    current_mark = selected.get("mark")
    if current_mark not in {"已投", "不投", ""}:
        current_mark = ""
    fingerprint = sorted(
        (str(row.get("id") or ""), str(row.get("company_group_key") or ""),
         str(row.get("company_display_name") or row.get("company") or ""), row.get("active") is not False)
        for row in group_rows
    )
    digest = hashlib.sha256(json.dumps({
        "job_id": job_id, "company_key": company_key, "previous_mark": current_mark,
        "new_mark": mark, "rows": fingerprint,
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return JobMarkPreview(
        job_id=job_id, company_key=company_key, display_companies=names[:5],
        omitted_company_name_count=max(0, len(names) - 5),
        active_job_count=len(group_rows), current_mark=current_mark, new_mark=mark, digest=digest,
    )


def execute_job_mark_update(args: Mapping[str, Any], context: Mapping[str, Any], *,
                            privacy_checker: PrivacyChecker) -> dict[str, Any]:
    """Revalidate the approved company scope under shared file locks, then write once."""
    try:
        normalized = JobMarkArgs.model_validate(dict(args))
    except Exception as exc:
        raise ValueError("岗位标记参数无效") from exc
    catalog_path = context.get("job_catalog_path")
    marks_path = context.get("job_marks_path")
    approved = {
        "job_id": context.get("approved_job_id"),
        "company_key": context.get("approved_company_key"),
        "digest": context.get("approved_digest"),
        "previous_mark": context.get("approved_previous_mark"),
        "new_mark": context.get("approved_new_mark"),
    }
    if not isinstance(catalog_path, str) or not isinstance(marks_path, str):
        raise ValueError("岗位目录不可用")
    if approved["job_id"] != normalized.job_id or approved["new_mark"] != normalized.mark:
        raise ValueError("岗位标记与已确认操作不一致")
    with catalog_mutation_lock(Path(catalog_path), Path(marks_path)):
        current = build_job_mark_preview(Path(catalog_path), Path(marks_path), normalized.job_id, normalized.mark)
        if (current.company_key != approved["company_key"] or current.digest != approved["digest"]
                or current.current_mark != approved["previous_mark"]):
            raise ValueError("岗位或公司范围在确认后发生变化，请重新确认。")
        update_mark(Path(marks_path), current.company_key, normalized.mark)
    result = JobMarkResult(
        company=current.display_target, previous_mark=current.current_mark,
        mark=current.new_mark, affected_job_count=current.active_job_count,
    ).model_dump(mode="json")
    privacy_checker(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return result
