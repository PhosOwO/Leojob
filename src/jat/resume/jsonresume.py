"""Import and export for the JSON Resume open standard (jsonresume.org).

Reactive Resume imports and exports this schema, as does most of the resume
tooling ecosystem; supporting it here means a resume built there can be brought
into this tracker's analysis pipeline, and an analyzed resume can be taken out
into any standard tool. Export maps a parsed resume onto the standard's fields;
import maps it back onto the markdown layout the tracker's parser expects.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from jat.resume.parse import ParsedResume, parse_resume_text


_DATE_SIDE_RE = re.compile(r"(20\d{2})[./-](\d{1,2})")
_RANGE_RE = re.compile(
    r"(?P<start>(?:20\d{2})[./-]\d{1,2})\s*(?:-|–|—|至|~)\s*(?P<end>(?:20\d{2})[./-]\d{1,2}|至今|现在|Present)"
)
_SKILL_SPLIT_RE = re.compile(r"[、，,;；/]| {2}")


def _month_to_iso(text: str) -> str:
    match = _DATE_SIDE_RE.search(text)
    if not match:
        return ""
    return f"{match.group(1)}-{int(match.group(2)):02d}"


def _iso_to_month(text: str) -> str:
    match = re.search(r"(20\d{2})[-/.](\d{1,2})", str(text or ""))
    if not match:
        return ""
    return f"{match.group(1)}.{int(match.group(2)):02d}"


def _range_to_parts(time_range: str) -> tuple[str, str | None]:
    match = _RANGE_RE.search(time_range)
    if not match:
        return "", None
    start = _month_to_iso(match.group("start"))
    end_text = match.group("end")
    if end_text in {"至今", "现在", "Present", ""}:
        return start, None
    return start, _month_to_iso(end_text)


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [_text(item) for item in value if _text(item)]
    if _text(value):
        return [_text(value)]
    return []


def parsed_resume_to_json_resume(resume: ParsedResume) -> dict[str, object]:
    """Map a parsed resume onto the JSON Resume schema."""
    basic = resume.basic_info
    basics: dict[str, object] = {
        "name": _text(basic.get("name")),
        "label": _text(basic.get("target_role")),
    }
    emails = list(basic.get("emails") or [])
    if emails:
        basics["email"] = emails[0]
    phone = _text(basic.get("phone"))
    if phone:
        basics["phone"] = phone
    if basic.get("availability"):
        basics["summary"] = _text(basic.get("availability"))

    work: list[dict[str, object]] = []
    for exp in resume.internships:
        entry: dict[str, object] = {"company": exp.company}
        if exp.department:
            entry["position"] = f"{exp.role}（{exp.department}）" if exp.role else exp.department
        elif exp.role:
            entry["position"] = exp.role
        start, end = _range_to_parts(exp.time_range)
        if start:
            entry["startDate"] = start
            if end:
                entry["endDate"] = end
        highlights = [bullet for project in exp.projects for bullet in project.bullets]
        if highlights:
            entry["highlights"] = highlights
        work.append(entry)

    projects: list[dict[str, object]] = []
    for project in resume.projects:
        item: dict[str, object] = {"name": project.name}
        if project.summary:
            item["description"] = project.summary
        if project.bullets:
            item["highlights"] = list(project.bullets)
        if project.links:
            item["url"] = project.links[0]
        projects.append(item)

    education: list[dict[str, object]] = []
    for edu in resume.education:
        entry = {"institution": edu.school}
        if edu.major:
            entry["area"] = edu.major
        if edu.degree:
            entry["studyType"] = edu.degree
        start, end = _range_to_parts(edu.time_range)
        if start:
            entry["startDate"] = start
            if end:
                entry["endDate"] = end
        if edu.bullets:
            entry["courses"] = list(edu.bullets)
        education.append(entry)

    skills: list[dict[str, object]] = []
    for item in resume.skills:
        keywords = [part for part in _SKILL_SPLIT_RE.split(item.text) if part]
        if not keywords and not item.category:
            continue
        skills.append({"name": item.category or "技能", "keywords": keywords or [item.text]})

    result: dict[str, object] = {"basics": basics}
    if work:
        result["work"] = work
    if projects:
        result["projects"] = projects
    if education:
        result["education"] = education
    if skills:
        result["skills"] = skills
    return result


def resume_text_to_json_resume(resume_text: str) -> dict[str, object]:
    return parsed_resume_to_json_resume(parse_resume_text(resume_text))


def json_resume_to_markdown(data: dict[str, object]) -> str:
    """Render JSON Resume data as the markdown layout this tracker's parser expects."""
    if not isinstance(data, dict):
        raise ValueError("JSON Resume 根节点必须是对象。")
    basics = data.get("basics") if isinstance(data.get("basics"), dict) else {}
    lines: list[str] = []

    header_parts = [_text(basics.get("name")) or "未命名"]
    label = _text(basics.get("label"))
    title = f"{header_parts[0]} - {label}" if label else header_parts[0]
    lines.append(f"# {title}")
    contact: list[str] = []
    for key in ("phone", "email"):
        if _text(basics.get(key)):
            contact.append(_text(basics.get(key)))
    location = basics.get("location") if isinstance(basics.get("location"), dict) else {}
    city = " ".join(
        part for part in (_text(location.get("city")), _text(location.get("region"))) if part
    )
    if city:
        contact.append(city)
    for profile in _string_list_safe(basics.get("profiles")):
        url = _text(profile.get("url"))
        if url:
            contact.append(url)
    if contact:
        lines.append(" | ".join(contact))
    summary = _text(basics.get("summary"))
    if summary:
        lines.append(summary)

    education = _entries(data.get("education"))
    if education:
        lines.append("")
        lines.append("## 教育背景")
        for entry in education:
            lines.extend(_education_markdown(entry))

    experience = _entries(data.get("work")) + _entries(data.get("volunteer"))
    if experience:
        lines.append("")
        lines.append("## 实习经历")
        for entry in experience:
            lines.extend(_experience_markdown(entry))

    projects = _entries(data.get("projects"))
    if projects:
        lines.append("")
        lines.append("## 项目经历")
        for index, entry in enumerate(projects, start=1):
            lines.extend(_project_markdown(entry, index))

    skills = _entries(data.get("skills"))
    if skills:
        lines.append("")
        lines.append("## 专业技能")
        for entry in skills:
            name = _text(entry.get("name"))
            keywords = _string_list(entry.get("keywords"))
            text = "、".join(keywords) if keywords else _text(entry.get("level"))
            if name and text:
                lines.append(f"- {name}：{text}")
            elif name or text:
                lines.append(f"- {name or text}")

    extras = [
        ("awards", "获奖经历"),
        ("publications", "发表著作"),
        ("languages", "语言能力"),
        ("interests", "个人兴趣"),
    ]
    for key, heading in extras:
        entries = _entries(data.get(key))
        if not entries:
            continue
        lines.append("")
        lines.append(f"## {heading}")
        for entry in entries:
            parts = [_text(entry.get(field)) for field in ("name", "title", "language", "fluency") if _text(entry.get(field))]
            if parts:
                lines.append(f"- {parts[0]}" + (f"：{'、'.join(parts[1:])}" if len(parts) > 1 else ""))

    return "\n".join(lines).strip() + "\n"


