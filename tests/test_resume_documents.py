from __future__ import annotations

import base64
import json
import threading
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.shared import Inches, Pt, RGBColor

from jat.dashboard import _build_handler
from jat.dashboard.page import html_page
from jat.resume.documents import (
    DocxResumeStrategy,
    LegacyDocResumeStrategy,
    MarkdownResumeStrategy,
    PdfResumeStrategy,
    ResumeDocumentError,
    apply_resume_edits_to_docx,
    docx_to_markdown,
    export_resume_document,
    export_resume_docx,
    import_resume_document,
    import_resume_document_full,
    pdf_to_markdown,
    resolve_resume_strategy,
)


def _sample_docx() -> bytes:
    document = Document()
    document.add_heading("张三", level=1)
    document.add_paragraph("Python 后端工程师")
    document.add_paragraph("负责检索服务", style="List Bullet")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "学校"
    table.cell(0, 1).text = "专业"
    table.cell(1, 0).text = "示例大学"
    table.cell(1, 1).text = "计算机"
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def _formatted_docx() -> bytes:
    document = Document()
    section = document.sections[0]
    section.left_margin = Inches(0.65)
    section.right_margin = Inches(0.8)
    section.header.paragraphs[0].text = "候选人简历 · 保密"
    paragraph = document.add_paragraph()
    first = paragraph.add_run("数据采集平台：")
    first.bold = True
    first.font.size = Pt(15)
    first.font.color.rgb = RGBColor(0x12, 0x4E, 0x78)
    second = paragraph.add_run("日采集500篇资讯，覆盖80个公众号")
    second.font.size = Pt(11)
    table = document.add_table(rows=2, cols=2)
    table.style = "Light Shading Accent 1"
    table.cell(0, 0).text = "技能"
    table.cell(0, 1).text = "熟练度"
    table.cell(1, 0).text = "Python"
    table.cell(1, 1).text = "熟练"
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def _text_box_docx() -> bytes:
    document = Document()
    run = document.add_paragraph().add_run()
    run._r.append(parse_xml(
        '<w:txbxContent xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:p><w:r><w:t>文本框中的姓名：张三</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>文本框项目：Python 检索服务</w:t></w:r></w:p>'
        '</w:txbxContent>'
    ))
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def test_document_formats_are_selected_by_strategy() -> None:
    assert isinstance(resolve_resume_strategy("resume.md"), MarkdownResumeStrategy)
    assert isinstance(resolve_resume_strategy("docx"), DocxResumeStrategy)
    assert isinstance(resolve_resume_strategy("resume.doc"), LegacyDocResumeStrategy)
    assert isinstance(resolve_resume_strategy("resume.pdf"), PdfResumeStrategy)
    with pytest.raises(ResumeDocumentError, match="仅支持"):
        resolve_resume_strategy("resume.rtf")


def test_pdf_import_extracts_text_for_analysis(monkeypatch: pytest.MonkeyPatch) -> None:
    class Page:
        def extract_text(self) -> str:
            return "张三\n\nPython 后端工程师\n负责平台开发"

    class Reader:
        is_encrypted = False
        pages = [Page()]

    monkeypatch.setattr("jat.resume.documents.PdfReader", lambda *_args, **_kwargs: Reader())

    markdown, source_format = import_resume_document("resume.pdf", b"%PDF-1.7\ncontent")

    assert source_format == "pdf"
    assert "Python 后端工程师" in markdown
    assert "负责平台开发" in markdown


def test_pdf_import_rejects_scanned_document_without_text(monkeypatch: pytest.MonkeyPatch) -> None:
    class Page:
        def extract_text(self) -> str:
            return ""

    class Reader:
        is_encrypted = False
        pages = [Page()]

    monkeypatch.setattr("jat.resume.documents.PdfReader", lambda *_args, **_kwargs: Reader())

    with pytest.raises(ResumeDocumentError, match="OCR"):
        pdf_to_markdown(b"%PDF-1.7\nscanned")


def test_docx_import_extracts_body_table_and_text_box_content() -> None:
    markdown, source_format = import_resume_document("resume.docx", _sample_docx())
    designed, _ = import_resume_document("designed.docx", _text_box_docx())

    assert source_format == "docx"
    assert "# 张三" in markdown
    assert "- 负责检索服务" in markdown
    assert "| 学校 | 专业 |" in markdown
    assert "文本框中的姓名：张三" in designed


def test_legacy_doc_delegates_converted_docx_to_word_strategy(tmp_path: Path) -> None:
    legacy = bytes.fromhex("D0CF11E0A1B11AE1") + b"legacy-word-content"

    def converter(_source: Path, output_dir: Path) -> Path:
        target = output_dir / "resume.docx"
        target.write_bytes(_sample_docx())
        return target

    imported = import_resume_document_full("resume.doc", legacy, legacy_converter=converter)

    assert imported.source_format == "doc"
    assert imported.source_docx is not None
    assert "Python 后端工程师" in imported.markdown


def test_layout_preserving_export_changes_text_without_rebuilding_styles() -> None:
    source = _formatted_docx()
    exported = export_resume_docx("docx", "", source_docx=source, operations=[{
        "type": "rewrite",
        "original": "日采集500篇资讯，覆盖80个公众号",
        "suggested": "日采集600篇资讯，覆盖100个公众号",
        "occurrence": 0,
    }])

    assert "日采集600篇资讯" in docx_to_markdown(exported)
    with zipfile.ZipFile(BytesIO(source)) as before, zipfile.ZipFile(BytesIO(exported)) as after:
        assert before.read("word/styles.xml") == after.read("word/styles.xml")
        assert before.read("word/settings.xml") == after.read("word/settings.xml")
        assert before.read("word/header1.xml") == after.read("word/header1.xml")
    reopened = Document(BytesIO(exported))
    assert reopened.sections[0].left_margin == Inches(0.65)
    assert reopened.paragraphs[0].runs[0].bold is True
    assert reopened.paragraphs[0].runs[0].font.color.rgb == RGBColor(0x12, 0x4E, 0x78)
    assert reopened.tables[0].style.name == "Light Shading Accent 1"


