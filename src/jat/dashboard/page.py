from __future__ import annotations

from pathlib import Path


STATIC_DIR = Path(__file__).with_name("static")
CSS_FILES = ("tokens.css", "base.css", "app.css", "workspace.css")
JS_FILES = (
    "api.js",
    "app-state.js",
    "views/resume.js",
    "views/opportunities.js",
    "views/applications.js",
    "shared/feedback.js",
    "app.js",
)


def index_page() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


def html_page() -> str:
    """Render a self-contained page for compatibility with existing diagnostics."""
    page = index_page()
    stylesheet_tags = "\n".join(
        f'  <link rel="stylesheet" href="/static/css/{name}">' for name in CSS_FILES
    )
    stylesheet_text = "\n".join(
        (STATIC_DIR / "css" / name).read_text(encoding="utf-8") for name in CSS_FILES
    )
    page = page.replace(stylesheet_tags, f"  <style>\n{stylesheet_text}\n  </style>", 1)

    script_tags = "\n".join(
        f'  <script src="/static/js/{name}" defer></script>' for name in JS_FILES
    )
    script_text = "\n".join(
        (STATIC_DIR / "js" / name).read_text(encoding="utf-8") for name in JS_FILES
    )
    page = page.replace(script_tags, f"  <script>\n{script_text}\n  </script>", 1)
    return page