def _entries(value: Any) -> list[dict[str, object]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def _string_list_safe(value: Any) -> list[dict[str, object]]:
    return _entries(value)


def _period_line(entry: dict[str, object]) -> str:
    start = _iso_to_month(_text(entry.get("startDate")))
    end = _iso_to_month(_text(entry.get("endDate")))
    if not start:
        return ""
    return f"{start} - {end if end else '至今'}"


def _education_markdown(entry: dict[str, object]) -> list[str]:
    lines: list[str] = []
    period = _period_line(entry)
    if period:
        lines.append(period)
    lines.append(_text(entry.get("institution")) or "学校")
    study = " - ".join(
        part for part in (_text(entry.get("area")), _text(entry.get("studyType"))) if part
    )
    if study:
        lines.append(study)
    for course in _string_list(entry.get("courses")):
        lines.append(f"- {course}")
    lines.append("")
    return lines


def _experience_markdown(entry: dict[str, object]) -> list[str]:
    lines: list[str] = []
    company = _text(entry.get("company")) or _text(entry.get("organization")) or "公司"
    position = _text(entry.get("position"))
    header = f"##### {company} | {position}" if position else f"##### {company} | "
    lines.append(header)
    period = _period_line(entry)
    if period:
        lines.append(period)
    summary = _text(entry.get("summary"))
    if summary:
        lines.append(summary)
    for highlight in _string_list(entry.get("highlights")):
        lines.append(f"- {highlight}")
    lines.append("")
    return lines


def _project_markdown(entry: dict[str, object], index: int) -> list[str]:
    lines: list[str] = [f"**{index}、{_text(entry.get('name')) or f'项目 {index}'}**"]
    description = _text(entry.get("description"))
    if description:
        lines.append(description)
    for highlight in _string_list(entry.get("highlights")):
        lines.append(f"- {highlight}")
    url = _text(entry.get("url"))
    if url:
        lines.append(url)
    lines.append("")
    return lines


def load_json_resume_file(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"文件不是合法 JSON：{path.name}") from exc
    if not isinstance(data, dict):
        raise ValueError("JSON Resume 根节点必须是对象。")
    return data
