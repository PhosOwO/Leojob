from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit


STATIC_DIR = Path(__file__).with_name("static")
_LOCAL_ASSET_TAG = re.compile(
    r'(?:<link\s+rel="stylesheet"\s+href="/static/css/(?P<css>[^"]+)"\s*>|'
    r'<script\s+src="/static/js/(?P<js>[^"]+)"\s+defer></script>)'
)


def index_page() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


def demo_home_page() -> str:
    return (STATIC_DIR / "demo-home.html").read_text(encoding="utf-8")


def html_page() -> str:
    """Inline index.html's local assets for compatibility with existing diagnostics."""
    page = index_page()
    stylesheet_text: list[str] = []
    script_text: list[str] = []

    def collect_asset(match: re.Match[str]) -> str:
        css_name = match.group("css")
        js_name = match.group("js")
        if css_name is not None:
            asset_name = urlsplit(css_name).path
            stylesheet_text.append((STATIC_DIR / "css" / asset_name).read_text(encoding="utf-8"))
        elif js_name is not None:
            asset_name = urlsplit(js_name).path
            script_text.append((STATIC_DIR / "js" / asset_name).read_text(encoding="utf-8"))
        return ""

    page = _LOCAL_ASSET_TAG.sub(collect_asset, page)
    if stylesheet_text:
        bundled_stylesheets = "\n".join(stylesheet_text)
        page = page.replace("</head>", f"  <style>\n{bundled_stylesheets}\n  </style>\n</head>", 1)
    if script_text:
        bundled_scripts = "\n".join(script_text)
        page = page.replace("</body>", f"  <script>\n{bundled_scripts}\n  </script>\n</body>", 1)
    return page
