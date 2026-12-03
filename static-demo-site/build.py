from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SITE = Path(__file__).resolve().parent
SOURCE = ROOT / "src" / "jat" / "dashboard" / "static"


def build() -> None:
    static_target = SITE / "static"
    shutil.copytree(SOURCE, static_target, dirs_exist_ok=True)

    # The copied Dashboard remains the source of truth for page structure and styling.
    for path in static_target.rglob("*.css"):
        text = path.read_text(encoding="utf-8")
        text = text.replace('url("/static/', 'url("../').replace("url('/static/", "url('../")
        path.write_text(text, encoding="utf-8")
    for path in static_target.rglob("*.js"):
        text = path.read_text(encoding="utf-8")
        text = text.replace('"/static/', '"./static/').replace("'/static/", "'./static/")
        if path.name == "demo.js":
            text = text.replace('homeLink.href = "/";', 'homeLink.href = "./";')
        path.write_text(text, encoding="utf-8")

    html = (SOURCE / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/', 'href="./static/').replace('src="/static/', 'src="./static/')
    demo_version = hashlib.sha256(
        (SITE / "data.js").read_bytes()
        + (SITE / "static-demo-adapter.js").read_bytes()
        + (SITE / "static-demo-ui.js").read_bytes()
    ).hexdigest()[:12]
    html = re.sub(
        r'(<button id="capturePreviewTab"[\s\S]*?aria-controls="capturePreviewPanel") hidden>([\s\S]*?)</button>',
        r'\1>捕获体验</button>',
        html,
        count=1,
    )
    html = html.replace(
        '<script src="./static/js/api.js" defer></script>',
        f'<script src="./data.js?v={demo_version}"></script>\n'
        f'<script src="./static-demo-adapter.js?v={demo_version}"></script>\n'
        '<script src="./static/js/api.js" defer></script>',
        1,
    )
    html = html.replace(
        '<script src="./static/js/agent-chat.js" defer></script>',
        '<script src="./static/js/agent-chat.js" defer></script>\n'
        '<script src="./static/js/demo.js" defer></script>\n'
        f'<script src="./static-demo-ui.js?v={demo_version}" defer></script>',
        1,
    )
    html = html.replace(
        '<link rel="stylesheet" href="./static/css/workspace.css?v=apply-module-actions-2">',
        '<link rel="stylesheet" href="./static/css/workspace.css?v=apply-module-actions-2">\n'
        '<link rel="stylesheet" href="./static-demo-overrides.css">',
        1,
    )
    (SITE / "index.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    build()
