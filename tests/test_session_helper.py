from __future__ import annotations

import io
import json
import tomllib
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from jat.core.config import load_session_configs
from jat.capture.session_import import SessionImportError, import_session_payload_to_sessions
from jat.capture.session_helper import HELPER_PROTOCOL_VERSION, _build_handler
from jat.progress.rule_based import fetch_rule_based_applications
from jat.storage import connect_database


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


def test_nested_json_payload_survives_session_round_trip_and_query(tmp_path: Path, monkeypatch) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    request_payload = {
        "head": {"language": "zh-CN", "features": ["campus", "progress"]},
        "filters": [{"type": "campus", "enabled": True, "weight": 1.5}],
        "page": 1,
        "optional": None,
        "empty_object": {},
        "empty_list": [],
    }
    import_session_payload_to_sessions(
        payload={
            "company": "nested-example",
            "base_url": "https://jobs.example.test",
            "headers": {"cookie": "fixture-only", "content-type": "application/json"},
            "applications": {
                "method": "POST", "url": "/api/applications", "items_path": "data.rows",
                "job_title_path": "jobTitle", "status_path": "status", "id_path": "applicationId",
                "payload": request_payload,
            },
        },
        sessions_path=sessions_path,
    )

    raw = tomllib.loads(sessions_path.read_text(encoding="utf-8"))
    assert isinstance(raw["nested-example"]["applications"]["payload_json"], str)
    session = load_session_configs(sessions_path)["nested-example"]
    assert session.applications is not None
    assert session.applications.payload == request_payload
    assert isinstance(session.applications.payload["head"], dict)
    assert isinstance(session.applications.payload["filters"], list)
    assert isinstance(session.applications.payload["filters"][0]["enabled"], bool)
    assert isinstance(session.applications.payload["filters"][0]["weight"], float)
    assert session.applications.payload["optional"] is None

    class FakeResponse(io.BytesIO):
        status = 200
        headers = {"Content-Type": "application/json; charset=utf-8"}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

    sent_payload: dict[str, object] = {}

    def fake_urlopen(request, **_kwargs):
        sent_payload.update(json.loads(request.data.decode("utf-8")))
        response = {"code": 0, "data": {"rows": [{
            "applicationId": "application-1", "jobTitle": "平台工程师", "status": "面试中",
        }]}}
        return FakeResponse(json.dumps(response, ensure_ascii=False).encode("utf-8"))

    monkeypatch.setattr("jat.progress.rule_based.urllib.request.urlopen", fake_urlopen)
    applications = fetch_rule_based_applications(session)
    assert sent_payload == request_payload
    assert [(item.source_id, item.job_title, item.raw_status) for item in applications] == [
        ("application-1", "平台工程师", "面试中"),
    ]


def test_session_import_rejects_unsupported_request_payload_type(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    payload = {
        **SESSION_PAYLOAD,
        "applications": {**SESSION_PAYLOAD["applications"], "payload": {"invalid": object()}},
    }

    try:
        import_session_payload_to_sessions(payload=payload, sessions_path=sessions_path)
    except SessionImportError as exc:
        assert "unsupported type" in str(exc)
    else:
        raise AssertionError("unsupported request payload was accepted")
    assert not sessions_path.exists()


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


def test_complete_capture_replaces_stale_session_headers(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    sessions_path.parent.mkdir(parents=True)
    sessions_path.write_text(
        '''
[bilibili]
enabled = true

[bilibili.headers]
cookie = "session=old"
authorization = "old-token"
user-agent = "old-browser"
''',
        encoding="utf-8",
    )

    import_session_payload_to_sessions(
        payload={
            "company": "bilibili",
            "headers_complete": True,
            "headers": {"cookie": "session=new", "user-agent": "new-browser"},
        },
        sessions_path=sessions_path,
    )

    raw = tomllib.loads(sessions_path.read_text(encoding="utf-8"))
    assert raw["bilibili"]["headers"] == {"cookie": "session=new", "user-agent": "new-browser"}
    assert "headers_complete" not in raw["bilibili"]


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
                "X-JAT-Protocol-Version": str(HELPER_PROTOCOL_VERSION),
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


def test_session_helper_semantic_field_match_endpoint_uses_token_and_metadata_only(tmp_path: Path, monkeypatch) -> None:
    from jat.resume import form_matching

    captured = {}

    def fake_match(fields, candidates, *, config_path=None):
        captured.update(fields=fields, candidates=candidates, config_path=config_path)
        return {"matches": [{"field_id": "f0", "resume_id": "r0", "confidence": 0.9}]}

    monkeypatch.setattr(form_matching, "match_form_fields", fake_match)
    llm_config_path = tmp_path / "llm.toml"
    handler = _build_handler(sessions_path=tmp_path / "sessions.toml", token="secret", llm_config_path=llm_config_path)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        payload = {
            "fields": [{"id": "f0", "label": "工作职责", "module": "experience", "section": "工作经历", "control": "textarea"}],
            "candidates": [{"id": "r0", "module": "experience", "record": "experience:1", "field": "summary", "description": "工作经历中的职责内容"}],
        }
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/semantic-field-match",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Job-Application-Tracker-Token": "secret",
                "X-JAT-Protocol-Version": str(HELPER_PROTOCOL_VERSION),
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))

        assert result == {"ok": True, "matches": [{"field_id": "f0", "resume_id": "r0", "confidence": 0.9}]}
        assert captured["config_path"] == llm_config_path
        assert "value" not in json.dumps({key: captured[key] for key in ("fields", "candidates")}, ensure_ascii=False)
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
                "X-JAT-Protocol-Version": str(HELPER_PROTOCOL_VERSION),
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


