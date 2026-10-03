from __future__ import annotations

from job.jd.models import JDMatch


def render_markdown(matches: list[JDMatch]) -> str:
    lines = ["# JD 抓取对比", ""]
    lines.append("| 公司 | 投递岗位 | 匹配状态 | 置信度 | 匹配岗位 | 链接 |")
    lines.append("| --- | --- | --- | ---: | --- | --- |")
    for match in matches:
        link = f"[打开]({match.job_url})" if match.job_url else ""
        lines.append(
            f"| {match.company_label} | {match.applied_title} | {match.status} | {match.confidence:.2f} | {match.matched_title or ''} | {link} |"
        )
    for match in matches:
        lines.extend(["", f"## {match.company_label} - {match.applied_title}", ""])
        lines.append(f"- 状态：{match.status}")
        lines.append(f"- 置信度：{match.confidence:.2f}")
        if match.matched_title:
            lines.append(f"- 匹配岗位：{match.matched_title}")
        if match.job_id:
            lines.append(f"- 岗位 ID：{match.job_id}")
        if match.job_url:
            lines.append(f"- 链接：{match.job_url}")
        if match.location:
            lines.append(f"- 地点：{match.location}")
        if match.department:
            lines.append(f"- 部门/BG：{match.department}")
        if match.project:
            lines.append(f"- 项目：{match.project}")
        if match.evidence:
            lines.append("- 证据：")
            lines.extend(f"  - {item}" for item in match.evidence)
        if match.errors:
            lines.append("- 错误/缺口：")
            lines.extend(f"  - {item}" for item in match.errors)
        if match.responsibilities:
            lines.extend(["", "### 职责", "", match.responsibilities])
        if match.requirements:
            lines.extend(["", "### 要求", "", match.requirements])
        if match.bonus:
            lines.extend(["", "### 加分项", "", match.bonus])
        if match.description and not (match.responsibilities or match.requirements):
            lines.extend(["", "### JD 原文", "", match.description])
        if match.candidates:
            lines.extend(["", "### 候选", ""])
            for candidate in match.candidates[:5]:
                lines.append(
                    f"- {candidate.get('title', '')} | score={candidate.get('score', '')} | id={candidate.get('job_id', '')} | {candidate.get('location', '')}"
                )
    lines.append("")
    return "\n".join(lines)


