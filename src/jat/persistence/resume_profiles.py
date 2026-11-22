from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any


from jat.persistence.database import database_session

def save_resume_fill_profile(path: Path, source_resume_id: str, profile: dict[str, Any]) -> dict[str, Any]:
    source_resume_id = str(source_resume_id or "").strip()
    if not source_resume_id or len(source_resume_id) > 120:
        raise ValueError("简历标识无效。")
    serialized = json.dumps(profile, ensure_ascii=False, separators=(",", ":"))
    if len(serialized) > 1_000_000:
        raise ValueError("简历资料过大。")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with database_session(path) as connection:
        connection.execute(
            """INSERT INTO resume_fill_profiles(profile_id,source_resume_id,profile_json,confirmed_at,updated_at)
               VALUES(?,?,?,?,?) ON CONFLICT(source_resume_id) DO UPDATE SET
               profile_json=excluded.profile_json,confirmed_at=excluded.confirmed_at,updated_at=excluded.updated_at""",
            (source_resume_id, source_resume_id, serialized, now, now),
        )
        connection.execute(
            "INSERT INTO app_metadata(key,value) VALUES('active_resume_fill_profile_id',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (source_resume_id,),
        )
    return {
        "profile_id": source_resume_id,
        "source_resume_id": source_resume_id,
        "profile": profile,
        "confirmed_at": now,
        "updated_at": now,
        "confirmed": True,
    }


def migrate_legacy_internships(profile: dict[str, Any]) -> bool:
    """Move explicitly marked internships and merge records duplicated across legacy/current paths."""
    legacy = profile.get("experience")

    def explicitly_internship(row: object) -> bool:
        if not isinstance(row, dict):
            return False
        marker = str(row.get("work_type") or "").strip().casefold()
        if any(negation in marker for negation in ("非实习", "非 internship", "not intern", "non-intern")):
            return False
        return "实习" in marker or "intern" in marker

    moved = [row for row in legacy if explicitly_internship(row)] if isinstance(legacy, list) else []
    current = profile.get("internships")
    if current is not None and not isinstance(current, list):
        return False
    existing = current if isinstance(current, list) else []

    def normalized(item: object) -> str:
        return re.sub(r"\s+", " ", str(item or "")).strip().casefold()

    def record_summary(row: dict[str, Any]) -> str:
        return normalized(row.get("achievements") or row.get("summary"))

    def is_same_record(left: object, right: object) -> bool:
        if not isinstance(left, dict) or not isinstance(right, dict):
            return False
        company = normalized(left.get("company"))
        if not company or company != normalized(right.get("company")):
            return False
        left_role = normalized(left.get("role") or left.get("title"))
        right_role = normalized(right.get("role") or right.get("title"))
        left_summary = record_summary(left)
        right_summary = record_summary(right)
        if left_summary and left_summary == right_summary:
            return not left_role or not right_role or left_role == right_role
        left_time = normalized(left.get("time_range")) or "|".join(
            normalized(left.get(key)) for key in ("start_date", "end_date")
        )
        right_time = normalized(right.get("time_range")) or "|".join(
            normalized(right.get(key)) for key in ("start_date", "end_date")
        )
        return bool(left_role and left_role == right_role and left_time and left_time == right_time)

    merged: list[object] = []
    changed = False
    for row in [*existing, *moved]:
        duplicate = next((item for item in merged if is_same_record(item, row)), None)
        if duplicate is None:
            merged.append(row)
            continue
        changed = True
        if isinstance(duplicate, dict) and isinstance(row, dict):
            for key, item in row.items():
                if not str(duplicate.get(key) or "").strip() and str(item or "").strip():
                    duplicate[key] = item

    if merged != existing or moved:
        profile["internships"] = merged
    if moved and isinstance(legacy, list):
        profile["experience"] = [row for row in legacy if not explicitly_internship(row)]
        changed = True
    return changed


def get_resume_fill_profile(path: Path, source_resume_id: str) -> dict[str, Any] | None:
    with database_session(path) as connection:
        row = connection.execute(
            "SELECT profile_id,source_resume_id,profile_json,confirmed_at,updated_at "
            "FROM resume_fill_profiles WHERE source_resume_id=?",
            (str(source_resume_id or "").strip(),),
        ).fetchone()
    if not row:
        return None
    try:
        profile = json.loads(str(row["profile_json"]))
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(profile, dict):
        return None
    return {
        "profile_id": str(row["profile_id"]),
        "source_resume_id": str(row["source_resume_id"]),
        "profile": profile,
        "confirmed_at": str(row["confirmed_at"]),
        "updated_at": str(row["updated_at"]),
        "confirmed": True,
    }


