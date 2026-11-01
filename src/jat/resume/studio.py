"""简历工坊 rendering engine, modelled on DiyJobResume (PolyForm Noncommercial).

Their studio treats a resume as typed markdown lines (name / section / entry /
sub-headings / bullets / ordered items / text) rendered onto an A4 sheet by one
of several template styles, with fine-grained typography settings and a local
document library. This module reimplements the same grammar and settings surface
server-side with full HTML escaping. The browser also has a mirror renderer for
real pagination; this module stays the canonical, testable fallback.
"""

from __future__ import annotations

import html
import re
from typing import Any


TEMPLATE_LABELS = {
    "classic": "经典 · 蓝线分区",
    "blueprint": "蓝图 · 研发履历",
    "inkline": "黑线 · 专业履历",
    "tagline": "标签 · 技术履历",
    "redline": "红序 · 系统架构",
    "qinglan": "青岚 · 工程实践",
}
VALID_TEMPLATES = frozenset(TEMPLATE_LABELS)

LINE_KINDS = ("name", "section", "entry", "h4", "h5", "h6", "bullet", "ordered", "text")
TYPE_KINDS = ("name", "section", "entry", "text", "bullet", "ordered", "h4", "h5", "h6")
DEFAULT_TYPES = {
    "name": {"size": 26.0, "before": 0.0, "after": 0.0},
    "section": {"size": 17.0, "before": 2.0, "after": 2.0},
    "entry": {"size": 15.0, "before": 3.0, "after": 2.0},
    "text": {"size": 14.0, "before": 0.0, "after": 0.0},
    "bullet": {"size": 14.0, "before": 1.0, "after": 1.0},
    "ordered": {"size": 14.0, "before": 1.0, "after": 1.0},
    "h4": {"size": 16.0, "before": 4.0, "after": 2.0},
    "h5": {"size": 15.0, "before": 3.0, "after": 2.0},
    "h6": {"size": 14.0, "before": 2.0, "after": 2.0},
}
SIZE_RANGE = (1.0, 300.0)
SPACING_RANGE = (0.0, 40.0)
MARGIN_RANGE = (12.0, 150.0)
LINE_HEIGHT_RANGE = (1.1, 2.2)

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET_RE = re.compile(r"^[-*]\s+(.*)$")
_ORDERED_RE = re.compile(r"^(\d+)[.)]\s+(.*)$")
_ACCENT_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_SAFE_LINK_RE = re.compile(r"^(?:https?://|mailto:)[^\s<>\"']+$", re.IGNORECASE)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_INLINE_LINK_RE = re.compile(r"\[([^\]\n]+)\]\(([^)\s]+)\)")
_INLINE_UNDERLINE_RE = re.compile(r"&lt;u&gt;(.*?)&lt;/u&gt;", re.DOTALL)
_INLINE_STRIKE_RE = re.compile(r"~~([^~\n]+)~~")
_INLINE_BOLD_RE = re.compile(r"\*\*([^*\n]+)\*\*")
_INLINE_ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")
_INLINE_TOKEN_RE = re.compile(r"\ue000(\d+)\ue001")


class StudioSettingsError(ValueError):
    pass


def parse_lines(markdown: str) -> list[dict[str, Any]]:
    """Split markdown into typed lines, mirroring DiyJobResume's line grammar."""
    lines: list[dict[str, Any]] = []
    for raw in (markdown or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        # 保留行尾空格：空列表项序列化为 "- "，去掉空格后会被误判为正文。
        if not raw.strip():
            lines.append({"kind": "blank", "text": ""})
            continue
        heading = _HEADING_RE.match(raw)
        if heading:
            kinds = ("name", "section", "entry", "h4", "h5", "h6")
            lines.append({"kind": kinds[len(heading.group(1)) - 1], "text": heading.group(2).strip()})
            continue
        bullet = _BULLET_RE.match(raw)
        if bullet:
            lines.append({"kind": "bullet", "text": bullet.group(1).strip()})
            continue
        ordered = _ORDERED_RE.match(raw)
        if ordered:
            lines.append({
                "kind": "ordered",
                "text": ordered.group(2).strip(),
                "order": max(1, int(ordered.group(1))),
            })
            continue
        lines.append({"kind": "text", "text": raw.strip()})
    return lines


def _num(value: Any, fallback: float, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, number))


def _color(value: Any, fallback: str) -> str:
    text = str(value or "").strip()
    return text if _ACCENT_RE.match(text) else fallback


def normalize_settings(settings: dict[str, Any] | None) -> dict[str, Any]:
    """Clamp user settings into safe ranges, filling defaults like DiyJobResume does."""
    raw = settings if isinstance(settings, dict) else {}
    types_raw = raw.get("types") if isinstance(raw.get("types"), dict) else {}
    types: dict[str, dict[str, float]] = {}
    for kind in TYPE_KINDS:
        kind_raw = types_raw.get(kind) if isinstance(types_raw.get(kind), dict) else {}
        fallback = DEFAULT_TYPES[kind]
        types[kind] = {
            "size": _num(kind_raw.get("size"), fallback["size"], *SIZE_RANGE),
            "before": _num(kind_raw.get("before"), fallback["before"], *SPACING_RANGE),
            "after": _num(kind_raw.get("after"), fallback["after"], *SPACING_RANGE),
        }
    header_align = str(raw.get("headerAlign") or "template")
    return {
        "template": str(raw.get("template") or "classic"),
        "headerAlign": header_align if header_align in ("template", "left", "center") else "template",
        "top": _num(raw.get("top"), 31.0, *MARGIN_RANGE),
        "bottom": _num(raw.get("bottom"), 28.0, *MARGIN_RANGE),
        "left": _num(raw.get("left"), 42.0, *MARGIN_RANGE),
        "right": _num(raw.get("right"), 42.0, *MARGIN_RANGE),
        "color": _color(raw.get("color"), "#171717"),
        "accent": _color(raw.get("accent"), "#1f7a4d"),
        "font": str(raw.get("font") or "sans") if str(raw.get("font") or "sans") in ("sans", "serif", "nunito") else "sans",
        "lineHeight": _num(raw.get("lineHeight"), 1.5, *LINE_HEIGHT_RANGE),
        "types": types,
    }