def test_export_strategies_support_md_docx_doc_and_pdf(tmp_path: Path) -> None:
    source = _formatted_docx()
    operations = [{
        "type": "rewrite",
        "original": "日采集500篇资讯，覆盖80个公众号",
        "suggested": "日采集600篇资讯，覆盖100个公众号",
        "occurrence": 0,
    }]
    converted_sources: dict[str, bytes] = {}

    def converter(docx_path: Path, output_dir: Path, output_format: str) -> Path:
        converted_sources[output_format] = docx_path.read_bytes()
        target = output_dir / f"resume.{output_format}"
        target.write_bytes(b"%PDF-1.7\n" if output_format == "pdf" else bytes.fromhex("D0CF11E0A1B11AE1") + b"doc")
        return target

    markdown = export_resume_document("md", "docx", "# 当前简历", source_docx=source, operations=operations)
    docx = export_resume_document("docx", "docx", "", source_docx=source, operations=operations)
    legacy = export_resume_document("doc", "docx", "", source_docx=source, operations=operations, output_converter=converter)
    pdf = export_resume_document("pdf", "docx", "", source_docx=source, operations=operations, output_converter=converter)

    assert markdown.content.decode("utf-8") == "# 当前简历"
    assert markdown.extension == ".md"
    assert "日采集600篇资讯" in docx_to_markdown(docx.content)
    assert legacy.content.startswith(bytes.fromhex("D0CF11E0A1B11AE1"))
    assert pdf.content.startswith(b"%PDF")
    assert all("日采集600篇资讯" in docx_to_markdown(content) for content in converted_sources.values())


def test_export_rejects_unknown_format() -> None:
    with pytest.raises(ResumeDocumentError, match="仅支持导出"):
        export_resume_document("html", "md", "resume")


def test_word_export_handles_duplicate_normalized_and_manual_rewrites() -> None:
    document = Document()
    document.add_paragraph("重复内容")
    document.add_paragraph("重复内容")
    document.add_paragraph("指标口径：清晰")
    output = BytesIO()
    document.save(output)
    source = output.getvalue()
    before = docx_to_markdown(source)
    after = before.replace("指标口径：清晰", "指标口径：已统一")

    exported = apply_resume_edits_to_docx(source, [
        {"original": "重复内容", "suggested": "第二处已修改", "occurrence": 1},
        {"type": "manual", "before": before.replace("重复内容\n\n重复内容", "重复内容\n\n第二处已修改"), "after": after.replace("重复内容\n\n重复内容", "重复内容\n\n第二处已修改")},
    ])

    reopened = Document(BytesIO(exported))
    assert [paragraph.text for paragraph in reopened.paragraphs] == ["重复内容", "第二处已修改", "指标口径：已统一"]


def test_dashboard_exposes_word_import_rewrite_and_export() -> None:
    page = html_page()

    assert ".doc,.docx" in page
    assert ".pdf" in page
    assert "application/pdf" in page
    assert page.count('id="exportResumeButton"') == 1
    assert 'id="exportResumeMarkdownButton"' not in page
    assert 'id="exportResumeWordButton"' not in page
    for output_format in ("doc", "docx", "md", "pdf"):
        assert f'data-export-format="{output_format}"' in page
    assert 'resumeImport: "/api/resume/import"' in page
    assert 'resumeExport: "/api/resume/export"' in page
    assert "sourceStart: block.sourceStart + start" in page
    assert "rewrite_operations: wordRewriteOperations" in page
    assert "replacementMismatch" not in page
    assert "已自动忽略" in page


def test_dashboard_word_endpoints_export_applied_rewrite(tmp_path: Path) -> None:
    handler = _build_handler(
        database_path=tmp_path / "applications.sqlite3",
        sessions_path=tmp_path / "sessions.toml",
        captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json",
        llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None,
        opportunities_sheet=None,
        job_catalog_path=tmp_path / "catalog.json",
        job_marks_path=tmp_path / "marks.json",
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def post(path: str, payload: dict[str, object]) -> dict[str, object]:
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        imported = post("/api/resume/import", {
            "filename": "resume.docx",
            "content_base64": base64.b64encode(_sample_docx()).decode("ascii"),
        })
        exported = post("/api/resume/export", {
            "output_format": "docx",
            "resume_text": imported["markdown"],
            "source_format": imported["source_format"],
            "source_docx_base64": imported["source_docx_base64"],
            "rewrite_operations": [{
                "original": "Python 后端工程师",
                "suggested": "Python 平台工程师",
                "occurrence": 0,
            }],
        })

        assert "Python 平台工程师" in docx_to_markdown(base64.b64decode(exported["content_base64"]))
        assert exported["mime_type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        assert exported["extension"] == ".docx"

        markdown = post("/api/resume/export", {
            "output_format": "md",
            "resume_text": "# 已改写简历",
            "source_format": "md",
        })
        assert base64.b64decode(markdown["content_base64"]).decode("utf-8") == "# 已改写简历"
        assert markdown["extension"] == ".md"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
