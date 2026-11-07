from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from difflib import SequenceMatcher
from io import BytesIO
from pathlib import Path
from typing import Callable, Mapping, Protocol, Sequence
from xml.etree import ElementTree

from docx import Document
from docx.document import Document as DocumentObject
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml import etree
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from jat.resume.jsonresume import json_resume_to_markdown, resume_text_to_json_resume


MAX_RESUME_BYTES = 10 * 1024 * 1024
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_PDF_PAGES = 200
MAX_PDF_TEXT_CHARACTERS = 2_000_000
_OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")


class ResumeDocumentError(ValueError):
    """Raised when a resume cannot be imported or exported safely."""


@dataclass(frozen=True)
class ImportedResumeDocument:
    markdown: str
    source_format: str
    source_docx: bytes | None = None


@dataclass(frozen=True)
class ExportedResumeDocument:
    content: bytes
    output_format: str
    mime_type: str
    extension: str


class ResumeDocumentStrategy(Protocol):
    """Strategy contract for one family of resume document formats."""

    suffixes: frozenset[str]

    def import_document(
        self,
        filename: str,
        content: bytes,
        *,
        legacy_converter: Callable[[Path, Path], Path] | None = None,
    ) -> ImportedResumeDocument: ...

    def export_docx(
        self,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
    ) -> bytes: ...


class MarkdownResumeStrategy:
    suffixes = frozenset({".md", ".txt"})

    def import_document(
        self,
        filename: str,
        content: bytes,
        *,
        legacy_converter: Callable[[Path, Path], Path] | None = None,
    ) -> ImportedResumeDocument:
        del legacy_converter
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ResumeDocumentError("文本简历必须使用 UTF-8 编码。") from exc
        if not text.strip():
            raise ResumeDocumentError("上传的简历没有可读取内容。")
        return ImportedResumeDocument(text, Path(filename).suffix.lower().removeprefix("."))

    def export_docx(
        self,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
    ) -> bytes:
        del source_docx, operations
        return markdown_to_docx(markdown)


class DocxResumeStrategy:
    suffixes = frozenset({".docx"})

    def import_document(
        self,
        filename: str,
        content: bytes,
        *,
        legacy_converter: Callable[[Path, Path], Path] | None = None,
    ) -> ImportedResumeDocument:
        del filename, legacy_converter
        if not content.startswith(b"PK"):
            raise ResumeDocumentError("该文件不是有效的 Word .docx 文档。")
        return ImportedResumeDocument(docx_to_markdown(content), "docx", content)

    def export_docx(
        self,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
    ) -> bytes:
        if source_docx is None:
            return markdown_to_docx(markdown)
        return apply_resume_edits_to_docx(source_docx, operations)


class PdfResumeStrategy:
    suffixes = frozenset({".pdf"})

    def import_document(
        self,
        filename: str,
        content: bytes,
        *,
        legacy_converter: Callable[[Path, Path], Path] | None = None,
    ) -> ImportedResumeDocument:
        del filename, legacy_converter
        if not content.startswith(b"%PDF-"):
            raise ResumeDocumentError("该文件不是有效的 PDF 文档。")
        return ImportedResumeDocument(pdf_to_markdown(content), "pdf")

    def export_docx(
        self,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
    ) -> bytes:
        del source_docx, operations
        return markdown_to_docx(markdown)


class LegacyDocResumeStrategy:
    suffixes = frozenset({".doc"})

    def __init__(self, docx_strategy: DocxResumeStrategy) -> None:
        self._docx_strategy = docx_strategy

    def import_document(
        self,
        filename: str,
        content: bytes,
        *,
        legacy_converter: Callable[[Path, Path], Path] | None = None,
    ) -> ImportedResumeDocument:
        del filename
        if not content.startswith(_OLE_SIGNATURE):
            raise ResumeDocumentError("该文件不是有效的旧版 Word .doc 文档。")
        converter = legacy_converter or convert_legacy_doc
        with tempfile.TemporaryDirectory(prefix="jat-resume-") as temporary_dir:
            workdir = Path(temporary_dir)
            source = workdir / "resume.doc"
            source.write_bytes(content)
            converted = converter(source, workdir)
            if not converted.is_file():
                raise ResumeDocumentError("旧版 Word 文档转换失败。")
            converted_content = converted.read_bytes()
        imported = self._docx_strategy.import_document("resume.docx", converted_content)
        return ImportedResumeDocument(imported.markdown, "doc", imported.source_docx)

    def export_docx(
        self,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
    ) -> bytes:
        return self._docx_strategy.export_docx(markdown, source_docx=source_docx, operations=operations)


