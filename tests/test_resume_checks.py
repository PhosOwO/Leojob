from datetime import date

from jat.resume.checks import run_resume_checks


GOOD_RESUME = """# 张三 - 后端开发工程师
13812345678 | zhangsan@example.com | 可随时到岗

## 实习经历

##### 腾讯 | 后台开发
Golang 开发实习
2024.03 - 2024.09
**1、广告平台重构**
- 负责分布式系统的微服务拆分，核心接口 QPS 提升 40%
- 使用 Kubernetes 部署服务，构建 CI/CD 流水线，发布耗时缩短 60%

## 项目经历

**1、校园二手交易平台**
- 独立完成前后端开发，上线 3 个月注册用户 5000+
- 设计缓存层，首页延迟从 300ms 降到 80ms

## 教育背景

2021.09 - 2025.06
华中科技大学
计算机科学与技术 - 本科

## 专业技能

- 编程语言：Golang、Python、C++
- 基础设施：Kubernetes、Docker、MySQL
"""


def _codes(report) -> set[str]:
    return {finding.code for finding in report.findings}


def test_complete_resume_scores_full() -> None:
    report = run_resume_checks(GOOD_RESUME, today=date(2026, 10, 24))
    assert report.score == 100
    assert _codes(report) == set()
    assert report.capped_by == []


def test_missing_name_blocks_the_score() -> None:
    resume = GOOD_RESUME.replace(
        "# 张三 - 后端开发工程师\n13812345678 | zhangsan@example.com | 可随时到岗\n\n", ""
    )
    report = run_resume_checks(resume, today=date(2026, 10, 24))
    assert "MISSING_NAME" in _codes(report)
    assert report.score <= 40
    assert "MISSING_NAME" in report.capped_by


def test_missing_experience_and_projects_caps_score() -> None:
    resume = """# 张三 - 后端开发工程师
13812345678 | zhangsan@example.com

## 专业技能

- 编程语言：Golang
"""
    report = run_resume_checks(resume, today=date(2026, 10, 24))
    assert "NO_EXPERIENCE_NOR_PROJECTS" in _codes(report)
    assert report.score <= 25


def test_reversed_and_future_date_ranges_flagged() -> None:
    resume = GOOD_RESUME.replace("2024.03 - 2024.09", "2024.09 - 2024.03")
    report = run_resume_checks(resume, today=date(2026, 10, 24))
    assert "REVERSED_DATE_RANGE" in _codes(report)

    resume = GOOD_RESUME.replace("2024.03 - 2024.09", "2031.03 - 2031.09")
    report = run_resume_checks(resume, today=date(2026, 10, 24))
    assert "FUTURE_DATED_ENTRY" in _codes(report)


def test_mixed_date_formats_flagged() -> None:
    resume = GOOD_RESUME.replace("2021.09 - 2025.06", "2021-09 - 2025-06")
    report = run_resume_checks(resume, today=date(2026, 10, 24))
    assert "MIXED_DATE_FORMATS" in _codes(report)


def test_writing_findings_are_tips_and_never_scored() -> None:
    long_bullet = "- " + "负责" * 40 + "系统优化，性能提升 50%"
    resume = GOOD_RESUME.replace(
        "- 负责分布式系统的微服务拆分，核心接口 QPS 提升 40%",
        long_bullet + "\n" + long_bullet + "\n" + long_bullet + "\n" + long_bullet,
    )
    report = run_resume_checks(resume, today=date(2026, 10, 24))
    assert "LONG_BULLETS" in _codes(report)
    writing = [finding for finding in report.findings if finding.category == "writing"]
    assert writing and all(finding.severity == "tip" for finding in writing)
    assert "writing" not in {entry.category for entry in report.categories}
    assert report.score == 100


def test_findings_reference_resume_anchors() -> None:
    resume = GOOD_RESUME.replace("- 编程语言：Golang、Python、C++\n", "")
    resume = resume.replace("## 专业技能\n\n- 基础设施：Kubernetes、Docker、MySQL\n", "")
    report = run_resume_checks(resume, today=date(2026, 10, 24))
    assert "EMPTY_SKILLS_SECTION" in _codes(report)

    resume = GOOD_RESUME.replace(
        "**1、广告平台重构**\n- 负责分布式系统的微服务拆分，核心接口 QPS 提升 40%\n"
        "- 使用 Kubernetes 部署服务，构建 CI/CD 流水线，发布耗时缩短 60%\n",
        "",
    )
    report = run_resume_checks(resume, today=date(2026, 10, 24))
    role_findings = [finding for finding in report.findings if finding.code == "ROLE_WITHOUT_DETAILS"]
    assert role_findings and role_findings[0].anchor_id.startswith("internship:")


def test_report_to_dict_shape() -> None:
    report = run_resume_checks(GOOD_RESUME, today=date(2026, 10, 24))
    data = report.to_dict()
    assert data["score"] == 100
    assert {entry["category"] for entry in data["categories"]} == {"contact", "basics", "dates", "sections"}
    total_weight = sum(entry["weight"] for entry in data["categories"])
    assert total_weight == 100