def get_active_resume_fill_profile(path: Path) -> dict[str, Any] | None:
    with database_session(path) as connection:
        active = connection.execute(
            "SELECT value FROM app_metadata WHERE key='active_resume_fill_profile_id'"
        ).fetchone()
        if not active:
            return None
        row = connection.execute(
            "SELECT profile_id,source_resume_id,profile_json,confirmed_at,updated_at "
            "FROM resume_fill_profiles WHERE profile_id=?",
            (str(active["value"]),),
        ).fetchone()
    if not row:
        return None
    try:
        profile = json.loads(str(row["profile_json"]))
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(profile, dict):
        return None
    return {
        "profile_id": str(row["profile_id"]),
        "source_resume_id": str(row["source_resume_id"]),
        "profile": profile,
        "confirmed_at": str(row["confirmed_at"]),
        "updated_at": str(row["updated_at"]),
        "confirmed": True,
    }


def collect_resume_fill_fields(path: Path, *, source_host: str, fields: list[dict[str, Any]]) -> dict[str, Any]:
    """Append reviewed page fields to the active local resume profile without replacing populated values."""
    normalized_host = str(source_host or "").strip().lower().rstrip(".")[:253]
    try:
        ipaddress.ip_address(normalized_host.strip("[]"))
        valid_host = True
    except ValueError:
        labels = normalized_host.split(".")
        valid_host = bool(normalized_host) and all(
            len(label) <= 63 and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
            for label in labels
        )
    if not valid_host:
        raise ValueError("来源网站无效。")
    if not isinstance(fields, list) or not fields or len(fields) > 200:
        raise ValueError("待保存字段数量无效。")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    allowed_modules = {"basic", "job_intent", "education", "experience", "internships", "projects",
                       "campus_experience", "language_skills", "computer_skills", "certificates", "family_members",
                       "awards", "publications", "patents", "portfolio", "competitions", "skills",
                       "self_evaluation", "hobbies", "other"}
    record_modules = {"education", "experience", "internships", "projects", "campus_experience",
                      "language_skills", "computer_skills", "certificates", "family_members", "awards",
                      "publications", "patents", "portfolio", "competitions", "skills"}
    saved = skipped = 0
    results: list[dict[str, Any]] = []
    with database_session(path) as connection:
        # Serialize read/merge/write so concurrent helper requests cannot both
        # base a whole-profile update on the same stale JSON snapshot.
        connection.execute("BEGIN IMMEDIATE")
        active = connection.execute(
            "SELECT value FROM app_metadata WHERE key='active_resume_fill_profile_id'"
        ).fetchone()
        if not active:
            raise ValueError("Dashboard 尚未保存简历资料。")
        row = connection.execute(
            "SELECT profile_id,source_resume_id,profile_json,confirmed_at,updated_at "
            "FROM resume_fill_profiles WHERE profile_id=?", (str(active["value"]),)
        ).fetchone()
        if not row:
            raise ValueError("当前简历资料不存在，请在 Dashboard 重新确认资料。")
        try:
            profile = json.loads(str(row["profile_json"]))
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("当前简历资料无法读取。") from exc
        if not isinstance(profile, dict):
            raise ValueError("当前简历资料格式无效。")
        extra = profile.setdefault("application_extra", {})
        if not isinstance(extra, dict):
            extra = {}
            profile["application_extra"] = extra
        custom = extra.setdefault("custom_fields", {})
        if not isinstance(custom, dict):
            custom = {}
            extra["custom_fields"] = custom
        existing: dict[str, str] = {}
        for field_id, field in custom.items():
            if not isinstance(field, dict):
                continue
            signature = _collected_field_signature(field.get("label"), field.get("module"), field.get("scope"), field.get("record_index"), field.get("source_section"))
            if signature:
                existing[signature] = str(field_id)
            legacy_signature = _collected_field_signature(
                field.get("label"), field.get("module"), field.get("scope"), field.get("record_index"), "",
            )
            # Older records used a sectionless signature. Recognize that form
            # only when the stored ID proves it was generated by that scheme.
            if legacy_signature and str(field_id) == hashlib.sha256(legacy_signature.encode("utf-8")).hexdigest()[:24]:
                existing[legacy_signature] = str(field_id)
        for index, item in enumerate(fields):
            if not isinstance(item, dict):
                results.append({"index": index, "status": "error", "reason": "字段格式无效"})
                continue
            if not isinstance(item.get("label"), str) or not isinstance(item.get("value"), str):
                results.append({"index": index, "status": "error", "reason": "字段名称或值格式无效"})
                continue
            label = item["label"].strip()[:100]
            value = item["value"].strip()[:5000]
            raw_section = item.get("section", item.get("source_section", ""))
            if raw_section is not None and not isinstance(raw_section, str):
                results.append({"index": index, "status": "error", "reason": "来源区块格式无效"})
                continue
            source_section = str(raw_section or "").strip()[:100]
            frame_host = str(item.get("frameHost") or item.get("frame_host") or "").strip().lower()[:253]
            if frame_host and not re.fullmatch(r"[a-z0-9.-]+", frame_host):
                results.append({"index": index, "status": "error", "reason": "来源页面标识无效"})
                continue
            module = str(item.get("module") or "other").strip().lower()
            if module not in allowed_modules:
                results.append({"index": index, "status": "error", "reason": "资料模块不受支持"})
                continue
            requested_scope = item.get("scope")
            if requested_scope not in (None, "", "module", "record"):
                results.append({"index": index, "status": "error", "reason": "字段范围无效"})
                continue
            scope = "record" if requested_scope == "record" or (requested_scope in (None, "") and module in record_modules) else "module"
            raw_index = item.get("recordIndex", item.get("record_index", 0))
            if isinstance(raw_index, bool):
                results.append({"index": index, "status": "error", "reason": "记录序号无效"})
                continue
            try:
                record_index = int(raw_index) if scope == "record" else 0
            except (TypeError, ValueError):
                results.append({"index": index, "status": "error", "reason": "记录序号无效"})
                continue
            if scope == "record" and (record_index < 0 or record_index > 29):
                results.append({"index": index, "status": "error", "reason": "记录序号超出范围"})
                continue
            if not label or not value:
                skipped += 1
                results.append({"index": index, "status": "skipped", "reason": "字段名称或值为空"})
                continue
            signature = _collected_field_signature(label, module, scope, record_index, source_section)
            legacy_signature = _collected_field_signature(label, module, scope, record_index, "")
            # Preserve legacy matching for sectionless inputs only. A sectioned
            # input must not collapse into an older sectionless field because
            # that row could belong to a different page section.
            field_id = existing.get(signature)
            if not field_id and not source_section:
                field_id = existing.get(legacy_signature)
            if field_id:
                current = custom.get(field_id)
                if isinstance(current, dict) and not str(current.get("value") or "").strip():
                    current.update({"label": label, "value": value, "module": module, "scope": scope,
                                    "record_index": record_index, "source_host": normalized_host, "source_section": source_section,
                                    "collected_at": now})
                    if frame_host:
                        current["source_frame_host"] = frame_host
                    saved += 1
                    results.append({"index": index, "status": "saved", "reason": "补全了已有空字段", "field_id": field_id})
                else:
                    skipped += 1
                    results.append({"index": index, "status": "skipped", "reason": "相同字段已有资料", "field_id": field_id})
                continue
            if len(custom) >= 80:
                skipped += 1
                results.append({"index": index, "status": "skipped", "reason": "自定义资料数量已达上限"})
                continue
            field_id = hashlib.sha256(signature.encode("utf-8")).hexdigest()[:24]
            custom[field_id] = {"label": label, "value": value, "module": module, "scope": scope,
                                "record_index": record_index, "values": {},
                                "source_host": normalized_host, "source_section": source_section, "collected_at": now}
            if frame_host:
                custom[field_id]["source_frame_host"] = frame_host
            existing[signature] = field_id
            saved += 1
            results.append({"index": index, "status": "saved", "reason": "已新增资料", "field_id": field_id})
        if saved:
            serialized = json.dumps(profile, ensure_ascii=False, separators=(",", ":"))
            if len(serialized) > 1_000_000:
                for result in results:
                    if result["status"] == "saved":
                        result["status"] = "error"
                        result["reason"] = "资料总量超限，本次未保存"
                        result.pop("field_id", None)
                saved = 0
            else:
                connection.execute(
                    "UPDATE resume_fill_profiles SET profile_json=?,confirmed_at=?,updated_at=? WHERE profile_id=?",
                    (serialized, now, now, str(row["profile_id"])),
                )
    return {"saved": saved, "skipped": skipped, "results": results, "profile": get_active_resume_fill_profile(path)}


def _collected_field_signature(label: object, module: object, scope: object, record_index: object, source_section: object = "") -> str:
    normalized_label = re.sub(r"[\s\u3000：:()（）]+", "", str(label or "")).casefold()
    if not normalized_label:
        return ""
    normalized_module = str(module or "other").strip().lower()
    normalized_scope = "record" if scope == "record" else "module"
    try:
        index = max(0, int(record_index or 0)) if normalized_scope == "record" else 0
    except (TypeError, ValueError):
        index = 0
    base = f"{normalized_module}|{normalized_scope}|{index}|{normalized_label}"
    normalized_section = unicodedata.normalize("NFKC", str(source_section or "")).casefold()
    normalized_section = re.sub(r"[\W_]+", "", normalized_section, flags=re.UNICODE)
    return f"{base}|section:{normalized_section}" if normalized_section else base


