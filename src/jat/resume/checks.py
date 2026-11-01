"""Deterministic local resume checks with a weighted score.

Ported from Reactive Resume's ATS check engine (MIT licensed) and adapted to the
markdown resumes this tracker parses: there is no PDF text layer here, so its
parseability and layout categories become a "basics" category over the header,
target role and overall volume instead. Writing advice follows its rule that
content findings are tips and never move the score — how a reader reacts to a
bullet is preference, not something software can grade.

Score model, kept from the original:

- warnings are charged once per code, however many times they fired, so nine
  malformed dates do not punish a resume nine times for one habit;
- blockers put a hard ceiling on the total: a resume with no name cannot average
  its way to a respectable score on the strength of its sections;
- the score is an integer, and tips are counted nowhere.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from datetime import date

from jat.resume.parse import ParsedResume, parse_resume_text


CATEGORY_WEIGHTS = {"contact": 25, "basics": 25, "dates": 20, "sections": 30}

BLOCKER_CATEGORY_PENALTY = 60

WARN_DEDUCTIONS = {
    "MISSING_EMAIL": 10,
    "MISSING_PHONE": 5,
    "NO_TARGET_ROLE": 10,
    "THIN_RESUME": 15,
    "UNRECOGNIZED_LAYOUT": 10,
    "NO_DATES_FOUND": 10,
    "FEW_DATE_RANGES": 5,
    "REVERSED_DATE_RANGE": 10,
    "FUTURE_DATED_ENTRY": 10,
    "MIXED_DATE_FORMATS": 5,
    "ROLE_WITHOUT_DETAILS": 10,
    "EMPTY_SKILLS_SECTION": 10,
}

BLOCKER_CAPS = {
    "MISSING_NAME": 40,
    "NO_EXPERIENCE_NOR_PROJECTS": 25,
}

# Every number the checks fire on, in one place: a threshold that turns out to be
# wrong should be a one-line change with a test beside it.
MIN_DATE_RANGES = 2
MIN_UNITS = 150  # latin words + CJK characters across the whole resume
QUANTIFIED_BULLET_SHARE = 0.2
MIN_BULLETS_FOR_ADVICE = 4
LONG_BULLET_UNITS = 80  # ~80 CJK chars, or ~80 latin words, or any mix
MIN_SECTION_BULLET_CHARS = 40

_DATE_SIDE_RE = re.compile(r"(?P<year>20\d{2})[./-](?P<month>\d{1,2})")
_BULLET_LINE_RE = re.compile(r"^\s*(?:[-•]|\*(?!\*)|(?:\d+|[一二三四五六七八九十]+)[、.]|（\d+）)\s*")
_CJK_COUNT_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")
_DIGIT_RE = re.compile(r"\d")


@dataclass(frozen=True)
class CheckFinding:
    code: str
    severity: str  # blocker | warning | tip
    category: str
    title: str
    body: str
    anchor_id: str = ""
    params: dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "severity": self.severity,
            "category": self.category,
            "title": self.title,
            "body": self.body,
            "anchor_id": self.anchor_id,
            "params": self.params,
        }


@dataclass(frozen=True)
class CategoryScore:
    category: str
    score: int
    weight: int
    applicable: int
    passed: int
    skipped: int


@dataclass(frozen=True)
class ResumeCheckReport:
    score: int
    categories: list[CategoryScore]
    findings: list[CheckFinding]
    capped_by: list[str]
    applicable_checks: int
    passed_checks: int
    skipped_checks: int

    def to_dict(self) -> dict[str, object]:
        return {
            "score": self.score,
            "categories": [
                {
                    "category": entry.category,
                    "score": entry.score,
                    "weight": entry.weight,
                    "applicable": entry.applicable,
                    "passed": entry.passed,
                    "skipped": entry.skipped,
                }
                for entry in self.categories
            ],
            "findings": [finding.to_dict() for finding in self.findings],
            "capped_by": self.capped_by,
            "applicable_checks": self.applicable_checks,
            "passed_checks": self.passed_checks,
            "skipped_checks": self.skipped_checks,
        }


def _unit_count(text: str) -> int:
    return len(_CJK_COUNT_RE.findall(text)) + len(_LATIN_WORD_RE.findall(text))


def _bullet_bodies(resume_text: str) -> list[str]:
    bodies: list[str] = []
    for line in resume_text.splitlines():
        if not _BULLET_LINE_RE.match(line):
            continue
        body = _strip_markdown(_BULLET_LINE_RE.sub("", line).strip())
        if body:
            bodies.append(body)
    return bodies


def _strip_markdown(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    return text.strip()


def _parse_period(text: str) -> tuple[tuple[int, int] | None, tuple[int, int] | None, str | None]:
    """Parse a time range into ((start), (end)) year-month pairs plus its separator style."""
    sides = _DATE_SIDE_RE.findall(text)
    style = None
    separator = re.search(r"20\d{2}([./-])\d{1,2}", text)
    if separator:
        style = separator.group(1)
    if not sides:
        return None, None, style
    start = (int(sides[0][0]), int(sides[0][1]))
    end = (int(sides[1][0]), int(sides[1][1])) if len(sides) > 1 else None
    return start, end, style


def _anchor_map(resume: ParsedResume) -> list[tuple[str, str, str]]:
    """(anchor_id, title, raw_text) triples for locating findings, mirroring review sections."""
    pairs: list[tuple[str, str, str]] = []
    if resume.basic_info.get("raw_text"):
        pairs.append(("basic:info", str(resume.basic_info.get("target_role") or "基本信息"),
                      str(resume.basic_info.get("raw_text") or "")))
    for index, exp in enumerate(resume.internships, start=1):
        anchor = f"internship:{index}"
        for project_index, project in enumerate(exp.projects, start=1):
            pairs.append((f"internship:{index}:project:{project_index}", project.name, project.raw_text))
        if not exp.projects:
            pairs.append((anchor, exp.company, exp.raw_text))
    for index, project in enumerate(resume.projects, start=1):
        pairs.append((f"project:{index}", project.name, project.raw_text))
    for index, education in enumerate(resume.education, start=1):
        pairs.append((f"education:{index}", education.school, education.raw_text))
    for index, other in enumerate(resume.other_sections, start=1):
        if isinstance(other, dict):
            pairs.append((f"other:{index}", str(other.get("title") or ""), str(other.get("raw_text") or "")))
    return pairs


def _anchor_for_text(pairs: list[tuple[str, str, str]], needle: str) -> str:
    for anchor_id, _title, raw_text in pairs:
        if needle and needle in raw_text:
            return anchor_id
    return ""


def _contact_findings(resume: ParsedResume) -> list[CheckFinding]:
    findings: list[CheckFinding] = []
    basic = resume.basic_info
    header_anchor = "basic:info" if basic.get("raw_text") else ""
    if not str(basic.get("name") or "").strip():
        findings.append(CheckFinding(
            "MISSING_NAME", "blocker", "contact", "缺少姓名",
            "系统按页面顶部的姓名归档候选人；解析器没有在标题里找到姓名。",
            anchor_id=header_anchor,
        ))
    if not basic.get("emails"):
        findings.append(CheckFinding(
            "MISSING_EMAIL", "warning", "contact", "缺少邮箱",
            "多数投递系统以邮箱作为候选人的唯一标识。",
            anchor_id=header_anchor,
        ))
    if not str(basic.get("phone") or "").strip():
        findings.append(CheckFinding(
            "MISSING_PHONE", "warning", "contact", "缺少电话",
            "部分系统在投递前会要求填写电话。",
            anchor_id=header_anchor,
        ))
    return findings


def _basics_findings(resume: ParsedResume, resume_text: str) -> list[CheckFinding]:
    findings: list[CheckFinding] = []
    basic = resume.basic_info
    header_anchor = "basic:info" if basic.get("raw_text") else ""
    if not str(basic.get("target_role") or "").strip():
        findings.append(CheckFinding(
            "NO_TARGET_ROLE", "warning", "basics", "缺少求职方向",
            "标题里没有目标岗位；写明方向能让筛选系统按岗位建立索引。",
            anchor_id=header_anchor,
        ))
    units = _unit_count(resume_text)
    if units < MIN_UNITS:
        findings.append(CheckFinding(
            "THIN_RESUME", "warning", "basics", "简历内容过薄",
            f"全文约 {units} 个字/词，低于 {MIN_UNITS}；内容太薄通常意味着经历没有展开。",
        ))
    if not resume.internships and not resume.projects and not resume.education and not resume.skills:
        findings.append(CheckFinding(
            "UNRECOGNIZED_LAYOUT", "warning", "basics", "没有识别出标准段落",
            "解析器没有识别出实习、项目、教育或技能段落；请用「## 段落标题」组织简历。",
        ))
    return findings


def _dates_findings(resume: ParsedResume, pairs: list[tuple[str, str, str]], today: date) -> list[CheckFinding]:
    findings: list[CheckFinding] = []
    ranges: list[tuple[str, str]] = []
    for exp in resume.internships:
        if exp.time_range:
            ranges.append((exp.time_range, exp.raw_text))
    for education in resume.education:
        if education.time_range:
            ranges.append((education.time_range, education.raw_text))

    if not ranges:
        findings.append(CheckFinding("NO_DATES_FOUND", "warning", "dates", "没有找到时间段",
                                     "系统依靠时间段把经历放到时间线上；没有日期的经历无法排序。"))
        return findings
    if len(ranges) < MIN_DATE_RANGES:
        findings.append(CheckFinding(
            "FEW_DATE_RANGES", "warning", "dates", "时间段过少",
            f"只找到 {len(ranges)} 段时间信息；完整的简历通常至少有 {MIN_DATE_RANGES} 段（经历与教育各一）。",
            params={"found": len(ranges)},
        ))

    styles: dict[str, int] = {}
    for time_range, raw_text in ranges:
        start, end, style = _parse_period(time_range)
        if style:
            styles[style] = styles.get(style, 0) + 1
        if start and end and start > end:
            findings.append(CheckFinding(
                "REVERSED_DATE_RANGE", "warning", "dates", "时间段颠倒",
                f"「{time_range}」的结束早于开始。",
                anchor_id=_anchor_for_text(pairs, raw_text.splitlines()[0] if raw_text else ""),
                params={"value": time_range},
            ))
        if start and start > (today.year, today.month):
            findings.append(CheckFinding(
                "FUTURE_DATED_ENTRY", "warning", "dates", "时间段在未来",
                f"「{time_range}」的开始时间晚于当前月份，请核对年份。",
                anchor_id=_anchor_for_text(pairs, raw_text.splitlines()[0] if raw_text else ""),
                params={"value": time_range},
            ))
    if len(styles) > 1:
        findings.append(CheckFinding(
            "MIXED_DATE_FORMATS", "warning", "dates", "日期格式混用",
            "同一份简历里混用了多种分隔符（如 2024.06 与 2024-06）；统一格式更利于系统读取。",
            params={"formats": len(styles)},
        ))
    return findings


def _sections_findings(resume: ParsedResume, pairs: list[tuple[str, str, str]]) -> list[CheckFinding]:
    findings: list[CheckFinding] = []
    if not resume.internships and not resume.projects:
        findings.append(CheckFinding(
            "NO_EXPERIENCE_NOR_PROJECTS", "blocker", "sections", "没有经历段落",
            "系统会寻找实习/工作或项目段落；完全缺失时简历无法被有效检索。",
        ))
    for index, exp in enumerate(resume.internships, start=1):
        if exp.projects:
            continue
        body_units = _unit_count(exp.raw_text)
        if body_units < MIN_SECTION_BULLET_CHARS:
            findings.append(CheckFinding(
                "ROLE_WITHOUT_DETAILS", "warning", "sections", "经历缺少展开内容",
                f"「{exp.company or f'经历 {index}'}」只写了岗位没有写做了什么，贡献不出任何关键词。",
                anchor_id=f"internship:{index}",
            ))
    if not resume.skills:
        findings.append(CheckFinding(
            "EMPTY_SKILLS_SECTION", "warning", "sections", "缺少技能段落",
            "技能段落是系统按技术栈检索的主要来源；请用「## 专业技能」列出技术栈。",
        ))
    if resume.other_sections:
        titles = "、".join(
            str(item.get("title") or "") for item in resume.other_sections if isinstance(item, dict)
        )
        findings.append(CheckFinding(
            "NON_STANDARD_HEADINGS", "tip", "sections", "存在非标准段落标题",
            f"以下段落标题未被识别为标准段落：{titles}。标准标题（实习经历/项目经历/教育背景/专业技能）更利于检索。",
            params={"titles": titles},
        ))
    return findings


def _writing_findings(resume_text: str, pairs: list[tuple[str, str, str]]) -> list[CheckFinding]:
    """Content advice: every rule here is a tip, and no tip moves the score."""
    findings: list[CheckFinding] = []
    bullets = _bullet_bodies(resume_text)
    if len(bullets) < MIN_BULLETS_FOR_ADVICE:
        return findings

    quantified = sum(1 for body in bullets if _DIGIT_RE.search(body))
    share = quantified / len(bullets)
    if share < QUANTIFIED_BULLET_SHARE:
        findings.append(CheckFinding(
            "NO_QUANTIFIED_IMPACT", "tip", "writing", "量化成果偏少",
            f"只有 {quantified}/{len(bullets)} 条要点包含数字；带数据的成果比形容词更有说服力。",
            params={"share": round(share, 2)},
        ))

    long_bullets = [body for body in bullets if _unit_count(body) > LONG_BULLET_UNITS]
    if long_bullets:
        findings.append(CheckFinding(
            "LONG_BULLETS", "tip", "writing", "存在过长的要点",
            f"有 {len(long_bullets)} 条要点超过约 {LONG_BULLET_UNITS} 字/词；拆成多条短要点更易读。",
            anchor_id=_anchor_for_text(pairs, long_bullets[0]),
            params={"count": len(long_bullets)},
        ))

    openings: dict[str, int] = {}
    for body in bullets:
        opening = body[:4]
        if opening:
            openings[opening] = openings.get(opening, 0) + 1
    repeated = {opening: count for opening, count in openings.items() if count >= 3}
    if repeated:
        worst = max(repeated.items(), key=lambda item: item[1])
        findings.append(CheckFinding(
            "REPEATED_BULLET_OPENINGS", "tip", "writing", "要点开头重复",
            f"「{worst[0]}…」开头的要点出现 {worst[1]} 次；变化动词开头能让经历更有层次。",
            anchor_id=_anchor_for_text(pairs, worst[0]),
            params={"count": len(repeated)},
        ))
    return findings


def run_resume_checks(resume_text: str, *, today: date | None = None) -> ResumeCheckReport:
    """Run every rule against a markdown resume and turn the results into a score."""
    today = today or date.today()
    resume = parse_resume_text(resume_text)
    pairs = _anchor_map(resume)

    by_category: dict[str, list[CheckFinding]] = {category: [] for category in CATEGORY_WEIGHTS}
    for finding in [
        *_contact_findings(resume),
        *_basics_findings(resume, resume_text),
        *_dates_findings(resume, pairs, today),
        *_sections_findings(resume, pairs),
        *_writing_findings(resume_text, pairs),
    ]:
        by_category.setdefault(finding.category, []).append(finding)

    total_rules = {
        "contact": 3, "basics": 3, "dates": 4, "sections": 4,
    }
    categories: list[CategoryScore] = []
    for category, weight in CATEGORY_WEIGHTS.items():
        findings = by_category.get(category, [])
        penalty = 0
        for finding in findings:
            if finding.severity == "blocker":
                penalty += BLOCKER_CATEGORY_PENALTY
            elif finding.severity == "warning":
                penalty += WARN_DEDUCTIONS.get(finding.code, 5)
        applicable = total_rules[category]
        failed_findings = [finding for finding in findings if finding.severity != "tip"]
        categories.append(CategoryScore(
            category=category,
            score=max(0, min(100, 100 - penalty)),
            weight=weight,
            applicable=applicable,
            passed=max(0, applicable - len(failed_findings)),
            skipped=0,
        ))

    tips = by_category.get("writing", [])
    weighted = sum(entry.score * entry.weight for entry in categories) / 100
    caps = sorted(
        ({"code": finding.code, "cap": BLOCKER_CAPS[finding.code]}
         for finding in _all_findings(by_category) if finding.code in BLOCKER_CAPS),
        key=lambda item: (item["cap"], str(item["code"])),
    )
    ceiling = min((item["cap"] for item in caps), default=100)
    score = max(0, min(100, min(round(weighted), ceiling)))

    findings = _order_findings(by_category)
    applicable_total = sum(entry.applicable for entry in categories)
    passed_total = sum(entry.passed for entry in categories)
    return ResumeCheckReport(
        score=score,
        categories=categories,
        findings=findings + tips,
        capped_by=[str(item["code"]) for item in caps],
        applicable_checks=applicable_total,
        passed_checks=passed_total,
        skipped_checks=0,
    )


def _all_findings(by_category: dict[str, list[CheckFinding]]) -> list[CheckFinding]:
    result: list[CheckFinding] = []
    for findings in by_category.values():
        result.extend(findings)
    return result


def _order_findings(by_category: dict[str, list[CheckFinding]]) -> list[CheckFinding]:
    severity_order = {"blocker": 0, "warning": 1, "tip": 2}
    findings = [finding for finding in _all_findings(by_category) if finding.severity != "tip"]
    return sorted(
        findings,
        key=lambda finding: (severity_order[finding.severity], -CATEGORY_WEIGHTS.get(finding.category, 0), finding.code),
    )
