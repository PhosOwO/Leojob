import pytest

from jat.resume.studio import (
    TEMPLATE_LABELS,
    normalize_settings,
    parse_lines,
    render_paper,
)


RESUME = """# 张三 - 后端开发工程师
13812345678 | zhangsan@example.com

## 教育背景

2021.09 - 2025.06
华中科技大学
计算机科学与技术 - 本科

## 实习经历

### 腾讯 | 后台开发
Golang 开发实习 · 2024.03 - 2024.09
- 负责微服务拆分，QPS 提升 40%
- 使用 Kubernetes 部署服务
1. 主导灰度发布方案

#### 技术细节
服务采用 Go 编写
"""


def test_parse_lines_recognizes_all_kinds() -> None:
    lines = parse_lines(RESUME)
    kinds = [line["kind"] for line in lines]
    assert "name" in kinds and "section" in kinds and "entry" in kinds
    assert "bullet" in kinds and "ordered" in kinds and "h4" in kinds
    assert "text" in kinds and "blank" in kinds
    by_kind = {index: line for index, line in enumerate(lines)}
    assert by_kind[0] == {"kind": "name", "text": "张三 - 后端开发工程师"}
    bullets = [line["text"] for line in lines if line["kind"] == "bullet"]
    assert "负责微服务拆分，QPS 提升 40%" in bullets
    ordered = [line["text"] for line in lines if line["kind"] == "ordered"]
    assert ordered == ["主导灰度发布方案"]


def test_all_templates_render_core_facts_with_settings() -> None:
    settings = {"accent": "#205a3d", "top": 18, "lineHeight": 1.7,
                "types": {"name": {"size": 24, "before": 0, "after": 4}}}
    for template in TEMPLATE_LABELS:
        result = render_paper(RESUME, template=template, settings=settings)
        assert result["template"] == template
        assert "张三" in result["html"] and "腾讯" in result["html"] and "华中科技大学" in result["html"]
        assert "微服务拆分" in result["html"] and "主导灰度发布方案" in result["html"]
        assert "--rs-accent:#205a3d" in result["style"]
        assert "padding:18.0px" in result["style"]
        assert "--rs-size-name:24.0px" in result["style"]


def test_markup_is_escaped() -> None:
    resume = "# <script>alert(1)</script>\n## 板块 <b>x</b>\n- 要点 <img src=x onerror=alert(2)>"
    for template in TEMPLATE_LABELS:
        result = render_paper(resume, template=template)
        assert "<script>" not in result["html"]
        assert "<img" not in result["html"]
        assert "&lt;script&gt;" in result["html"]


def test_consecutive_bullets_group_into_list() -> None:
    result = render_paper("- 甲\n- 乙\n- 丙", template="classic")
    assert result["html"].count("<li>") == 3
    assert '<ul class="rs-list">' in result["html"]


def test_inline_bold_and_code_are_safe() -> None:
    resume = "# **张三**\n- 提升 **40%** 的 QPS，使用 `kubectl` 发布\n- **<b>注入</b>** `<img src=x>`"
    result = render_paper(resume, template="classic")
    html = result["html"]
    assert "<strong>张三</strong>" in html
    assert "<strong>40%</strong>" in html
    assert "<code>kubectl</code>" in html
    assert "<strong>&lt;b&gt;注入&lt;/b&gt;</strong>" in html
    assert "<code>&lt;img src=x&gt;</code>" in html
    assert "<img" not in html


def test_inline_code_keeps_bold_markers_literal() -> None:
    result = render_paper("- 写法 `**不是加粗**`", template="classic")
    assert "<code>**不是加粗**</code>" in result["html"]
    assert "<strong>" not in result["html"]


def test_settings_cover_all_types_and_header_alignment() -> None:
    settings = normalize_settings({
        "headerAlign": "left",
        "types": {"ordered": {"size": 14, "before": 1, "after": 1}, "h6": {"size": 12}},
    })
    assert settings["headerAlign"] == "left"
    assert settings["types"]["ordered"]["size"] == 14
    assert settings["types"]["h6"]["size"] == 12
    assert set(settings["types"]) == {"name", "section", "entry", "text", "bullet", "ordered", "h4", "h5", "h6"}
    assert settings["top"] == 31 and settings["left"] == 42 and settings["lineHeight"] == 1.5


def test_entry_columns_and_contact_line() -> None:
    resume = "# 张三\n138 0000 0000 | mail@example.com\n### 腾讯 | 后台开发 | 2024.03 - 2024.09"
    result = render_paper(resume, template="classic")
    html = result["html"]
    assert html.count('class="entry-cell"') == 3
    assert '<h3 class="rs-entry">' in html
    assert '<p class="rs-text rs-contact">' in html


def test_inline_italic_underline_strike_and_link() -> None:
    resume = "- *重点* <u>下划线</u> ~~删除~~ [项目](https://example.com/a?b=1)"
    result = render_paper(resume, template="classic")
    html = result["html"]
    assert "<em>重点</em>" in html
    assert "<u>下划线</u>" in html
    assert "<s>删除</s>" in html
    assert '<a href="https://example.com/a?b=1" target="_blank" rel="noopener noreferrer">项目</a>' in html


def test_unsafe_link_is_left_as_text() -> None:
    result = render_paper("- [危险](javascript:alert(1))", template="classic")
    assert "<a " not in result["html"]
    assert "javascript:alert(1)" in result["html"]


def test_empty_list_items_keep_their_kind() -> None:
    lines = parse_lines("- \n1. \n## 教育背景")
    assert lines[0]["kind"] == "bullet" and lines[0]["text"] == ""
    assert lines[1]["kind"] == "ordered" and lines[1]["text"] == ""
    assert lines[2]["kind"] == "section"
    result = render_paper("- 甲\n- \n- 乙", template="classic")
    assert '<ul class="rs-list"><li>甲</li><li></li><li>乙</li></ul>' in result["html"]


def test_settings_are_clamped() -> None:
    settings = normalize_settings({
        "template": "classic",
        "top": 999, "left": -5,
        "accent": "javascript:alert(1)", "color": "red",
        "font": "comic", "lineHeight": 99,
        "types": {"name": {"size": 999, "before": -3, "after": 1.5}},
    })
    assert settings["top"] == 150 and settings["left"] == 12
    assert settings["accent"] == "#1f7a4d" and settings["color"] == "#171717"
    assert settings["font"] == "sans" and settings["lineHeight"] == 2.2
    assert settings["types"]["name"]["size"] == 300
    assert settings["types"]["name"]["before"] == 0
    assert settings["types"]["name"]["after"] == 1.5


def test_invalid_template_rejected_and_empty_content_rejected() -> None:
    with pytest.raises(ValueError):
        render_paper(RESUME, template="pikachu")
    with pytest.raises(ValueError):
        render_paper("   \n\n  ", template="classic")
