from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from jat.core.config import load_session_configs
from jat.capture.session_import import SessionImportError, import_session_payload_to_sessions
from jat.capture.session_helper import _build_handler


SESSION_PAYLOAD = {
    "company": "kuaishou",
    "base_url": "https://campus.kuaishou.cn",
    "headers": {
        "cookie": "SESSION=example",
        "accept": "application/json, text/plain, */*",
    },
    "applications": {
        "method": "GET",
        "url": "/recruit/campus/e/api/v1/apply/record/list?pageSize=0",
        "items_path": "result.list",
        "job_title_path": "applyPositionName",
        "status_path": "applyStageCode",
        "id_path": "applyCode",
    },
}


def test_import_session_payload_to_sessions(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"

    import_session_payload_to_sessions(
        payload=SESSION_PAYLOAD,
        sessions_path=sessions_path,
    )

    config = load_session_configs(sessions_path)["kuaishou"]
    assert config.enabled is True
    assert config.base_url == "https://campus.kuaishou.cn"
    assert config.headers["cookie"] == "SESSION=example"
    assert config.applications is not None
    assert config.applications.items_path == "result.list"


def test_import_session_payload_accepts_new_company(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    payload = {
        **SESSION_PAYLOAD,
        "company": "小红书",
        "base_url": "https://job.xiaohongshu.com",
    }

    import_session_payload_to_sessions(
        payload=payload,
        sessions_path=sessions_path,
    )

    config = load_session_configs(sessions_path)["小红书"]
    assert config.enabled is True
    assert config.base_url == "https://job.xiaohongshu.com"


def test_import_session_payload_rejects_missing_auth(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    payload = {
        **SESSION_PAYLOAD,
        "headers": {
            "cookie": "",
            "accept": "application/json",
        },
    }

    try:
        import_session_payload_to_sessions(
            payload=payload,
            sessions_path=sessions_path,
        )
    except SessionImportError as exc:
        assert "missing cookie, authorization, or csrf token" in str(exc)
    else:
        raise AssertionError("empty auth payload was accepted")


def test_import_session_payload_does_not_overwrite_existing_cookie_with_empty_value(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    sessions_path.parent.mkdir(parents=True)
    sessions_path.write_text(
        """
[kuaishou]
enabled = true
base_url = "https://campus.kuaishou.cn"

[kuaishou.headers]
cookie = "SESSION=existing"
""".strip(),
        encoding="utf-8",
    )
    payload = {
        **SESSION_PAYLOAD,
        "headers": {
            "cookie": "",
            "accept": "application/json",
        },
    }

    import_session_payload_to_sessions(
        payload=payload,
        sessions_path=sessions_path,
    )

    config = load_session_configs(sessions_path)["kuaishou"]
    assert config.headers["cookie"] == "SESSION=existing"
    assert config.headers["accept"] == "application/json"


def test_import_session_payload_accepts_csrf_token_without_cookie(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    payload = {
        **SESSION_PAYLOAD,
        "company": "netease",
        "base_url": "https://campus.163.com",
        "headers": {
            "csrftoken": "csrf-example",
            "accept": "application/json, text/plain, */*",
        },
        "applications": {
            "method": "GET",
            "url": "/api/campuspc/apply/find?timeStamp=1",
            "items_path": "TODO",
            "job_title_path": "TODO",
            "status_path": "TODO",
            "id_path": "TODO",
        },
    }

    import_session_payload_to_sessions(
        payload=payload,
        sessions_path=sessions_path,
    )

    config = load_session_configs(sessions_path)["netease"]
    assert config.enabled is True
    assert config.headers["csrftoken"] == "csrf-example"
    assert config.headers["accept"] == "application/json, text/plain, */*"


def test_session_helper_import_session_endpoint(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    handler = _build_handler(sessions_path=sessions_path, token="secret")
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        url = f"http://127.0.0.1:{server.server_port}/import-session"
        request = urllib.request.Request(
            url,
            data=json.dumps(SESSION_PAYLOAD).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Job-Application-Tracker-Token": "secret",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))

        assert result["ok"] is True
        assert load_session_configs(sessions_path)["kuaishou"].headers["cookie"] == "SESSION=example"
    finally:
        server.shutdown()
        server.server_close()


def test_session_helper_import_capture_endpoint(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    handler = _build_handler(sessions_path=sessions_path, token="secret")
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        payload = {
            "company": "dji",
            "mode": "manual_query",
            "provider": "moka",
            "pageUrl": "https://apply.careers.dji.com/candidate/applications/deliver-query/dji",
            "requests": [
                {
                    "url": "https://apply.careers.dji.com/api/deliver-query",
                    "method": "POST",
                    "requestHeaders": {"cookie": "session=example"},
                    "requestBody": {"orgId": "dji", "language": "zh-CN"},
                    "responseStatus": 200,
                    "responseJson": {
                        "data": {
                            "data": {
                                "applications": [
                                    {"id": 1, "jobTitle": "AI全栈", "stage": "笔试"}
                                ]
                            }
                        }
                    },
                }
            ],
        }
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/import-capture",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Job-Application-Tracker-Token": "secret",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))

        assert result["ok"] is True
        capture_path = tmp_path / "config" / "captures" / "dji-latest.json"
        assert capture_path.exists()
        assert json.loads(capture_path.read_text(encoding="utf-8"))["company"] == "dji"

        config = load_session_configs(sessions_path)["dji"]
        assert config.mode == "manual_query"
        assert config.provider == "moka"
        assert config.headers["cookie"] == "session=example"
        assert config.applications is not None
        assert config.applications.url == "/api/deliver-query"
        assert config.applications.items_path == "data.data.applications"
    finally:
        server.shutdown()
        server.server_close()


def test_session_helper_rejects_bad_token(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    handler = _build_handler(sessions_path=sessions_path, token="secret")
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/import-session",
            data=json.dumps(SESSION_PAYLOAD).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Job-Application-Tracker-Token": "wrong",
            },
            method="POST",
        )

        try:
            urllib.request.urlopen(request, timeout=5)
        except urllib.error.HTTPError as exc:
            assert exc.code == 401
        else:
            raise AssertionError("helper accepted a bad token")
    finally:
        server.shutdown()
        server.server_close()


