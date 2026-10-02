from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import re
from pathlib import Path
from typing import Callable

from job_excel.resume_jd import JobDigest, digest_for_llm, find_job_digest, read_job_digests
from job_excel.resume_llm import complete_json
from job_excel.resume_prompts import JD_CATEGORY_SYSTEM_PROMPT, JD_CATEGORY_USER_PROMPT


PRESET_CATEGORIES = [
    {"id": "ai_full_stack", "label": "AI 全栈"},
    {"id": "ai_agent", "label": "AI Agent"},
    {"id": "backend", "label": "后端开发"},
    {"id": "client_cross_platform", "label": "客户端/跨端"},
    {"id": "data_algorithm", "label": "数据/算法"},
    {"id": "other", "label": "其他"},
]


@dataclass(frozen=True)
class JdCategory:
    id: str
    label: str
    summary: str
    common_requirements: list[str] = field(default_factory=list)
    representative_job_keys: list[str] = field(default_factory=list)
    job_keys: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


CategoryLlm = Callable[[list[dict[str, object]]], dict[str, object]]


def read_jd_categories(path: Path) -> list[JdCategory]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return []
    return [category for item in data if isinstance(item, dict) if (category := _category_from_dict(item))]


def write_jd_categories(path: Path, categories: list[JdCategory]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([category.to_dict() for category in categories], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def regenerate_jd_categories(
    *,
    jd_matches_path: Path,
    categories_path: Path,
    llm_config_path: Path | None = None,
    llm: CategoryLlm | None = None,
) -> list[JdCategory]:
    jobs = read_job_digests(jd_matches_path)
    if not jobs:
        write_jd_categories(categories_path, [])
        return []
    generated = llm([digest_for_llm(job) for job in jobs]) if llm else _generate_with_llm(
        [digest_for_llm(job) for job in jobs],
        llm_config_path=llm_config_path,
    )
    categories = normalize_categories(generated, jobs)
    write_jd_categories(categories_path, categories)
    return categories


def category_payload(category: JdCategory, jobs: list[JobDigest]) -> dict[str, object]:
    category_jobs = [job for key in category.job_keys if (job := find_job_digest(jobs, key))]
    return {
        **category.to_dict(),
        "jd_count": len(category_jobs),
        "representative_jds": [
            {
                "job_key": job.job_key,
                "company": job.company,
                "job_title": job.job_title,
                "location": job.location,
            }
            for job in category_jobs
            if job.job_key in set(category.representative_job_keys)
        ],
        "all_jds": [
            {
                "job_key": job.job_key,
                "company": job.company,
                "job_title": job.job_title,
                "location": job.location,
            }
            for job in category_jobs
        ],
    }


def normalize_categories(data: dict[str, object], jobs: list[JobDigest]) -> list[JdCategory]:
    raw_categories = data.get("categories")
    if not isinstance(raw_categories, list):
        raw_categories = []
    known_keys = [job.job_key for job in jobs]
    known_key_set = {_normalize_key(key): key for key in known_keys}
    assigned: set[str] = set()
    categories: list[JdCategory] = []
    preset_by_id = {item["id"]: item["label"] for item in PRESET_CATEGORIES}
    for index, item in enumerate(raw_categories, start=1):
        if not isinstance(item, dict):
            continue
        category_id = _text(item.get("id"))
        if category_id and category_id not in preset_by_id:
            continue
        job_keys = [_known_key(key, known_key_set) for key in _string_list(item.get("job_keys"))]
        job_keys = [key for key in job_keys if key and key not in assigned]
        if not job_keys:
            continue
        assigned.update(job_keys)
        representative = [_known_key(key, known_key_set) for key in _string_list(item.get("representative_job_keys"))]
        representative = [key for key in representative if key in job_keys] or job_keys[: min(3, len(job_keys))]
        label = preset_by_id.get(category_id) or _text(item.get("label")) or f"岗位类型 {index}"
        categories.append(
            JdCategory(
                id=category_id or _slug(label, index),
                label=label,
                summary=_text(item.get("summary")),
                common_requirements=_string_list(item.get("common_requirements")),
                representative_job_keys=representative,
                job_keys=job_keys,
            )
        )

    missing = [key for key in known_keys if key not in assigned]
    if missing:
        existing_other = next((category for category in categories if category.id == "other"), None)
        if existing_other:
            categories = [
                (
                    JdCategory(
                        id=category.id,
                        label=category.label,
                        summary=category.summary,
                        common_requirements=category.common_requirements,
                        representative_job_keys=category.representative_job_keys or missing[: min(3, len(missing))],
                        job_keys=[*category.job_keys, *missing],
                    )
                    if category.id == "other"
                    else category
                )
                for category in categories
            ]
        else:
            categories.append(
                JdCategory(
                    id="other",
                    label="其他",
                    summary="模型未能归入其他方向的岗位。",
                    common_requirements=[],
                    representative_job_keys=missing[: min(3, len(missing))],
                    job_keys=missing,
                )
            )
    return categories


def _generate_with_llm(jobs: list[dict[str, object]], *, llm_config_path: Path | None) -> dict[str, object]:
    return complete_json(
        system_prompt=JD_CATEGORY_SYSTEM_PROMPT,
        user_prompt=JD_CATEGORY_USER_PROMPT.format(
            category_options_json=json.dumps(PRESET_CATEGORIES, ensure_ascii=False, indent=2),
            jobs_json=json.dumps(jobs, ensure_ascii=False, indent=2),
        ),
        config_path=llm_config_path,
    )


def _category_from_dict(item: dict[str, object]) -> JdCategory | None:
    category_id = _text(item.get("id"))
    label = _text(item.get("label"))
    if not category_id or not label:
        return None
    return JdCategory(
        id=category_id,
        label=label,
        summary=_text(item.get("summary")),
        common_requirements=_string_list(item.get("common_requirements")),
        representative_job_keys=_string_list(item.get("representative_job_keys")),
        job_keys=_string_list(item.get("job_keys")),
    )


def _known_key(value: str, known_key_set: dict[str, str]) -> str:
    return known_key_set.get(_normalize_key(value), "")


def _normalize_key(value: str) -> str:
    return re.sub(r"\s+", "", value).lower()


def _slug(value: str, index: int) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_]+", "_", value.strip().lower()).strip("_")
    return slug or f"category_{index}"


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_text(item) for item in value if _text(item)]


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()