class JsonResumeStrategy:
    """Imports the JSON Resume open standard (jsonresume.org), e.g. Reactive Resume exports."""

    suffixes = frozenset({".json"})

    def import_document(
        self,
        filename: str,
        content: bytes,
        *,
        legacy_converter: Callable[[Path, Path], Path] | None = None,
    ) -> ImportedResumeDocument:
        del filename, legacy_converter
        try:
            data = json.loads(content.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ResumeDocumentError("JSON Resume 文件解析失败，请确认是合法 JSON。") from exc
        try:
            markdown = json_resume_to_markdown(data)
        except ValueError as exc:
            raise ResumeDocumentError(str(exc)) from exc
        return ImportedResumeDocument(markdown, "json")

    def export_docx(
        self,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
    ) -> bytes:
        del source_docx, operations
        return markdown_to_docx(markdown)


_DOCX_STRATEGY = DocxResumeStrategy()
_RESUME_STRATEGIES: tuple[ResumeDocumentStrategy, ...] = (
    MarkdownResumeStrategy(),
    JsonResumeStrategy(),
    _DOCX_STRATEGY,
    PdfResumeStrategy(),
    LegacyDocResumeStrategy(_DOCX_STRATEGY),
)


class ResumeExportStrategy(Protocol):
    """Strategy contract for one downloadable resume format."""

    output_format: str
    mime_type: str
    extension: str

    def export(
        self,
        source_format: str,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
        output_converter: Callable[[Path, Path, str], Path] | None = None,
    ) -> bytes: ...


class MarkdownResumeExportStrategy:
    output_format = "md"
    mime_type = "text/markdown;charset=utf-8"
    extension = ".md"

    def export(
        self,
        source_format: str,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
        output_converter: Callable[[Path, Path, str], Path] | None = None,
    ) -> bytes:
        del source_format, source_docx, operations, output_converter
        if not markdown.strip():
            raise ResumeDocumentError("没有可导出的简历内容。")
        return markdown.encode("utf-8")


class DocxResumeExportStrategy:
    output_format = "docx"
    mime_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    extension = ".docx"

    def export(
        self,
        source_format: str,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
        output_converter: Callable[[Path, Path, str], Path] | None = None,
    ) -> bytes:
        del output_converter
        return export_resume_docx(source_format, markdown, source_docx=source_docx, operations=operations)


class JsonResumeExportStrategy:
    output_format = "json"
    mime_type = "application/json;charset=utf-8"
    extension = ".json"

    def export(
        self,
        source_format: str,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
        output_converter: Callable[[Path, Path, str], Path] | None = None,
    ) -> bytes:
        del source_format, source_docx, operations, output_converter
        if not markdown.strip():
            raise ResumeDocumentError("没有可导出的简历内容。")
        return json.dumps(resume_text_to_json_resume(markdown), ensure_ascii=False, indent=2).encode("utf-8")


class ConvertedResumeExportStrategy:
    def __init__(self, output_format: str, mime_type: str, extension: str) -> None:
        self.output_format = output_format
        self.mime_type = mime_type
        self.extension = extension

    def export(
        self,
        source_format: str,
        markdown: str,
        *,
        source_docx: bytes | None = None,
        operations: Sequence[Mapping[str, object]] = (),
        output_converter: Callable[[Path, Path, str], Path] | None = None,
    ) -> bytes:
        updated_docx = export_resume_docx(
            source_format, markdown, source_docx=source_docx, operations=operations,
        )
        converter = output_converter or convert_docx_output
        with tempfile.TemporaryDirectory(prefix="jat-resume-export-") as temporary_dir:
            workdir = Path(temporary_dir)
            source = workdir / "resume.docx"
            source.write_bytes(updated_docx)
            converted = converter(source, workdir, self.output_format)
            if not converted.is_file():
                raise ResumeDocumentError(f"{self.output_format.upper()} 文件转换失败。")
            return converted.read_bytes()


_RESUME_EXPORT_STRATEGIES: tuple[ResumeExportStrategy, ...] = (
    MarkdownResumeExportStrategy(),
    JsonResumeExportStrategy(),
    DocxResumeExportStrategy(),
    ConvertedResumeExportStrategy("doc", "application/msword", ".doc"),
    ConvertedResumeExportStrategy("pdf", "application/pdf", ".pdf"),
)


def resolve_resume_strategy(filename_or_format: str) -> ResumeDocumentStrategy:
    value = str(filename_or_format or "").strip().lower()
    suffix = Path(value).suffix if Path(value).suffix else f".{value.lstrip('.')}"
    for strategy in _RESUME_STRATEGIES:
        if suffix in strategy.suffixes:
            return strategy
    raise ResumeDocumentError("仅支持 .md、.txt、.json、.pdf、.docx 和旧版 .doc 简历。")


def import_resume_document(
    filename: str,
    content: bytes,
    *,
    legacy_converter: Callable[[Path, Path], Path] | None = None,
) -> tuple[str, str]:
    imported = import_resume_document_full(filename, content, legacy_converter=legacy_converter)
    return imported.markdown, imported.source_format


def import_resume_document_full(
    filename: str,
    content: bytes,
    *,
    legacy_converter: Callable[[Path, Path], Path] | None = None,
) -> ImportedResumeDocument:
    if not filename or not Path(filename).name:
        raise ResumeDocumentError("文件名无效。")
    if not content:
        raise ResumeDocumentError("上传的简历为空。")
    if len(content) > MAX_RESUME_BYTES:
        raise ResumeDocumentError("简历文件不能超过 10 MB。")
    strategy = resolve_resume_strategy(filename)
    return strategy.import_document(filename, content, legacy_converter=legacy_converter)


def export_resume_docx(
    source_format: str,
    markdown: str,
    *,
    source_docx: bytes | None = None,
    operations: Sequence[Mapping[str, object]] = (),
) -> bytes:
    strategy = resolve_resume_strategy(source_format or "md")
    return strategy.export_docx(markdown, source_docx=source_docx, operations=operations)


def resolve_resume_export_strategy(output_format: str) -> ResumeExportStrategy:
    normalized = str(output_format or "").strip().lower().lstrip(".")
    for strategy in _RESUME_EXPORT_STRATEGIES:
        if strategy.output_format == normalized:
            return strategy
    raise ResumeDocumentError("仅支持导出 .md、.json、.doc、.docx 和 .pdf 格式。")


def export_resume_document(
    output_format: str,
    source_format: str,
    markdown: str,
    *,
    source_docx: bytes | None = None,
    operations: Sequence[Mapping[str, object]] = (),
    output_converter: Callable[[Path, Path, str], Path] | None = None,
) -> ExportedResumeDocument:
    strategy = resolve_resume_export_strategy(output_format)
    content = strategy.export(
        source_format,
        markdown,
        source_docx=source_docx,
        operations=operations,
        output_converter=output_converter,
    )
    return ExportedResumeDocument(
        content=content,
        output_format=strategy.output_format,
        mime_type=strategy.mime_type,
        extension=strategy.extension,
    )


def docx_to_markdown(content: bytes) -> str:
    _validate_docx_archive(content)
    try:
        document = Document(BytesIO(content))
    except Exception as exc:
        raise ResumeDocumentError("Word 文档已损坏或无法读取。") from exc

    blocks: list[str] = []
    for item in _iter_document_blocks(document):
        rendered = _paragraph_to_markdown(item) if isinstance(item, Paragraph) else _table_to_markdown(item)
        if rendered:
            blocks.append(rendered)
    result = "\n\n".join(blocks).strip()
    if not result:
        result = _extract_additional_word_text(content)
    if not result:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            has_images = any(member.filename.startswith("word/media/") for member in archive.infolist())
        if has_images:
            raise ResumeDocumentError("Word 文档中没有可提取文字，可能是图片或扫描版简历；请先进行 OCR，或另存为包含可选中文字的 Word 文档。")
        raise ResumeDocumentError("Word 文档中没有可用于分析的文字。请确认正文不是嵌入对象，并尝试在 Word 中另存为 .docx。")
    return result


def pdf_to_markdown(content: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ResumeDocumentError("PDF 已加密，请解除密码保护后重新上传。")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ResumeDocumentError(f"PDF 页数不能超过 {MAX_PDF_PAGES} 页。")

        pages: list[str] = []
        total_characters = 0
        for page in reader.pages:
            text = _normalize_pdf_text(page.extract_text() or "")
            if not text:
                continue
            total_characters += len(text)
            if total_characters > MAX_PDF_TEXT_CHARACTERS:
                raise ResumeDocumentError("PDF 中可提取的文字过多，无法安全读取。")
            pages.append(text)
    except ResumeDocumentError:
        raise
    except (PdfReadError, OSError, ValueError, TypeError) as exc:
        raise ResumeDocumentError("PDF 已损坏或无法读取。") from exc
    except Exception as exc:
        raise ResumeDocumentError("PDF 文字提取失败，请检查文件后重试。") from exc

    result = "\n\n".join(pages).strip()
    if not result:
        raise ResumeDocumentError("PDF 中没有可用于分析的文字，可能是图片或扫描版；请先进行 OCR 后重新上传。")
    return result


def _normalize_pdf_text(value: str) -> str:
    value = value.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    value = "".join(character for character in value if character in {"\n", "\t"} or ord(character) >= 32)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in value.split("\n")]
    normalized = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", normalized).strip()


def markdown_to_docx(markdown: str) -> bytes:
    if not markdown.strip():
        raise ResumeDocumentError("没有可导出的简历内容。")
    document = Document()
    lines = markdown.replace("\r\n", "\n").split("\n")
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue
        table_rows: list[list[str]] = []
        if stripped.startswith("|") and stripped.endswith("|"):
            while index < len(lines):
                candidate = lines[index].strip()
                if not (candidate.startswith("|") and candidate.endswith("|")):
                    break
                cells = [cell.strip() for cell in candidate.strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
                    table_rows.append(cells)
                index += 1
            if table_rows:
                width = max(len(row) for row in table_rows)
                table = document.add_table(rows=len(table_rows), cols=width)
                table.style = "Table Grid"
                for row_index, row in enumerate(table_rows):
                    for column_index, value in enumerate(row):
                        table.cell(row_index, column_index).text = _plain_markdown(value)
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if heading:
            document.add_heading(_plain_markdown(heading.group(2)), level=min(len(heading.group(1)), 3))
        elif re.match(r"^[-*+]\s+", stripped):
            document.add_paragraph(_plain_markdown(re.sub(r"^[-*+]\s+", "", stripped)), style="List Bullet")
        elif re.match(r"^\d+[.)]\s+", stripped):
            document.add_paragraph(_plain_markdown(re.sub(r"^\d+[.)]\s+", "", stripped)), style="List Number")
        else:
            document.add_paragraph(_plain_markdown(stripped))
        index += 1

    output = BytesIO()
    document.save(output)
    return output.getvalue()


def apply_resume_edits_to_docx(source_docx: bytes, operations: Sequence[Mapping[str, object]]) -> bytes:
    _validate_docx_archive(source_docx)
    if len(operations) > 500:
        raise ResumeDocumentError("修改记录过多，请分批导出。")
    if not operations:
        return source_docx

    changed_parts: dict[str, bytes] = {}
    with zipfile.ZipFile(BytesIO(source_docx), "r") as archive:
        part_names = _word_text_part_names(archive)
        for operation in operations:
            operation_type = str(operation.get("type") or "rewrite")
            if operation_type == "manual":
                before = _checked_operation_text(operation.get("before"), "编辑前文本")
                after = _checked_operation_text(operation.get("after"), "编辑后文本")
                for edit in _manual_edit_operations(before, after):
                    _apply_text_replacement(archive, part_names, changed_parts, **edit)
                continue
            original = _checked_operation_text(operation.get("original"), "原文")
            suggested = _checked_operation_text(operation.get("suggested"), "改写文本", allow_empty=True)
            occurrence = operation.get("occurrence", 0)
            if not isinstance(occurrence, int) or isinstance(occurrence, bool) or occurrence < 0:
                raise ResumeDocumentError("改写位置无效，请重新分析后再导出。")
            _apply_text_replacement(archive, part_names, changed_parts, original, suggested, occurrence)

        output = BytesIO()
        with zipfile.ZipFile(output, "w") as destination:
            for member in archive.infolist():
                destination.writestr(member, changed_parts.get(member.filename, archive.read(member.filename)))
    return output.getvalue()


def _checked_operation_text(value: object, label: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value):
        raise ResumeDocumentError(f"{label}无效，请重新分析后再导出。")
    if len(value) > 500_000:
        raise ResumeDocumentError(f"{label}过长，无法安全导出。")
    return value


def _word_text_part_names(archive: zipfile.ZipFile) -> list[str]:
    names = {member.filename for member in archive.infolist()}
    preferred = ["word/document.xml"]
    preferred.extend(sorted(name for name in names if re.fullmatch(r"word/header\d+\.xml", name)))
    preferred.extend(sorted(name for name in names if re.fullmatch(r"word/footer\d+\.xml", name)))
    preferred.extend(name for name in ("word/footnotes.xml", "word/endnotes.xml", "word/comments.xml") if name in names)
    return [name for name in preferred if name in names]


def _parse_word_part(content: bytes) -> etree._Element:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False)
    try:
        return etree.fromstring(content, parser=parser)
    except etree.XMLSyntaxError as exc:
        raise ResumeDocumentError("Word 文档内部结构已损坏，无法保留排版导出。") from exc


def _visible_text_nodes(root: etree._Element) -> list[etree._Element]:
    return root.xpath(
        ".//*[local-name()='t' and "
        "(namespace-uri()='http://schemas.openxmlformats.org/wordprocessingml/2006/main' or "
        "namespace-uri()='http://schemas.openxmlformats.org/drawingml/2006/main')]"
    )


def _load_part_roots(
    archive: zipfile.ZipFile,
    part_names: Sequence[str],
    changed_parts: Mapping[str, bytes],
) -> dict[str, etree._Element]:
    return {name: _parse_word_part(changed_parts.get(name, archive.read(name))) for name in part_names}


def _apply_text_replacement(
    archive: zipfile.ZipFile,
    part_names: Sequence[str],
    changed_parts: dict[str, bytes],
    original: str,
    suggested: str,
    occurrence: int,
) -> None:
    roots = _load_part_roots(archive, part_names, changed_parts)
    nodes: list[tuple[str, etree._Element]] = []
    for name in part_names:
        nodes.extend((name, node) for node in _visible_text_nodes(roots[name]))
    stream = "".join(node.text or "" for _, node in nodes)
    start = end = -1
    candidates = [original, _word_quote_text(original)]
    for candidate in dict.fromkeys(item for item in candidates if item):
        positions = _find_occurrences(stream, candidate)
        if occurrence < len(positions):
            start = positions[occurrence]
            end = start + len(candidate)
            break
    if start < 0:
        normalized_stream, stream_offsets = _normalized_search_text(stream)
        normalized_quote, _ = _normalized_search_text(_word_quote_text(original))
        normalized_positions = _find_occurrences(normalized_stream, normalized_quote)
        if normalized_quote and occurrence < len(normalized_positions):
            normalized_start = normalized_positions[occurrence]
            normalized_end = normalized_start + len(normalized_quote)
            start = stream_offsets[normalized_start]
            end = stream_offsets[normalized_end - 1] + 1
    if start < 0:
        raise ResumeDocumentError(f"无法在原 Word 中定位第 {occurrence + 1} 处改写内容；请重新上传原文件后再试。")

    suggested = _word_quote_text(suggested)
    cursor = 0
    covered: list[tuple[str, etree._Element, int, int]] = []
    for name, node in nodes:
        text = node.text or ""
        node_start, node_end = cursor, cursor + len(text)
        if node_end > start and node_start < end:
            covered.append((name, node, node_start, node_end))
        cursor = node_end
    if not covered:
        raise ResumeDocumentError("Word 改写位置无法映射到文字节点，请重新上传原文件后再试。")

    first_name, first_node, first_start, _ = covered[0]
    last_name, last_node, last_start, _ = covered[-1]
    prefix = (first_node.text or "")[: start - first_start]
    suffix = (last_node.text or "")[end - last_start :]
    if first_node is last_node:
        first_node.text = prefix + suggested + suffix
        _set_xml_space(first_node)
    else:
        first_node.text = prefix + suggested
        _set_xml_space(first_node)
        for _, node, _, _ in covered[1:-1]:
            node.text = ""
            _set_xml_space(node)
        last_node.text = suffix
        _set_xml_space(last_node)

    for name in {first_name, last_name, *(item[0] for item in covered)}:
        changed_parts[name] = etree.tostring(roots[name], xml_declaration=True, encoding="UTF-8", standalone=True)


def _set_xml_space(node: etree._Element) -> None:
    key = "{http://www.w3.org/XML/1998/namespace}space"
    if node.text and (node.text[:1].isspace() or node.text[-1:].isspace()):
        node.set(key, "preserve")
    else:
        node.attrib.pop(key, None)


def _find_occurrences(text: str, quote: str) -> list[int]:
    positions: list[int] = []
    start = 0
    while quote and start <= len(text) - len(quote):
        position = text.find(quote, start)
        if position < 0:
            break
        positions.append(position)
        start = position + len(quote)
    return positions


def _word_quote_text(value: str) -> str:
    plain = _plain_markdown(value)
    return re.sub(r"^(?:#{1,6}\s+|(?:[-*+•]|\d+[、.)])\s+)", "", plain).strip()


def _normalized_search_text(value: str) -> tuple[str, list[int]]:
    normalized: list[str] = []
    offsets: list[int] = []
    for index, char in enumerate(value):
        if char.isspace():
            if normalized and normalized[-1] == ":":
                continue
            if normalized and normalized[-1] != " ":
                normalized.append(" ")
                offsets.append(index)
            continue
        if char in {":", "："}:
            while normalized and normalized[-1] == " ":
                normalized.pop()
                offsets.pop()
            normalized.append(":")
            offsets.append(index)
            continue
        normalized.append(char)
        offsets.append(index)
    if normalized and normalized[-1] == " ":
        normalized.pop()
        offsets.pop()
    return "".join(normalized), offsets


def _manual_edit_operations(before: str, after: str) -> list[dict[str, object]]:
    if before == after:
        return []
    edits: list[dict[str, object]] = []
    opcodes = SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes()
    groups: list[tuple[int, int, int, int]] = []
    index = 0
    while index < len(opcodes):
        tag, before_start, before_end, after_start, after_end = opcodes[index]
        if tag == "equal":
            index += 1
            continue
        last_before_end, last_after_end = before_end, after_end
        cursor = index + 1
        while cursor + 1 < len(opcodes):
            equal = opcodes[cursor]
            following = opcodes[cursor + 1]
            if equal[0] != "equal" or following[0] == "equal" or equal[2] - equal[1] > 24:
                break
            last_before_end, last_after_end = following[2], following[4]
            cursor += 2
        groups.append((before_start, last_before_end, after_start, last_after_end))
        index = cursor

    for before_start, before_end, after_start, after_end in reversed(groups):
        original = before[before_start:before_end]
        suggested = after[after_start:after_end]
        if not original:
            left_start = max(before.rfind("\n", 0, before_start) + 1, before_start - 24)
            right_break = before.find("\n", before_start)
            right_end = min(len(before) if right_break < 0 else right_break, before_start + 24)
            left, right = before[left_start:before_start], before[before_start:right_end]
            original = left + right
            suggested = left + suggested + right
            before_start = left_start
        if not original:
            raise ResumeDocumentError("仅插入文字的编辑无法安全映射到原排版，请连同相邻文字一起修改后再导出。")
        occurrence = len(_find_occurrences(before[:before_start], original))
        edits.append({"original": original, "suggested": suggested, "occurrence": occurrence})
    return edits


def convert_legacy_doc(source: Path, output_dir: Path) -> Path:
    errors: list[str] = []
    soffice = _find_soffice()
    if soffice:
        try:
            process = subprocess.run(
                [str(soffice), "--headless", "--convert-to", "docx", "--outdir", str(output_dir), str(source)],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            converted = output_dir / f"{source.stem}.docx"
            if process.returncode == 0 and converted.is_file():
                return converted
            errors.append(process.stderr.strip() or process.stdout.strip() or "LibreOffice 转换失败")
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(str(exc))

    try:
        return _convert_with_microsoft_word(source, output_dir)
    except Exception as exc:
        errors.append(str(exc))

    detail = "；".join(item for item in errors if item)
    message = "读取旧版 .doc 需要安装 Microsoft Word（Windows）或 LibreOffice。"
    if detail:
        message += f" 转换详情：{detail}"
    raise ResumeDocumentError(message)


def _find_soffice() -> Path | None:
    located = shutil.which("soffice") or shutil.which("libreoffice")
    if located:
        return Path(located)
    for candidate in (
        Path("C:/Program Files/LibreOffice/program/soffice.exe"),
        Path("C:/Program Files (x86)/LibreOffice/program/soffice.exe"),
    ):
        if candidate.is_file():
            return candidate
    return None


def _convert_with_microsoft_word(source: Path, output_dir: Path) -> Path:
    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:
        raise RuntimeError("未安装 Microsoft Word 转换组件") from exc

    target = output_dir / f"{source.stem}.docx"
    pythoncom.CoInitialize()
    word = None
    document = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        word.AutomationSecurity = 3
        document = word.Documents.Open(str(source.resolve()), ReadOnly=True, AddToRecentFiles=False)
        document.SaveAs2(str(target.resolve()), FileFormat=12)
    finally:
        if document is not None:
            document.Close(False)
        if word is not None:
            word.Quit()
        pythoncom.CoUninitialize()
    return target


def convert_docx_output(source: Path, output_dir: Path, output_format: str) -> Path:
    normalized = str(output_format or "").strip().lower().lstrip(".")
    if normalized not in {"doc", "pdf"}:
        raise ResumeDocumentError("Word 转换仅支持 DOC 和 PDF。")

    errors: list[str] = []
    try:
        return _convert_docx_with_microsoft_word(source, output_dir, normalized)
    except Exception as exc:
        errors.append(f"Microsoft Word：{exc}")

    soffice = _find_soffice()
    if soffice:
        convert_to = "pdf" if normalized == "pdf" else "doc:MS Word 97"
        try:
            process = subprocess.run(
                [str(soffice), "--headless", "--convert-to", convert_to, "--outdir", str(output_dir), str(source)],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            converted = output_dir / f"{source.stem}.{normalized}"
            if process.returncode == 0 and converted.is_file():
                return converted
            errors.append(f"LibreOffice：{process.stderr.strip() or process.stdout.strip() or '转换失败'}")
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"LibreOffice：{exc}")

    detail = "；".join(item for item in errors if item)
    label = "旧版 DOC" if normalized == "doc" else "PDF"
    message = f"导出 {label} 需要安装 Microsoft Word（Windows）或 LibreOffice。"
    if detail:
        message += f" 转换详情：{detail}"
    raise ResumeDocumentError(message)


def _convert_docx_with_microsoft_word(source: Path, output_dir: Path, output_format: str) -> Path:
    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:
        raise RuntimeError("未安装 Microsoft Word 转换组件") from exc

    target = output_dir / f"{source.stem}.{output_format}"
    pythoncom.CoInitialize()
    word = None
    document = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        word.AutomationSecurity = 3
        document = word.Documents.Open(str(source.resolve()), ReadOnly=True, AddToRecentFiles=False)
        if output_format == "pdf":
            document.ExportAsFixedFormat(str(target.resolve()), 17)
        else:
            document.SaveAs2(str(target.resolve()), FileFormat=0)
    finally:
        if document is not None:
            document.Close(False)
        if word is not None:
            word.Quit()
        pythoncom.CoUninitialize()
    if not target.is_file():
        raise RuntimeError("Microsoft Word 未生成目标文件")
    return target


def _iter_document_blocks(document: DocumentObject):
    for child in document.element.body.iterchildren():
        if child.tag.endswith("}p"):
            yield Paragraph(child, document)
        elif child.tag.endswith("}tbl"):
            yield Table(child, document)


def _validate_docx_archive(content: bytes) -> None:
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            members = archive.infolist()
            if len(members) > 2_000:
                raise ResumeDocumentError("Word 文档包含过多内部文件，无法安全读取。")
            if sum(member.file_size for member in members) > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise ResumeDocumentError("Word 文档解压后的内容过大，无法安全读取。")
            if "word/document.xml" not in {member.filename for member in members}:
                raise ResumeDocumentError("该文件不是有效的 Word .docx 文档。")
    except (zipfile.BadZipFile, OSError) as exc:
        raise ResumeDocumentError("Word 文档已损坏或无法读取。") from exc


def _paragraph_to_markdown(paragraph: Paragraph) -> str:
    text = _xml_text(paragraph._p)
    if not text:
        return ""
    style_name = (paragraph.style.name if paragraph.style else "").lower()
    heading = re.search(r"(?:heading|标题)\s*(\d+)", style_name)
    if heading:
        return f"{'#' * min(int(heading.group(1)), 6)} {text}"
    if "list" in style_name or "列表" in style_name:
        return f"- {text}"
    properties = paragraph._p.pPr
    if properties is not None and properties.numPr is not None:
        return f"- {text}"
    return text


def _table_to_markdown(table: Table) -> str:
    rows = [[_xml_text(cell._tc).replace("\n", "<br>") for cell in row.cells] for row in table.rows]
    if not rows or not any(any(cell for cell in row) for row in rows):
        return ""
    width = max(len(row) for row in rows)
    normalized = [row + [""] * (width - len(row)) for row in rows]
    header = "| " + " | ".join(_escape_table_cell(cell) for cell in normalized[0]) + " |"
    separator = "| " + " | ".join("---" for _ in range(width)) + " |"
    body = ["| " + " | ".join(_escape_table_cell(cell) for cell in row) + " |" for row in normalized[1:]]
    return "\n".join([header, separator, *body])


def _escape_table_cell(value: str) -> str:
    return value.replace("|", "\\|")


def _plain_markdown(value: str) -> str:
    value = re.sub(r"!\[([^]]*)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"(?<!\\)[*_`~]", "", value)
    return value.replace("\\|", "|").strip()


def _xml_text(element: object) -> str:
    pieces: list[str] = []
    root = element
    for node in element.iter():
        local_name = str(node.tag).rsplit("}", 1)[-1]
        if local_name == "p" and node is not root and pieces and pieces[-1] != "\n":
            pieces.append("\n")
        elif local_name == "t" and node.text:
            pieces.append(node.text)
        elif local_name == "tab":
            pieces.append(" ")
        elif local_name in {"br", "cr"}:
            pieces.append("\n")
    text = "".join(pieces)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _extract_additional_word_text(content: bytes) -> str:
    candidates: list[str] = []
    with zipfile.ZipFile(BytesIO(content)) as archive:
        names = sorted(
            member.filename
            for member in archive.infolist()
            if member.filename == "word/document.xml"
            or re.fullmatch(r"word/(?:header|footer)\d+\.xml", member.filename)
            or member.filename in {"word/footnotes.xml", "word/endnotes.xml", "word/comments.xml"}
        )
        for name in names:
            try:
                root = ElementTree.fromstring(archive.read(name))
            except ElementTree.ParseError:
                continue
            text = _xml_text(root)
            if text and text not in candidates:
                candidates.append(text)
    return "\n\n".join(candidates).strip()
