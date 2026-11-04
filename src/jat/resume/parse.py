from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re


@dataclass(frozen=True)
class ResumeProject:
    name: str = ""
    summary: str = ""
    bullets: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    raw_text: str = ""


@dataclass(frozen=True)
class ResumeExperience:
    company: str = ""
    department: str = ""
    role: str = ""
    time_range: str = ""
    location: str = ""
    raw_text: str = ""
    projects: list[ResumeProject] = field(default_factory=list)


@dataclass(frozen=True)
class ResumeEducation:
    school: str = ""
    degree: str = ""
    major: str = ""
    time_range: str = ""
    raw_text: str = ""
    bullets: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ResumeSkillItem:
    category: str = ""
    text: str = ""


@dataclass(frozen=True)
class ParsedResume:
    basic_info: dict[str, object] = field(default_factory=dict)
    internships: list[ResumeExperience] = field(default_factory=list)
    projects: list[ResumeProject] = field(default_factory=list)
    education: list[ResumeEducation] = field(default_factory=list)
    skills: list[ResumeSkillItem] = field(default_factory=list)
    other_sections: list[dict[str, object]] = field(default_factory=list)
    full_text: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


SECTION_ALIASES = {
    "internships": ("实习经历", "工作经历", "实践经历"),
    "projects": ("项目经历", "项目经验"),
    "education": ("教育背景", "教育经历"),
    "skills": ("专业技能", "技能清单", "技术栈"),
}

TIME_RANGE_RE = re.compile(
    r"(?P<range>(?:20\d{2})[./-]\d{1,2}\s*(?:-|–|—|至|~)\s*(?:(?:20\d{2})[./-]\d{1,2}|至今|现在|Present))"
)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?86)?[\s-]*1[3-9]\d[\s-]*\d{4}[\s-]*\d{4}")
LINK_RE = re.compile(r"https?://[^\s)\]]+")


def parse_resume_text(text: str) -> ParsedResume:
    cleaned = _normalize_text(text)
    blocks = _split_top_level_sections(cleaned)
    title, intro_lines = _extract_title_and_intro(blocks.get("header", []))

    return ParsedResume(
        basic_info=_parse_basic_info(title, intro_lines),
        internships=_parse_experiences(blocks.get("internships", [])),
        projects=_parse_projects(blocks.get("projects", [])),
        education=_parse_education(blocks.get("education", [])),
        skills=_parse_skills(blocks.get("skills", [])),
        other_sections=_parse_other_sections(blocks),
        full_text=cleaned,
    )


