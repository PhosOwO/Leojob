import json

import pytest

from jat.resume.documents import (
    export_resume_document,
    import_resume_document_full,
    resolve_resume_export_strategy,
    resolve_resume_strategy,
)
from jat.resume.jsonresume import json_resume_to_markdown, resume_text_to_json_resume
from jat.resume.parse import parse_resume_text


RESUME = """# 张三 - 后端开发工程师
13812345678 | zhangsan@example.com

## 实习经历

##### 腾讯 | 后台开发
Golang 开发实习
2024.03 - 至今
**1、广告平台重构**
- 负责微服务拆分，QPS 提升 40%

## 项目经历

**1、校园二手交易平台**
- 独立完成前后端开发，注册用户 5000+

## 教育背景

2021.09 - 2025.06
华中科技大学
计算机科学与技术 - 本科

## 专业技能

- 编程语言：Golang、Python
"""


def test_export_maps_fields_onto_standard() -> None:
    data = resume_text_to_json_resume(RESUME)
    basics = data["basics"]
    assert basics["name"] == "张三"
    assert basics["label"] == "后端开发工程师"
    assert basics["email"] == "zhangsan@example.com"
    assert data["work"][0]["company"] == "腾讯"
    assert data["work"][0]["startDate"] == "2024-03"
    assert "endDate" not in data["work"][0]  # 至今 = ongoing, no endDate
    assert data["projects"][0]["name"] == "校园二手交易平台"
    assert data["education"][0]["institution"] == "华中科技大学"
    assert data["education"][0]["area"] == "计算机科学与技术"
    assert data["education"][0]["startDate"] == "2021-09"
    assert data["skills"][0]["name"] == "编程语言"
    assert "Golang" in data["skills"][0]["keywords"]


def test_round_trip_preserves_core_facts() -> None:
    exported = resume_text_to_json_resume(RESUME)
    markdown = json_resume_to_markdown(exported)
    reparsed = parse_resume_text(markdown)
    assert reparsed.basic_info["name"] == "张三"
    assert reparsed.basic_info["emails"] == ["zhangsan@example.com"]
    assert reparsed.internships[0].company == "腾讯"
    assert reparsed.internships[0].time_range.startswith("2024.03")
    assert reparsed.projects[0].name == "校园二手交易平台"
    assert reparsed.education[0].school == "华中科技大学"
    assert reparsed.skills and reparsed.skills[0].category == "编程语言"


def test_import_accepts_standard_flavored_dates() -> None:
    data = {
        "basics": {"name": "李四", "label": "AI 工程师", "email": "lisi@example.com"},
        "work": [{"company": "网易", "position": "算法实习", "startDate": "2024-05", "endDate": "2024-08"}],
        "education": [{"institution": "浙江大学", "area": "人工智能", "studyType": "硕士",
                       "startDate": "2022-09", "endDate": "2025-06"}],
        "skills": [{"name": "框架", "keywords": ["PyTorch", "TensorFlow"]}],
    }
    markdown = json_resume_to_markdown(data)
    parsed = parse_resume_text(markdown)
    assert parsed.internships[0].time_range == "2024.05 - 2024.08"
    assert parsed.education[0].school == "浙江大学"
    assert parsed.education[0].major == "人工智能"
    assert parsed.skills[0].text == "PyTorch、TensorFlow"


def test_import_rejects_non_object_root() -> None:
    with pytest.raises(ValueError):
        json_resume_to_markdown([])  # type: ignore[arg-type]


def test_volunteer_maps_to_experience_section() -> None:
    data = {
        "basics": {"name": "王五"},
        "volunteer": [{"organization": "开源社区", "position": "贡献者", "highlights": ["维护文档"]}],
    }
    markdown = json_resume_to_markdown(data)
    parsed = parse_resume_text(markdown)
    assert parsed.internships[0].company == "开源社区"


def test_json_resume_plugs_into_document_strategies() -> None:
    assert resolve_resume_strategy("resume.json").__class__.__name__ == "JsonResumeStrategy"
    assert resolve_resume_export_strategy("json").output_format == "json"


def test_import_via_document_pipeline() -> None:
    content = json.dumps(RESUME_TEXT_TO_JSON, ensure_ascii=False).encode("utf-8")
    imported = import_resume_document_full("resume.json", content)
    assert imported.source_format == "json"
    assert "## 实习经历" in imported.markdown


def test_export_via_document_pipeline() -> None:
    exported = export_resume_document("json", "md", RESUME)
    data = json.loads(exported.content.decode("utf-8"))
    assert exported.output_format == "json"
    assert exported.extension == ".json"
    assert data["basics"]["name"] == "张三"


RESUME_TEXT_TO_JSON = {
    "basics": {"name": "张三", "label": "后端开发工程师"},
    "work": [{"company": "腾讯", "position": "Golang 开发实习"}],
    "skills": [{"name": "编程语言", "keywords": ["Golang"]}],
}
