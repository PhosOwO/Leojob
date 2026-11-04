from __future__ import annotations

from jat.resume.parse import parse_resume_text


def test_parse_resume_extracts_internship_header_fields() -> None:
    parsed = parse_resume_text(
        """
# 曾兰心 - Agent/全栈开发工程师

## 实习经历
##### **字节跳动 | Seed **
**AI应用开发**
2026.04 - 2026.09

**1、Agent Eval Suite｜面向 Coding Agent / Skill 的评测系统建设**
**项目背景：** 从 0 到 1 建设 Coding Agent E2E Eval。
- **评测任务设计：** 将业务拆解为关键文档 + 验收点。
- **自动化评测：** 建设 plan → prepare → run → analyze 流程。

##### **腾讯音乐 | IOT**
**Java后端**
2025.08 - 2026.02

**1、运营平台 Agent｜基于 Dify 的 B 端运营助手**
- **业务效果：** 端到端操作效率提升约 80%。
"""
    )

    assert len(parsed.internships) == 2
    assert parsed.internships[0].company == "字节跳动"
    assert parsed.internships[0].department == "Seed"
    assert parsed.internships[0].role == "AI应用开发"
    assert parsed.internships[0].time_range == "2026.04 - 2026.09"
    assert parsed.internships[0].projects[0].name == "Agent Eval Suite｜面向 Coding Agent / Skill 的评测系统建设"
    assert len(parsed.internships[0].projects[0].bullets) == 2
    assert parsed.internships[1].company == "腾讯音乐"
    assert parsed.internships[1].department == "IOT"


def test_parse_resume_keeps_project_background_inside_current_project() -> None:
    parsed = parse_resume_text(
        """
## 实习经历
##### **腾讯音乐 | IOT**
**Java后端**
2025.08 - 2026.02

**1、运营平台 Agent｜基于 Dify 的 B 端运营助手**
**项目背景：** 面向 IoT 运营听单生成场景。
- **Agent 流程：** 将自然语言需求解析为结构化参数。

**2、IoT 后台链路优化**
**我的角色：**负责 IoT 后台订单导出、广告数据同步及稳定性建设。
- **大数据量导出优化：** 使单次可导出数据量提升至原来的 20 倍以上。
"""
    )

    projects = parsed.internships[0].projects
    assert [project.name for project in projects] == [
        "运营平台 Agent｜基于 Dify 的 B 端运营助手",
        "IoT 后台链路优化",
    ]
    assert projects[0].summary.startswith("项目背景：")
    assert projects[1].summary.startswith("我的角色：")
    assert len(projects[1].bullets) == 1


def test_parse_resume_extracts_education_skills_and_links() -> None:
    parsed = parse_resume_text(
        """
# 曾兰心 - Agent/全栈开发工程师
icon:email [me@example.com](mailto:me@example.com) ｜icon:wechat 微信号：Xinphos

## 项目经历
**Soul｜Coding Agent 长期状态管理探索** icon:github[https://github.com/PhosOwO/Soul](https://github.com/PhosOwO/Soul)
- **状态管理：** 将 Agent 从任务中提取的信息区分为 Working / Accepted State。

## 教育背景
**2024.09 - 2027.07**
**广州大学**
**测绘工程 - 工学硕士**
- **排名 4/39（前 10%）**，校奖学金 2 次。

## 专业技能
- **AI / Agent：** 熟悉 LLM 应用及 Agent 开发。
"""
    )

    assert parsed.basic_info["emails"] == ["me@example.com"]
    assert parsed.basic_info["wechat"] == "Xinphos"
    assert parsed.projects[0].name == "Soul｜Coding Agent 长期状态管理探索"
    assert parsed.projects[0].links == ["https://github.com/PhosOwO/Soul"]
    assert parsed.education[0].school == "广州大学"
    assert parsed.education[0].major == "测绘工程"
    assert parsed.education[0].degree == "工学硕士"
    assert parsed.skills[0].category == "AI / Agent"


def test_parse_resume_recognizes_plain_pdf_section_headings() -> None:
    parsed = parse_resume_text(
        """
张三
13800138000

实习经历 INTERNSHIP EXPERIENCE
均胜电子 | 数字化
IT 系统实习生
2026.08 - 2026.10
- 搭建流程自动化平台，节省工时 50 小时/月。

项目经历
秋招网申流程助手
- 实现投递进度跟踪和简历分析。

专业技能 SKILLS
- 开发语言：Python、Java
"""
    )

    assert parsed.internships
    assert "搭建流程自动化平台" in parsed.internships[0].raw_text
    assert parsed.projects
    assert "秋招网申流程助手" in parsed.projects[0].raw_text
    assert parsed.skills[0].category == "开发语言"