def _esc(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def _inline(text: object) -> str:
    """Escape first, then allow a small safe markdown subset.

    Supported: **bold**, *italic*, <u>underline</u>, ~~strike~~, `code` and
    [label](https://…). Raw HTML is never trusted; links are scheme-checked.
    """
    source = _esc(text)
    tokens: list[str] = []

    def keep(fragment: str) -> str:
        tokens.append(fragment)
        return f"\ue000{len(tokens) - 1}\ue001"

    source = _INLINE_CODE_RE.sub(lambda match: keep(f"<code>{match.group(1)}</code>"), source)
    source = _INLINE_UNDERLINE_RE.sub(lambda match: keep(f"<u>{match.group(1)}</u>"), source)
    source = _INLINE_STRIKE_RE.sub(r"<s>\1</s>", source)
    source = _INLINE_BOLD_RE.sub(r"<strong>\1</strong>", source)
    source = _INLINE_ITALIC_RE.sub(r"<em>\1</em>", source)

    def link(match: re.Match[str]) -> str:
        href = match.group(2)
        if not _SAFE_LINK_RE.match(href):
            return match.group(0)
        return keep(
            f'<a href="{href}" target="_blank" rel="noopener noreferrer">{match.group(1)}</a>'
        )

    source = _INLINE_LINK_RE.sub(link, source)

    def restore(match: re.Match[str]) -> str:
        index = int(match.group(1))
        return tokens[index] if 0 <= index < len(tokens) else match.group(0)

    return _INLINE_TOKEN_RE.sub(restore, source)


def _render_entry(text: str) -> str:
    cells = text.split(" | ")
    return "".join(
        f'<span class="entry-cell">{_inline(cell) or "<br>"}</span>' for cell in cells
    )


def _render_blocks(lines: list[dict[str, Any]]) -> str:
    """Render typed lines into blocks; consecutive bullets/orders group into lists."""
    parts: list[str] = []
    list_kind: str | None = None
    list_items: list[str] = []
    previous_kind = ""

    def flush_list() -> None:
        nonlocal list_kind, list_items
        if not list_items:
            list_kind = None
            return
        tag = "ol" if list_kind == "ordered" else "ul"
        parts.append(f'<{tag} class="rs-list">{"".join(f"<li>{_inline(item)}</li>" for item in list_items)}</{tag}>')
        list_kind = None
        list_items = []

    for line in lines:
        kind, text = line["kind"], str(line.get("text") or "")
        if kind in ("bullet", "ordered"):
            if list_kind != kind:
                flush_list()
                list_kind = kind
            list_items.append(text)
            previous_kind = kind
            continue
        flush_list()
        if kind == "blank":
            continue
        if kind == "name":
            parts.append(f'<h1 class="rs-name">{_inline(text)}</h1>')
        elif kind == "section":
            parts.append(f'<h2 class="rs-section">{_inline(text)}</h2>')
        elif kind == "entry":
            parts.append(f'<h3 class="rs-entry">{_render_entry(text)}</h3>')
        elif kind in ("h4", "h5", "h6"):
            level = {"h4": 4, "h5": 5, "h6": 6}[kind]
            parts.append(f'<h{level} class="rs-{kind}">{_inline(text)}</h{level}>')
        else:
            contact = " rs-contact" if previous_kind == "name" else ""
            parts.append(f'<p class="rs-text{contact}">{_inline(text)}</p>')
        previous_kind = kind
    flush_list()
    return "".join(parts)


def _paper_style(settings: dict[str, Any]) -> str:
    types = settings["types"]
    variables = [
        f"--rs-accent:{settings['accent']}",
        f"--rs-color:{settings['color']}",
        f"--rs-line-height:{settings['lineHeight']}",
    ]
    for kind in TYPE_KINDS:
        entry = types[kind]
        variables.append(f"--rs-size-{kind}:{entry['size']}px")
        variables.append(f"--rs-before-{kind}:{entry['before']}px")
        variables.append(f"--rs-after-{kind}:{entry['after']}px")
    font_stack = (
        '"Noto Serif SC", "Source Han Serif SC", Georgia, "Microsoft YaHei", serif'
        if settings["font"] == "serif"
        else '"Nunito", "Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif'
        if settings["font"] == "nunito"
        else '"Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif'
    )
    variables.append(f"--rs-font:{font_stack}")
    return (
        f"padding:{settings['top']}px {settings['right']}px {settings['bottom']}px {settings['left']}px; "
        + " ".join(variables) + ";"
    )


def render_paper(markdown: str, template: str = "classic", settings: dict[str, Any] | None = None) -> dict[str, str]:
    """Render one resume onto paper HTML + the paper's inline style string."""
    if template not in VALID_TEMPLATES:
        raise ValueError("模板不存在，请重新选择。")
    safe = normalize_settings(settings)
    lines = parse_lines(markdown)
    body = _render_blocks(lines)
    if not body:
        raise ValueError("简历内容为空，请先填写内容。")
    template_class = f"rstpl-{template}"
    return {
        "html": f'<div class="rstpl {template_class}">{body}</div>',
        "style": _paper_style(safe),
        "template": template,
    }
