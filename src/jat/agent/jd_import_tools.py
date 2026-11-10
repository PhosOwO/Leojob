"""Approved, source-bound adapter for importing pasted job descriptions."""
from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from jat.jd.manual_import import OUTPUT_SCHEMA, SYSTEM_PROMPT, TEXT_FIELDS
from jat.resume.llm import ResumeLlmError, complete_json
from jat.storage import database_session, list_applications


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class JDImportArgs(_StrictModel):
    company: Annotated[str, Field(min_length=1, max_length=300)]
    job_title: Annotated[str, Field(min_length=1, max_length=300)]
    source_message_id: Annotated[str, Field(min_length=1, max_length=100)]


class JDImportPreview(_StrictModel):
    record_uuid: str
    company: Annotated[str, Field(max_length=500)]
    job_title: Annotated[str, Field(max_length=500)]
    jd_source: int | None
    has_existing_jd: bool
    source_message_id: str
    source_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    source_length: int = Field(ge=1, le=100_000)
    digest: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]

    @property
    def display_target(self) -> str:
        return f"{self.company} · {self.job_title}"

    @property
    def display_change(self) -> str:
        state = "补充现有 JD 信息" if self.has_existing_jd else "新增 JD"
        return f"{state}；将把 {self.source_length} 字符的会话消息发送到已配置模型解析并保存。"


class JDImportResult(_StrictModel):
    company: Annotated[str, Field(max_length=500)]
    job_title: Annotated[str, Field(max_length=500)]
    saved_fields: list[Annotated[str, Field(max_length=32)]] = Field(min_length=1, max_length=7)
    state: str = "imported"


PrivacyChecker = Callable[[str], None]

_JD_COLUMNS = (
    "jd_source", "jd_description", "jd_responsibilities", "jd_requirements",
    "jd_bonus", "jd_location", "jd_project", "jd_data",
)


def _fold(value: object) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def _source_digest(source_text: str) -> str:
    return hashlib.sha256(source_text.encode("utf-8")).hexdigest()


def _jd_values(row: Mapping[str, Any]) -> dict[str, Any]:
    return {column: row.get(column) for column in _JD_COLUMNS}


def _fingerprint(value: Mapping[str, Any]) -> str:
    serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _snapshot(
    row: Mapping[str, Any], source_message_id: str, source_sha256: str, source_length: int,
) -> dict[str, Any]:
    return {
        "record_uuid": str(row.get("record_uuid") or ""),
        "company": str(row.get("company") or ""),
        "company_key": str(row.get("company_key") or ""),
        "job_title": str(row.get("job_title") or ""),
        "is_archived": bool(row.get("is_archived")),
        "updated_at": row.get("updated_at"),
        "jd": _jd_values(row),
        "source_message_id": source_message_id,
        "source_sha256": source_sha256,
        "source_length": source_length,
    }


def _resolve_application(database_path: Path, company: str, job_title: str) -> dict[str, Any]:
    companies = _fold(company)
    titles = _fold(job_title)
    rows = [row for row in list_applications(database_path)
            if _fold(row.get("job_title")) == titles
            and companies in {_fold(row.get("company")), _fold(row.get("company_key"))}]
    if len(rows) != 1:
        raise ValueError("无法唯一确定目标投递记录，请补充准确的公司和岗位名称。")
    row = rows[0]
    if row.get("jd_source") == 0:
        raise ValueError("该记录已有手工维护的 JD；请先清除旧内容，再导入。")
    return row


def build_jd_import_preview(
    database_path: Path,
    company: str,
    job_title: str,
    source_message_id: str,
    source_text: str,
) -> JDImportPreview:
    """Build a user-visible preview and private digest for a unique active record."""
    if not isinstance(source_text, str) or not source_text.strip() or len(source_text) > 100_000:
        raise ValueError("JD 来源消息为空或超过长度上限。")
    args = JDImportArgs(company=company, job_title=job_title, source_message_id=source_message_id)
    row = _resolve_application(database_path, args.company, args.job_title)
    source_hash = _source_digest(source_text)
    with database_session(database_path) as connection:
        raw_row = connection.execute(
            "SELECT * FROM applications WHERE record_uuid=? AND is_archived=0",
            (str(row.get("record_uuid") or ""),),
        ).fetchone()
    if raw_row is None:
        raise ValueError("目标投递记录已变化，请重新确认。")
    raw_row = dict(raw_row)
    if raw_row.get("jd_source") == 0:
        raise ValueError("该记录已有手工维护的 JD；请先清除旧内容，再导入。")
    snapshot = _snapshot(raw_row, args.source_message_id, source_hash, len(source_text))
    digest = _fingerprint(snapshot)
    existing = any(row.get(name) not in (None, "", "{}") for name in _JD_COLUMNS[1:])
    return JDImportPreview(
        record_uuid=str(row.get("record_uuid") or ""),
        company=str(row.get("company") or row.get("company_key") or ""),
        job_title=str(row.get("job_title") or ""),
        jd_source=row.get("jd_source"),
        has_existing_jd=existing,
        source_message_id=args.source_message_id,
        source_sha256=source_hash,
        source_length=len(source_text),
        digest=digest,
    )