def _normalize_text(text: str) -> str:
    text = text.replace("\ufeff", "").replace("\u00a0", " ")
    text = re.sub(r"icon:[\w-]+", "", text)
    text = re.sub(r"^:::\s*(?:start|end)?\s*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _split_top_level_sections(text: str) -> dict[str, list[str]]:
    blocks: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.splitlines():
        section = _section_key(line)
        if section:
            current = section
            blocks.setdefault(current, [])
            continue
        blocks.setdefault(current, []).append(line.rstrip())
    return blocks


def _section_key(line: str) -> str | None:
    stripped = line.strip()
    match = re.match(r"^##\s+(.+?)\s*$", stripped)
    title = _strip_markdown(match.group(1)).strip() if match else _plain_section_title(stripped)
    if not title:
        return None
    for key, aliases in SECTION_ALIASES.items():
        if any(alias in title for alias in aliases):
            return key
    return f"other:{title}" if match else None


def _plain_section_title(line: str) -> str:
    """Recognize standalone headings extracted from PDF or plain-text resumes."""
    plain = _strip_markdown(line).strip().strip(":：")
    if not plain or len(plain) > 48:
        return ""
    compact = re.sub(r"\s+", "", plain)
    for aliases in SECTION_ALIASES.values():
        for alias in aliases:
            if compact == alias:
                return alias
            if not compact.startswith(alias):
                continue
            suffix = compact[len(alias):].strip("/|｜·:：-_—()（）")
            if suffix and suffix.isascii() and re.fullmatch(r"[A-Za-z/&_-]+", suffix):
                return plain
    return ""


def _extract_title_and_intro(lines: list[str]) -> tuple[str, list[str]]:
    meaningful = [line.strip() for line in lines if line.strip()]
    if not meaningful:
        return "", []
    title = re.sub(r"^#\s+", "", meaningful[0]).strip()
    return title, meaningful[1:]


def _parse_basic_info(title: str, lines: list[str]) -> dict[str, object]:
    title = _strip_markdown(title)
    name, target_role = _split_name_and_target(title)
    raw = " ".join(lines)
    return {
        "name": name,
        "target_role": target_role,
        "birth_date": _first_match(r"\b(?:19|20)\d{2}[./-]\d{1,2}[./-]\d{1,2}\b", raw),
        "phone": _first_regex(PHONE_RE, raw),
        "emails": _unique(EMAIL_RE.findall(raw)),
        "wechat": _first_match(r"微信号[:：]\s*([A-Za-z0-9_-]+)", raw),
        "availability": _first_match(r"(可[^|｜\n]*到岗[^|｜\n]*)", raw),
        "raw_text": "\n".join(lines),
    }


def _split_name_and_target(title: str) -> tuple[str, str]:
    parts = [part.strip() for part in re.split(r"\s+-\s+|\s+｜\s+|\s+\|\s+", title, maxsplit=1)]
    if len(parts) == 2:
        return parts[0], parts[1]
    return title.strip(), ""


def _parse_experiences(lines: list[str]) -> list[ResumeExperience]:
    entries: list[ResumeExperience] = []
    current_header: list[str] = []
    current_body: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if _looks_like_company_line(stripped) and current_header:
            entries.append(_build_experience(current_header, current_body))
            current_header = [stripped]
            current_body = []
            continue
        if not current_body and len(current_header) < 3:
            current_header.append(stripped)
        else:
            current_body.append(stripped)

    if current_header:
        entries.append(_build_experience(current_header, current_body))
    return [entry for entry in entries if entry.company or entry.role or entry.projects]


def _looks_like_company_line(line: str) -> bool:
    plain = _strip_markdown(line)
    return line.lstrip().startswith("#####") and (" | " in plain or "｜" in plain)


def _build_experience(header: list[str], body: list[str]) -> ResumeExperience:
    plain_header = [_strip_markdown(line).strip() for line in header if _strip_markdown(line).strip()]
    company, department = _split_company_department(plain_header[0] if plain_header else "")
    role = ""
    time_range = ""
    location = ""
    for line in plain_header[1:]:
        found_time = _first_regex(TIME_RANGE_RE, line)
        if found_time:
            time_range = found_time
            location = line.replace(found_time, "").strip(" ,，|｜-/")
        elif not role:
            role = line
    return ResumeExperience(
        company=company,
        department=department,
        role=role,
        time_range=time_range,
        location=location,
        raw_text="\n".join(header + body),
        projects=_parse_projects(body, allow_unnumbered_title=False),
    )


def _split_company_department(line: str) -> tuple[str, str]:
    parts = [part.strip() for part in re.split(r"\s*(?:\||｜)\s*", line, maxsplit=1)]
    if len(parts) == 2:
        return parts[0], parts[1]
    return line.strip(), ""


def _parse_projects(lines: list[str], *, allow_unnumbered_title: bool = True) -> list[ResumeProject]:
    projects: list[ResumeProject] = []
    current_title = ""
    current_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if _looks_like_project_title(stripped, allow_unnumbered_title=allow_unnumbered_title):
            if current_title or current_lines:
                projects.append(_build_project(current_title, current_lines))
            current_title, inline_body = _split_bold_title_line(stripped)
            current_lines = [inline_body] if inline_body else []
        else:
            current_lines.append(stripped)

    if current_title or current_lines:
        projects.append(_build_project(current_title, current_lines))
    return [project for project in projects if project.name or project.bullets or project.summary]


def _looks_like_project_title(line: str, *, allow_unnumbered_title: bool) -> bool:
    if _is_bullet(line):
        return False
    if re.match(r"^\*\*\d+[、.]", line):
        return True
    return allow_unnumbered_title and line.startswith("**") and "**" in line[2:]


def _build_project(title: str, lines: list[str]) -> ResumeProject:
    bullets: list[str] = []
    summary_parts: list[str] = []
    raw_lines = [title, *lines] if title else lines[:]

    for line in lines:
        if _is_bullet(line):
            bullets.append(_strip_bullet(line))
        else:
            summary_parts.append(_strip_markdown(line))

    return ResumeProject(
        name=_strip_project_name(title),
        summary="\n".join(part for part in summary_parts if part).strip(),
        bullets=bullets,
        links=sorted(set(LINK_RE.findall("\n".join(raw_lines)))),
        raw_text="\n".join(raw_lines),
    )


def _strip_project_name(title: str) -> str:
    title = _strip_markdown(title).strip()
    title = re.sub(r"^\d+[、.]\s*", "", title)
    return title.strip()


def _parse_education(lines: list[str]) -> list[ResumeEducation]:
    entries: list[ResumeEducation] = []
    index = 0
    meaningful = [line.strip() for line in lines if line.strip()]
    while index < len(meaningful):
        if not TIME_RANGE_RE.search(_strip_markdown(meaningful[index])):
            index += 1
            continue
        time_range = _first_regex(TIME_RANGE_RE, _strip_markdown(meaningful[index]))
        school = _strip_markdown(meaningful[index + 1]) if index + 1 < len(meaningful) else ""
        major_degree = _strip_markdown(meaningful[index + 2]) if index + 2 < len(meaningful) else ""
        major, degree = _split_major_degree(major_degree)
        raw_lines = meaningful[index : index + 3]
        index += 3
        bullets: list[str] = []
        while index < len(meaningful) and not TIME_RANGE_RE.search(_strip_markdown(meaningful[index])):
            raw_lines.append(meaningful[index])
            if _is_bullet(meaningful[index]):
                bullets.append(_strip_bullet(meaningful[index]))
            index += 1
        entries.append(
            ResumeEducation(
                school=school,
                degree=degree,
                major=major,
                time_range=time_range,
                raw_text="\n".join(raw_lines),
                bullets=bullets,
            )
        )
    return entries


def _split_major_degree(text: str) -> tuple[str, str]:
    parts = [part.strip() for part in re.split(r"\s+-\s+|\s+｜\s+|\s+\|\s+", text, maxsplit=1)]
    if len(parts) == 2:
        return parts[0], parts[1]
    return text.strip(), ""


def _parse_skills(lines: list[str]) -> list[ResumeSkillItem]:
    skills: list[ResumeSkillItem] = []
    for line in lines:
        stripped = line.strip()
        if not _is_bullet(stripped):
            continue
        text = _strip_bullet(stripped)
        match = re.match(r"([^:：]+)[:：]\s*(.+)", text)
        if match:
            skills.append(ResumeSkillItem(category=match.group(1).strip(), text=match.group(2).strip()))
        else:
            skills.append(ResumeSkillItem(text=text))
    return skills


def _parse_other_sections(blocks: dict[str, list[str]]) -> list[dict[str, object]]:
    sections: list[dict[str, object]] = []
    for key, lines in blocks.items():
        if not key.startswith("other:"):
            continue
        sections.append({"title": key.split(":", 1)[1], "raw_text": "\n".join(lines).strip()})
    return sections


def _is_bullet(line: str) -> bool:
    return bool(re.match(r"^\s*(?:[-•]|\*(?!\*)|(?:\d+|[一二三四五六七八九十]+)[、.]|（\d+）)\s*", line))


def _strip_bullet(line: str) -> str:
    line = re.sub(r"^\s*(?:[-•]|\*(?!\*)|(?:\d+|[一二三四五六七八九十]+)[、.]|（\d+）)\s*", "", line)
    return _strip_markdown(line).strip()


def _strip_markdown(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"^#+\s*", "", text)
    return text.strip()


def _split_bold_title_line(line: str) -> tuple[str, str]:
    match = re.match(r"^\*\*(.+?)\*\*\s*(.*)$", line.strip())
    if not match:
        return _strip_markdown(line), ""
    return _strip_markdown(match.group(1)), _strip_markdown(match.group(2))


def _first_match(pattern: str, text: str) -> str:
    match = re.search(pattern, text)
    if not match:
        return ""
    return match.group(1) if match.lastindex else match.group(0)


def _first_regex(pattern: re.Pattern[str], text: str) -> str:
    match = pattern.search(text)
    if not match:
        return ""
    if "range" in pattern.groupindex:
        return match.group("range")
    return match.group(0)


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result
