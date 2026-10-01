from __future__ import annotations

from pathlib import Path

from job_excel.config import load_session_configs
from job_excel.fetch_import import import_fetch_to_sessions, parse_fetch


KUAISHOU_FETCH = """
fetch("https://campus.kuaishou.cn/recruit/campus/e/api/v1/apply/record/list?pageSize=0", {
  "headers": {
    "accept": "application/json, text/plain, */*",
    "accept-language": "zh-CN,zh;q=0.9"
  },
  "referrer": "https://campus.kuaishou.cn/",
  "body": null,
  "method": "GET",
  "mode": "cors",
  "credentials": "include"
});
"""


def test_parse_fetch_extracts_url_method_and_headers() -> None:
    parsed = parse_fetch(KUAISHOU_FETCH)

    assert parsed["base_url"] == "https://campus.kuaishou.cn"
    assert parsed["method"] == "GET"
    assert parsed["headers"] == {
        "accept": "application/json, text/plain, */*",
        "accept-language": "zh-CN,zh;q=0.9",
    }


def test_import_fetch_updates_kuaishou_session_config(tmp_path: Path) -> None:
    sessions_path = tmp_path / "sessions.toml"
    sessions_path.write_text(
        """
[kuaishou]
enabled = false
base_url = "https://campus.kuaishou.cn"

[kuaishou.headers]
cookie = "SESSION=example"
""".strip(),
        encoding="utf-8",
    )

    import_fetch_to_sessions(
        company="kuaishou",
        fetch_text=KUAISHOU_FETCH,
        sessions_path=sessions_path,
    )

    config = load_session_configs(sessions_path)["kuaishou"]

    assert config.enabled is True
    assert config.headers["cookie"] == "SESSION=example"
    assert config.headers["accept"] == "application/json, text/plain, */*"
    assert config.applications is not None
    assert config.applications.url == "/recruit/campus/e/api/v1/apply/record/list?pageSize=0"
    assert config.applications.items_path == "result.list"
    assert config.applications.job_title_path == "applyPositionName"
    assert config.applications.status_path == "applyStageCode"
    assert config.applications.id_path == "applyCode"