def _approved_preview(
    args: JDImportArgs, context: Mapping[str, Any], source_text: str, database_path: Path,
) -> JDImportPreview:
    preview = build_jd_import_preview(
        database_path, args.company, args.job_title, args.source_message_id, source_text,
    )
    expected = {
        "record_uuid": context.get("approved_record_uuid"),
        "digest": context.get("approved_digest"),
        "source_message_id": context.get("approved_source_message_id"),
        "source_sha256": context.get("approved_source_sha256"),
    }
    actual = {
        "record_uuid": preview.record_uuid,
        "digest": preview.digest,
        "source_message_id": preview.source_message_id,
        "source_sha256": preview.source_sha256,
    }
    if expected != actual:
        raise ValueError("JD 目标或来源在确认后发生变化，请重新确认。")
    return preview


def _parse_jd(source_text: str, company: str, job_title: str, llm_config_path: Path) -> dict[str, str]:
    parsed = complete_json(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=json.dumps({
            "target_context": {"company": company, "applied_job_title": job_title},
            "pasted_content": source_text,
            "output_schema": OUTPUT_SCHEMA,
        }, ensure_ascii=False),
        config_path=llm_config_path,
        diagnostic_operation="manual_jd_import",
    )
    if not isinstance(parsed, dict):
        raise ResumeLlmError("岗位信息解析未返回有效结果。")
    fields: dict[str, str] = {}
    for name in TEXT_FIELDS:
        value = parsed.get(name, "")
        if value is None:
            value = ""
        if not isinstance(value, str):
            raise ValueError("岗位信息解析结果格式无效。")
        value = value.strip()
        fields[name] = value if len(value) <= 20_000 else ""
    if not any(fields[name] for name in ("responsibilities", "requirements", "bonus", "description")):
        raise ValueError("没有从粘贴内容中识别到可保存的 JD 正文。")
    return fields


def _write_jd_if_unchanged(
    database_path: Path, preview: JDImportPreview, fields: Mapping[str, str],
) -> None:
    match = {
        "company": "", "company_label": preview.company,
        "applied_title": preview.job_title, "matched_title": preview.job_title,
        "status": "matched_manual_upload", "confidence": 1.0,
        **fields, "jd_source": 3,
        "evidence": ["用户在当前会话消息中提供岗位信息；模型仅负责结构化整理"],
        "raw": {},
    }
    with database_session(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = connection.execute(
            "SELECT * FROM applications WHERE record_uuid=? AND is_archived=0",
            (preview.record_uuid,),
        ).fetchone()
        if current is None:
            raise ValueError("目标投递记录已变化，请重新确认。")
        current_dict = dict(current)
        current_snapshot = _snapshot(
            current_dict, preview.source_message_id, preview.source_sha256, preview.source_length,
        )
        if (_fingerprint(current_snapshot) != preview.digest or current_dict.get("jd_source") == 0):
            raise ValueError("目标 JD 在解析期间发生变化，请重新确认。")
        company_key = str(current_dict.get("company_key") or "")
        match["company"] = company_key
        cursor = connection.execute(
            """UPDATE applications SET jd_source=3,jd_description=?,jd_responsibilities=?,
                jd_requirements=?,jd_bonus=?,jd_location=?,jd_project=?,jd_data=?,updated_at=datetime('now')
                WHERE record_uuid=? AND is_archived=0 AND company_key=? AND company=? AND job_title=?""",
            (fields["description"], fields["responsibilities"], fields["requirements"], fields["bonus"],
             fields["location"], fields["project"], json.dumps(match, ensure_ascii=False),
             preview.record_uuid, company_key, str(current_dict.get("company") or ""), preview.job_title),
        )
        if cursor.rowcount != 1:
            raise ValueError("目标投递记录已变化，请重新确认。")
        saved = connection.execute(
            "SELECT jd_source,jd_description,jd_responsibilities,jd_requirements,jd_bonus,jd_location,jd_project,jd_data "
            "FROM applications WHERE record_uuid=? AND is_archived=0", (preview.record_uuid,),
        ).fetchone()
        if saved is None or saved["jd_source"] != 3 or any(
            saved[column] != expected for column, expected in (
                ("jd_description", fields["description"]),
                ("jd_responsibilities", fields["responsibilities"]),
                ("jd_requirements", fields["requirements"]),
                ("jd_bonus", fields["bonus"]),
                ("jd_location", fields["location"]),
                ("jd_project", fields["project"]),
            )
        ):
            raise ValueError("JD 保存结果未通过回读校验。")
        stored_match = json.loads(saved["jd_data"] or "{}")
        if not isinstance(stored_match, dict) or stored_match.get("jd_source") != 3:
            raise ValueError("JD 保存结果未通过回读校验。")


def execute_jd_import(
    args: Mapping[str, Any],
    context: Mapping[str, Any],
    source_text: str,
    llm_config_path: Path,
    privacy_checker: PrivacyChecker,
) -> dict[str, Any]:
    """Parse once, conditionally save, read back, and return metadata only."""
    try:
        normalized = JDImportArgs.model_validate(dict(args))
    except Exception as exc:
        raise ValueError("JD 导入参数无效。") from exc
    database_path_value = context.get("database_path")
    if not isinstance(database_path_value, str) or not database_path_value:
        raise ValueError("本机投递数据库不可用。")
    database_path = Path(database_path_value)
    preview = _approved_preview(normalized, context, source_text, database_path)
    fields = _parse_jd(source_text.strip(), preview.company, preview.job_title, llm_config_path)
    _write_jd_if_unchanged(database_path, preview, fields)
    result = JDImportResult(
        company=preview.company,
        job_title=preview.job_title,
        saved_fields=[name for name in TEXT_FIELDS if fields[name]],
    ).model_dump(mode="json")
    privacy_checker(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return result
