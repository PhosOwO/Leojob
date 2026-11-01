from __future__ import annotations

import base64
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from jat.dashboard import _build_handler
from jat.dashboard.page import html_page


RESUME = """# 张三 - 后端开发工程师
13812345678 | zhangsan@example.com

## 实习经历

##### 腾讯 | 后台开发
Golang 开发实习
2024.03 - 2024.09
- 负责微服务拆分，QPS 提升 40%

## 教育背景

2021.09 - 2025.06
华中科技大学
计算机科学与技术 - 本科

## 专业技能

- 编程语言：Golang、Python
"""

JSON_RESUME = {
    "basics": {"name": "张三", "label": "后端开发工程师", "email": "zhangsan@example.com"},
    "work": [{"company": "腾讯", "position": "Golang 开发实习", "startDate": "2024-03",
              "endDate": "2024-09", "highlights": ["负责微服务拆分"]}],
    "education": [{"institution": "华中科技大学", "area": "计算机科学与技术", "studyType": "本科",
                   "startDate": "2021-09", "endDate": "2025-06"}],
    "skills": [{"name": "编程语言", "keywords": ["Golang", "Python"]}],
}


def _post(port: int, route: str, payload: dict[str, object]) -> dict[str, object]:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{route}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return json.loads(exc.read().decode("utf-8"))


def _start_server(tmp_path: Path) -> tuple[ThreadingHTTPServer, int]:
    config_dir = tmp_path / "config"
    config_dir.mkdir(exist_ok=True)
    handler = _build_handler(
        database_path=tmp_path / "applications.sqlite3",
        sessions_path=config_dir / "sessions.toml",
        captures_dir=config_dir / "captures",
        jd_categories_path=config_dir / "jd_categories.json",
        llm_config_path=config_dir / "llm.toml",
        opportunities_path=None,
        opportunities_sheet=None,
        job_catalog_path=config_dir / "job_catalog.json",
        job_marks_path=config_dir / "job_marks.json",
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_port


def test_preview_endpoint_renders_template_and_clamps_settings(tmp_path: Path) -> None:
    server, port = _start_server(tmp_path)
    try:
        result = _post(port, "/api/resume/preview", {
            "markdown": RESUME,
            "template": "blueprint",
            "settings": {"accent": "#0756a5", "top": 999, "lineHeight": 1.7},
        })
        assert result["ok"] is True
        assert result["template"] == "blueprint"
        assert 'class="rstpl rstpl-blueprint"' in result["html"]
        assert "--rs-accent:#0756a5" in result["style"]
        assert "padding:150.0px" in result["style"]
    finally:
        server.shutdown()
        server.server_close()


def test_preview_endpoint_rejects_unknown_template(tmp_path: Path) -> None:
    server, port = _start_server(tmp_path)
    try:
        result = _post(port, "/api/resume/preview", {"markdown": RESUME, "template": "pikachu"})
        assert result["ok"] is False
        assert "模板" in result["error"]
    finally:
        server.shutdown()
        server.server_close()


def test_checks_endpoint_returns_local_report(tmp_path: Path) -> None:
    server, port = _start_server(tmp_path)
    try:
        result = _post(port, "/api/resume/checks", {"resume_text": RESUME})
        assert result["ok"] is True
        report = result["report"]
        assert report["score"] >= 90
        codes = {finding["code"] for finding in report["findings"]}
        assert "THIN_RESUME" in codes
        assert {entry["category"] for entry in report["categories"]} == {
            "contact", "basics", "dates", "sections",
        }
        assert "jd_coverage" not in result
    finally:
        server.shutdown()
        server.server_close()


def test_checks_endpoint_covers_pasted_jd(tmp_path: Path) -> None:
    server, port = _start_server(tmp_path)
    try:
        result = _post(port, "/api/resume/checks", {
            "resume_text": RESUME,
            "jd_text": "任职要求：熟悉 Golang、Kubernetes 和分布式系统，了解高并发场景。",
        })
        assert result["ok"] is True
        coverage = result["jd_coverage"]
        assert coverage["total_terms"] > 0
        # Golang 按别名表规范化为 go（K8s→Kubernetes 同理）。
        assert "go" in [term["term"] for term in coverage["terms"]]
        assert set(coverage["matched_terms"]) | set(coverage["missing_terms"]) >= {"go", "kubernetes"}
    finally:
        server.shutdown()
        server.server_close()


def test_checks_endpoint_rejects_empty_resume(tmp_path: Path) -> None:
    server, port = _start_server(tmp_path)
    try:
        result = _post(port, "/api/resume/checks", {"resume_text": "   "})
        assert result["ok"] is False
    finally:
        server.shutdown()
        server.server_close()


def test_jsonresume_import_via_unified_endpoint(tmp_path: Path) -> None:
    server, port = _start_server(tmp_path)
    try:
        result = _post(port, "/api/resume/import", {
            "filename": "resume.json",
            "content_base64": base64.b64encode(
                json.dumps(JSON_RESUME, ensure_ascii=False).encode("utf-8")
            ).decode("ascii"),
        })
        assert result["ok"] is True
        assert result["source_format"] == "json"
        assert "## 实习经历" in result["markdown"]
        assert "张三" in result["markdown"]
    finally:
        server.shutdown()
        server.server_close()


def test_jsonresume_export_via_unified_endpoint(tmp_path: Path) -> None:
    server, port = _start_server(tmp_path)
    try:
        result = _post(port, "/api/resume/export", {"output_format": "json", "resume_text": RESUME})
        assert result["ok"] is True
        assert result["output_format"] == "json"
        data = json.loads(base64.b64decode(result["content_base64"]).decode("utf-8"))
        assert data["basics"]["name"] == "张三"
        assert data["work"][0]["company"] == "腾讯"
    finally:
        server.shutdown()
        server.server_close()


def test_frontend_exposes_local_checks_and_jsonresume() -> None:
    static_dir = Path(__file__).parents[1] / "src" / "jat" / "dashboard" / "static"
    index = (static_dir / "index.html").read_text(encoding="utf-8")
    resume_view = (static_dir / "js" / "views" / "resume.js").read_text(encoding="utf-8")
    api_routes = (static_dir / "js" / "api.js").read_text(encoding="utf-8")

    assert 'id="localChecksButton"' in index
    assert "function runLocalChecks()" in resume_view
    assert "DashboardApiRoutes.resumeChecks" in resume_view
    assert 'resumeChecks: "/api/resume/checks"' in api_routes
    assert ".json" in index
    assert 'data-export-format="json"' in index
