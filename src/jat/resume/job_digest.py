from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import re
from pathlib import Path


@dataclass(frozen=True)
class JobDigest:
    job_key: str
    company: str
    job_title: str
    location: str = ""
    department: str = ""
    project: str = ""
    responsibilities: str = ""
    requirements: str = ""
    bonus: str = ""
    description: str = ""
    job_url: str = ""

    @property
    def raw_text(self) -> str:
        parts = [
            f"公司：{self.company}",
            f"岗位：{self.job_title}",
            f"地点：{self.location}" if self.location else "",
            f"部门：{self.department}" if self.department else "",
            f"招聘项目：{self.project}" if self.project else "",
            f"职责：\n{self.responsibilities}" if self.responsibilities else "",
            f"要求：\n{self.requirements}" if self.requirements else "",
            f"加分项：\n{self.bonus}" if self.bonus else "",
            f"描述：\n{self.description}" if self.description else "",
        ]
        return "\n\n".join(part for part in parts if part)

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["raw_text"] = self.raw_text
        return data


def read_job_digests(path: Path) -> list[JobDigest]:
    if not path.exists():
        return []
    if path.suffix.lower() in {".sqlite", ".sqlite3", ".db"}:
        from jat.storage import applications_as_matches
        data = applications_as_matches(path)
        return [build_job_digest(item) for item in data]
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return []
    return [build_job_digest(item) for item in data if isinstance(item, dict)]


def build_job_digest(item: dict[str, object]) -> JobDigest:
    company = _text(item.get("company_label")) or _text(item.get("company"))
    job_title = _text(item.get("applied_title")) or _text(item.get("matched_title"))
    return JobDigest(
        job_key=make_job_key(company, job_title),
        company=company,
        job_title=job_title,
        location=_text(item.get("location")),
        department=_text(item.get("department")),
        project=_text(item.get("project")),
        responsibilities=_text(item.get("responsibilities")),
        requirements=_text(item.get("requirements")),
        bonus=_text(item.get("bonus")),
        description=_text(item.get("description")),
        job_url=_text(item.get("job_url")),
    )


def make_job_key(company: str, job_title: str) -> str:
    return f"{company.strip()}|{job_title.strip()}"


def find_job_digest(jobs: list[JobDigest], job_key: str) -> JobDigest | None:
    normalized_key = _normalize_key(job_key)
    for job in jobs:
        if _normalize_key(job.job_key) == normalized_key:
            return job
    return None


def digest_for_llm(job: JobDigest, *, max_chars: int = 1800) -> dict[str, object]:
    raw_text = job.raw_text
    if len(raw_text) > max_chars:
        raw_text = raw_text[:max_chars].rstrip() + "..."
    return {
        "job_key": job.job_key,
        "company": job.company,
        "job_title": job.job_title,
        "location": job.location,
        "department": job.department,
        "project": job.project,
        "text": raw_text,
    }


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _normalize_key(value: str) -> str:
    return re.sub(r"\s+", "", value).lower()