def test_session_helper_auto_ingests_capture_to_database(tmp_path: Path) -> None:
    sessions_path = tmp_path / "config" / "sessions.toml"
    database_path = tmp_path / "assets" / "applications.sqlite3"
    handler = _build_handler(
        sessions_path=sessions_path,
        token="secret",
        auto_ingest=True,
        database_path=database_path,
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        payload = {
            "company": "pddglobalhr",
            "companyLabel": "拼多多",
            "mode": "capture",
            "pageUrl": "https://careers.pddglobalhr.com/campus/personal-center?t=example",
            "requests": [
                {
                    "url": "https://careers.pddglobalhr.com/api/careers/api/recruit/position/apply/list",
                    "method": "POST",
                    "requestHeaders": {"cookie": "accessToken=example"},
                    "responseStatus": 200,
                    "responseContentType": "application/json;charset=UTF-8",
                    "responseJson": {
                        "success": True,
                        "errorCode": 1000000,
                        "result": {
                            "list": [
                                {
                                    "applyId": "a744fabf-b343-4d2e-8ee9-14801ce0492f",
                                    "applyTime": "2026-08-04 23:58:52",
                                    "interviewStatus": "应聘终止",
                                    "applyPositionVo": {
                                        "positionId": "efb51bb9-c947-4b8d-b3dd-118a171f3b81",
                                        "positionName": "AI Agent研发工程师",
                                    },
                                },
                                {
                                    "applyId": "3a87662a-869f-4c81-b7e6-4232ce8107d9",
                                    "applyTime": "2026-03-09 18:33:17",
                                    "interviewStatus": "应聘终止",
                                    "applyPositionVo": {
                                        "positionId": "9b7a2544-8afc-4be6-ac65-52bca027bebd",
                                        "positionName": "服务端研发实习生",
                                    },
                                },
                            ],
                            "total": "2",
                        },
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
                "X-JAT-Protocol-Version": str(HELPER_PROTOCOL_VERSION),
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))

        assert result["ok"] is True
        assert result["summary"]["status"] == "synced"
        assert result["summary"]["message"] == "解析成功"
        assert result["summary"]["applications_found"] == 2
        assert result["summary"]["database_rows_written"] == 2
        assert result["summary"]["database_written"] is True
        with connect_database(database_path) as connection:
            rows = connection.execute("SELECT company,job_title,official_progress,company_key FROM applications ORDER BY job_title").fetchall()
        assert [tuple(row) for row in rows] == [
            ("拼多多", "AI Agent研发工程师", "应聘终止", "pddglobalhr"),
            ("拼多多", "服务端研发实习生", "应聘终止", "pddglobalhr"),
        ]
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


def test_session_helper_resume_profile_collect_returns_per_field_results(tmp_path: Path) -> None:
    from jat.storage import save_resume_fill_profile

    database_path = tmp_path / "applications.sqlite"
    save_resume_fill_profile(database_path, "resume-1", {
        "basic": {"name": "Test Candidate"}, "job_intent": {},
        "application_extra": {"custom_fields": {}},
    })
    handler = _build_handler(
        sessions_path=tmp_path / "sessions.toml", token="secret", database_path=database_path,
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/resume-profile/collect",
            data=json.dumps({
                "source_host": "jobs.example.test",
                "fields": [
                    {"label": "学校", "value": "示例大学", "module": "education", "scope": "record", "recordIndex": 0, "section": "教育经历"},
                    {"label": "未知", "value": "值", "module": "unknown", "section": "其他"},
                ],
            }, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Job-Application-Tracker-Token": "secret",
                "X-JAT-Protocol-Version": str(HELPER_PROTOCOL_VERSION),
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))

        assert result["ok"] is True
        assert result["saved"] == 1
        assert result["skipped"] == 0
        assert [item["status"] for item in result["results"]] == ["saved", "error"]
        assert result["results"][1]["reason"] == "资料模块不受支持"
        assert result["profile"]["profile"]["application_extra"]["custom_fields"]
    finally:
        server.shutdown()
        server.server_close()


