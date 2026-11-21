from __future__ import annotations

import io
import json
from pathlib import Path

from jat.capture.discovery import candidates_for_llm, discover_candidates
from jat.capture import applications_from_capture
from jat.capture.ingest import _process_rule_proposal, ingest_capture_payload, integrate_saved_capture
from jat.capture.rules import CaptureRule, applications_from_rule, applications_from_rules, load_builtin_rules
from jat.capture.session_import import import_session_payload_to_sessions
from jat.core.config import load_session_configs
from jat.core.models import ApplicationEndpointConfig, SessionConfig
from jat.dashboard.data import read_database_table
from jat.progress.rule_based import fetch_rule_based_applications
from jat.storage import (connect_database, get_capture_rule_proposal, list_applications,
                         load_user_capture_rules, pending_capture_rule_proposals,
                         save_user_capture_rule, set_user_capture_rule_status)


UNKNOWN_CAPTURE = {
    "company": "acmejobs", "companyLabel": "Acme Jobs", "mode": "capture",
    "pageUrl": "https://jobs.example.test/me/applications",
    "requests": [{"url": "https://jobs.example.test/api/me/records", "method": "POST", "responseStatus": 200,
        "requestHeaders": {"cookie": "session=local-test"},
        "responseJson": {"ok": True, "data": {"rows": [{"recordNo": "app-001", "createdOn": "2026-10-01",
            "appliedRole": {"name": "后端开发工程师"}, "flowText": "笔试中"}]}}}],
}


PDD_CAPTURE = {
    "company": "pddglobalhr", "companyLabel": "拼多多", "pageUrl": "https://careers.pddglobalhr.com/me",
    "requests": [{"url": "https://careers.pddglobalhr.com/api/careers/api/recruit/position/apply/list", "method": "POST",
        "responseStatus": 200, "responseJson": {"success": True, "result": {"list": [{
            "applyId": "pdd-001", "applyTime": "2026-08-04", "interviewStatus": "应聘终止",
            "applyPositionVo": {"positionName": "AI Agent研发工程师"}}]}}}],
}


ANKER_CAPTURE = {
    "company": "anker-in-jobs-feishu-cn",
    "companyLabel": "Anker",
    "pageUrl": "https://anker-in.jobs.feishu.cn/campushirecn/position/application?share_token=fixture-only",
    "requests": [{
        "url": "https://anker-in.jobs.feishu.cn/api/v1/search/user/applications",
        "method": "POST",
        "requestHeaders": {"cookie": "fixture-session"},
        "requestBodyCaptured": True,
        "requestBody": {"page": 1, "page_size": 20},
        "responseStatus": 200,
        "responseContentType": "application/json; charset=utf-8",
        "responseBodyCaptured": True,
        "responseParseStatus": "json",
        "responseJson": {
            "code": 0,
            "error": None,
            "message": "",
            "data": {"delivery_list": [
                {"application_id": "fixture-apply-1", "current_stage": {"stage_id": 0},
                 "job_post_info": {"title": "嵌入式软件工程师", "city_list": [{"name": "Shenzhen"}],
                                   "process_type": 4, "active_status": 1}},
                {"application_id": "fixture-apply-2", "current_stage": {"stage_id": 42},
                 "job_post_info": {"title": "供应链产品经理", "city_list": [{"name": "Shanghai"}],
                                   "process_type": 7, "active_status": 2}},
            ]},
        },
    }],
}


BAIDU_CAPTURE = {
    "company": "talent-baidu-com",
    "companyLabel": "Baidu",
    "pageUrl": "https://talent.baidu.com/jobs/center",
    "requests": [{
        "url": "https://talent.baidu.com/resume/deliver/list/new?recruitType=campus",
        "method": "GET",
        "responseStatus": 200,
        "responseJson": {"status": "ok", "data": [
            {"id": "fixture-application-1", "jobId": "fixture-job-1", "postName": "Platform Engineer",
             "statusName": "", "submitDate": 1791234567000,
             "applyProcessStatusDTOList": [{"officialName": "stale process label"}]},
            {"id": "fixture-application-2", "jobId": "fixture-job-2", "postName": "Product Designer",
             "statusName": "简历筛选", "submitDate": 1791234568000},
        ]},
    }],
}


def _fixture_rule_proposal(company: str, candidates: list[dict[str, object]]) -> dict[str, object]:
    candidate = candidates[0]
    paths = candidate["field_paths"]
    assert isinstance(paths, dict)
    def first(name: str) -> str | None:
        values = paths.get(name)
        return values[0] if isinstance(values, list) and values else None
    return {
        "selected_request_index": candidate["request_index"],
        "confidence": 0.95,
        "pagination_fields": [],
        "rule": {
            "items_path": candidate["array_path"],
            "job_title_path": first("job_title"),
            "status_path": first("status"),
            "id_path": first("application_id"),
            "applied_at_path": first("applied_at"),
        },
        "reason": "Synthetic structural fixture.",
    }


def test_baidu_post_name_is_discovered_without_builtin_rule() -> None:
    candidates = discover_candidates(BAIDU_CAPTURE)
    assert candidates
    assert candidates[0].url_path == "/resume/deliver/list/new"
    assert candidates[0].array_path == "data"
    assert candidates[0].job_title_path == "postName"
    assert candidates[0].status_path == "statusName"
    assert candidates[0].status_paths == ("statusName",)
    assert candidates[0].id_path == "id"
    assert candidates[0].applied_at_path == "submitDate"

    applications = applications_from_capture(BAIDU_CAPTURE, company="talent-baidu-com")
    assert len(applications) == 2
    assert {application.source_id for application in applications} == {
        "fixture-application-1", "fixture-application-2",
    }
    assert next(app for app in applications if app.source_id == "fixture-application-1").raw_status == "官网查看"
    assert all(application.extra.get("applied_at") for application in applications)


def test_baidu_builtin_rule_replays_and_query_parser_works_offline(monkeypatch) -> None:
    rules = load_builtin_rules()
    applications, rule = applications_from_rules(
        BAIDU_CAPTURE, company="talent-baidu-com", rules=rules,
    )
    assert rule is not None and rule.source == "builtin"
    assert len(applications) == 2
    assert {application.source_id for application in applications} == {
        "fixture-application-1", "fixture-application-2",
    }
    assert next(app for app in applications if app.source_id == "fixture-application-1").raw_status == "官网查看"

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *_args, **_kwargs: io.BytesIO(json.dumps(BAIDU_CAPTURE["requests"][0]["responseJson"]).encode()),
    )
    session = SessionConfig(
        company="talent-baidu-com", enabled=True, base_url="https://talent.baidu.com",
        headers={"authorization": "Bearer fixture-only"},
        applications=ApplicationEndpointConfig(
            method="GET", url="/resume/deliver/list/new?recruitType=campus", items_path="data",
            job_title_path="postName", status_path="statusName", id_path="id",
            applied_at_path="submitDate",
        ),
    )
    queried = fetch_rule_based_applications(session)
    assert len(queried) == 2
    assert {application.source_id for application in queried} == {
        "fixture-application-1", "fixture-application-2",
    }
    assert next(app for app in queried if app.source_id == "fixture-application-1").raw_status == "官网查看"


def test_baidu_ingest_keeps_record_when_progress_is_missing(tmp_path: Path, monkeypatch) -> None:
    database = tmp_path / "applications.sqlite3"
    monkeypatch.setenv("JAT_DIAGNOSTICS_DIR", str(tmp_path / "diagnostics"))

    _, summary = ingest_capture_payload(
        payload=BAIDU_CAPTURE, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database,
    )

    rows = list_applications(database)
    assert summary.parse_status == "success"
    assert summary.applications_found == 2
    assert summary.database_rows_written == 2
    assert len(rows) == 2
    assert sum(row["official_progress"] == "官网查看" for row in rows) == 1


def test_ctrip_builtin_rule_replays_and_queries_offline(tmp_path: Path, monkeypatch) -> None:
    response = {"retCode": "0", "retMessage": "", "total": "2", "applyJobAdList": [
        {"mokaApplicationId": "application-1", "jobId": "job-9", "jobTitle": "系统工程师",
         "phaseInfoCN": "面试中", "statusInfoCN": "处理中", "applyTime": "2026-11-03 10:30:00"},
        {"mokaApplicationId": "application-2", "jobId": "job-10", "jobTitle": "IT工程师",
         "phaseInfoCN": "已投递", "statusInfoCN": "处理中", "applyTime": "2026-11-04 09:00:00"},
    ]}
    capture = {
        "company": "job-ctrip-com", "pageUrl": "https://job.ctrip.com/personal/applications",
        "requests": [{
            "url": "https://job.ctrip.com/api/hrrecruit/getApplyJobRecord", "method": "POST",
            "responseStatus": 200, "responseJson": response,
        }],
    }
    applications, rule = applications_from_rules(
        capture, company="job-ctrip-com", rules=load_builtin_rules(), diagnostics=False,
    )
    assert rule is not None and rule.source == "builtin"
    assert [item.source_id for item in applications] == ["application-1", "application-2"]
    assert [item.raw_status for item in applications] == ["面试中", "已投递"]
    assert all(item.source_id != str(item.extra["jobId"]) for item in applications)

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
        return FakeResponse(json.dumps(response).encode("utf-8"))

    monkeypatch.setattr("jat.progress.rule_based.urllib.request.urlopen", fake_urlopen)
    sessions_path = tmp_path / "sessions.toml"
    nested_payload = {
        "head": {"language": "zh-CN", "version": "fixture"},
        "page": "1", "size": "10",
    }
    import_session_payload_to_sessions(
        payload={
            "company": "job-ctrip-com", "base_url": "https://job.ctrip.com",
            "headers": {"cookie": "fixture-only", "content-type": "application/json"},
            "applications": {
                "method": "POST", "url": "/api/hrrecruit/getApplyJobRecord",
                "items_path": "applyJobAdList", "job_title_path": "jobTitle",
                "status_path": "phaseInfoCN", "id_path": "mokaApplicationId",
                "applied_at_path": "applyTime", "status_paths": ["phaseInfoCN", "statusInfoCN"],
                "payload": nested_payload,
            },
        },
        sessions_path=sessions_path,
    )
    session = load_session_configs(sessions_path)["job-ctrip-com"]
    queried = fetch_rule_based_applications(session)
    assert sent_payload == nested_payload
    assert isinstance(sent_payload["head"], dict)
    assert [item.source_id for item in queried] == ["application-1", "application-2"]
    assert [item.raw_status for item in queried] == ["面试中", "已投递"]


def test_discover_candidates_extracts_structural_evidence_for_unknown_capture() -> None:
    candidates = discover_candidates(UNKNOWN_CAPTURE)
    assert candidates
    assert candidates[0].url.endswith("/api/me/records")
    assert candidates[0].array_path == "data.rows"
    assert candidates[0].job_title_path == "appliedRole.name"
    assert candidates[0].status_path == "flowText"
    assert candidates[0].id_path == "recordNo"


def test_builtin_rule_keeps_priority_for_supported_sites() -> None:
    rules = load_builtin_rules()
    applications, rule = applications_from_rules(PDD_CAPTURE, company="pddglobalhr", rules=rules)
    assert rule is not None and rule.source == "builtin"
    assert applications[0].job_title == "AI Agent研发工程师"


def test_rule_proposal_discovery_isolated_from_existing_builtin(tmp_path: Path) -> None:
    from dataclasses import asdict
    from jat.capture.llm_discovery import propose_rule_with_llm

    capture = {
        "company": "bilibili", "companyLabel": "Bilibili",
        "pageUrl": "https://jobs.bilibili.com/campus/application?share_token=fixture-url-token",
        "requests": [{
            "url": "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList?access_token=fixture-api-token&page=1",
            "method": "POST", "responseStatus": 200,
            "requestHeaders": {"cookie": "fixture-cookie"},
            "responseJson": {"code": 0, "data": [{
                "deliverRecordId": "fixture-application-1", "positionName": "搜索平台研发工程师",
                "stageName": "简历筛选", "ctime": "2026-10-13 10:00:00", "atsPositionId": "fixture-job-1",
            }]},
        }],
    }
    builtin_path = tmp_path / "isolated-rules.json"
    filtered = [rule for rule in load_builtin_rules() if rule.company != "bilibili"]
    builtin_path.write_text(json.dumps({"rules": [asdict(rule) for rule in filtered]}), encoding="utf-8")
    isolated_rules = load_builtin_rules(builtin_path)
    parsed_by_builtin, matched_rule = applications_from_rules(capture, company="bilibili", rules=isolated_rules)
    assert parsed_by_builtin == [] and matched_rule is None

    candidates = discover_candidates(capture)
    assert candidates and candidates[0].job_title_path == "positionName"
    assert candidates[0].id_path == "deliverRecordId"
    llm_payload = repr(candidates_for_llm(candidates))
    assert "搜索平台研发工程师" not in llm_payload
    assert "fixture-cookie" not in llm_payload
    assert "fixture-url-token" not in llm_payload and "fixture-api-token" not in llm_payload
    rule = propose_rule_with_llm(company="bilibili", candidates=candidates, llm=_fixture_rule_proposal)
    replayed = applications_from_rule(capture, rule, diagnostics=False, request_index=0)
    assert len(replayed) == 1
    assert replayed[0].source_id == "fixture-application-1"
    assert replayed[0].raw_status == "简历筛选"
    from jat.capture.ingest import _session_payload_from_rule
    session = _session_payload_from_rule(capture, rule, request_index=0)
    assert session is not None
    assert session["applications"]["url"] == "/api/campus/deliverRecord/getDeliverRecordList?page=1"
    assert session["applications"]["source_url"] == "https://jobs.bilibili.com/campus/application"
    assert "fixture-api-token" not in repr(session) and "fixture-url-token" not in repr(session)


def test_unknown_parse_persists_record_then_enables_a_local_replayed_rule(tmp_path: Path, monkeypatch) -> None:
    database = tmp_path / "applications.sqlite3"
    builtin_path = tmp_path / "rules.builtin.json"
    diagnostics_dir = tmp_path / "diagnostics"
    monkeypatch.setenv("JAT_DIAGNOSTICS_DIR", str(diagnostics_dir))
    _, summary = ingest_capture_payload(payload=UNKNOWN_CAPTURE, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database, builtin_rules_path=builtin_path)
    assert summary.status == "synced"
    assert summary.database_written
    assert summary.rule_status == "queued"
    assert summary.session_status == "not_applicable"
    logs = [json.loads(line) for path in diagnostics_dir.rglob("*.log") for line in path.read_text(encoding="utf-8").splitlines()]
    assert any(event["error_code"] == "capture.RULE_PROPOSAL_PENDING" and event["severity"] == "warning" for event in logs)
    assert not builtin_path.exists()
    assert load_user_capture_rules(database, "acmejobs") == []
    task = pending_capture_rule_proposals(database)[0]
    monkeypatch.setattr("jat.capture.ingest.load_all_rules", lambda **_kwargs: (_ for _ in ()).throw(
        AssertionError("isolated replay must not load builtin or active user rules")))
    _process_rule_proposal(database, task["proposal_id"], llm=_fixture_rule_proposal)
    assert get_capture_rule_proposal(database, task["proposal_id"])["status"] == "enabled"
    assert load_user_capture_rules(database, "acmejobs")
    assert len(load_user_capture_rules(database, "acmejobs")) == 1
    assert not builtin_path.exists()
    session = load_session_configs(tmp_path / "sessions.toml")["acmejobs"]
    assert session.enabled and session.applications is not None
    assert session.applications.url == "/api/me/records"
    table = read_database_table(database, tmp_path / "sessions.toml")
    assert table["rows"][0][4] == "可查询"
    assert table["site_urls"][0] == "https://jobs.example.test/me/applications"
    with connect_database(database) as connection:
        row = connection.execute("SELECT company_key,job_title,official_progress FROM applications").fetchone()
    assert tuple(row) == ("acmejobs", "后端开发工程师", "笔试中")

    class FakeResponse(io.BytesIO):
        status = 200
        headers = {"Content-Type": "application/json; charset=utf-8"}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

    query_response = {"ok": True, "data": {"rows": [{
        "recordNo": "offline-application-1", "createdOn": "2026-10-14",
        "appliedRole": {"name": "离线验证岗位"}, "flowText": "面试中",
    }]}}
    monkeypatch.setattr(
        "jat.progress.rule_based.urllib.request.urlopen",
        lambda *_args, **_kwargs: FakeResponse(json.dumps(query_response).encode("utf-8")),
    )
    queried = fetch_rule_based_applications(session)
    assert len(queried) == 1
    assert queried[0].source_id == "offline-application-1"
    assert queried[0].job_title == "离线验证岗位"
    assert queried[0].raw_status == "面试中"


def test_nested_submission_container_is_parsed_and_connected(tmp_path: Path) -> None:
    payload = {
        "company": "irootech-zhiye-com", "companyLabel": "irootech.zhiye.com",
        "pageUrl": "https://irootech.zhiye.com/personal-center",
        "requests": [{"url": "https://irootech.zhiye.com/api/Submission/GetAllDeliveryRecord", "method": "POST",
            "responseStatus": 200, "requestHeaders": {"cookie": "test-session"},
            "responseJson": {"Code": 200, "Data": {"Finished": {"Submissions": [{"Datas": [{
                "ApplyId": 12345678, "DeliveryDate": "2026-10-13 00:42", "DeliveryStatus": "简历初筛",
                "JobAdStatus": 1, "JobAdTitle": "AI全栈开发工程师",
            }]}]}, "UnFinished": {"Submissions": []}}}}],
    }
    candidates = discover_candidates(payload)
    assert candidates[0].array_path == "Data.Finished.Submissions.0.Datas"
    assert candidates[0].status_path == "DeliveryStatus"
    database = tmp_path / "applications.sqlite3"
    _, summary = ingest_capture_payload(payload=payload, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database)
    assert summary.status == "synced" and summary.session_status == "not_applicable"
    assert summary.rule_status == "queued"
    task = pending_capture_rule_proposals(database)[0]
    _process_rule_proposal(database, task["proposal_id"], llm=_fixture_rule_proposal)
    assert get_capture_rule_proposal(database, task["proposal_id"])["status"] == "enabled"
    assert load_session_configs(tmp_path / "sessions.toml")["irootech-zhiye-com"].enabled
    table = read_database_table(database, tmp_path / "sessions.toml")
    assert table["rows"][0][2] == "简历初筛"
    assert table["rows"][0][4] == "可查询"


def test_anker_builtin_rule_turns_numeric_stages_into_official_link_and_queries(tmp_path: Path, monkeypatch) -> None:
    database = tmp_path / "applications.sqlite3"
    _, summary = ingest_capture_payload(
        payload=ANKER_CAPTURE,
        captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml",
        database_path=database,
    )

    assert summary.status == "synced"
    assert summary.applications_found == 2
    assert summary.rule_status == "not_attempted"
    assert summary.session_status == "saved"
    session = load_session_configs(tmp_path / "sessions.toml")["anker-in-jobs-feishu-cn"]
    assert session.applications is not None
    assert session.applications.status_map["__numeric__"] == "官网查看"

    table = read_database_table(database, tmp_path / "sessions.toml")
    assert table["rows"][0][2] == "官网查看"
    assert table["rows"][0][4] == "可查询"
    assert table["query_enabled"] == [True]
    assert table["site_urls"] == ["https://anker-in.jobs.feishu.cn/campushirecn/position/application"]

    class FakeResponse(io.BytesIO):
        status = 200
        headers = {"Content-Type": "application/json; charset=utf-8"}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

    response_body = {"code": 0, "error": None, "message": "", "data": {"delivery_list": [
        {"application_id": "fixture-apply-1", "current_stage": {"stage_id": 0},
         "job_post_info": {"title": "嵌入式软件工程师"}},
        {"application_id": "fixture-apply-2", "current_stage": {"stage_id": 42},
         "job_post_info": {"title": "供应链产品经理"}},
    ]}}
    monkeypatch.setattr(
        "jat.progress.rule_based.urllib.request.urlopen",
        lambda *_args, **_kwargs: FakeResponse(json.dumps(response_body).encode("utf-8")),
    )
    from jat.progress.rule_based import fetch_rule_based_applications

    queried = fetch_rule_based_applications(session)
    assert [application.raw_status for application in queried] == ["官网查看", "官网查看"]
    assert [application.source_id for application in queried] == ["fixture-apply-1", "fixture-apply-2"]


def test_generic_parse_does_not_wait_for_model_proposal(tmp_path: Path, monkeypatch) -> None:
    import jat.capture.ingest as ingest

    scheduled = []
    monkeypatch.setattr(ingest, "_start_rule_proposal", lambda *args, **kwargs: scheduled.append(args))
    model_called = False
    def invalid_model(*args: object) -> dict[str, object]:
        nonlocal model_called
        model_called = True
        raise AssertionError("LLM proposal must run asynchronously after capture import")

    _, summary = ingest_capture_payload(payload=UNKNOWN_CAPTURE, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=tmp_path / "applications.sqlite3", llm=invalid_model)
    assert summary.status == "synced"
    assert summary.database_written
    assert summary.rule_status == "queued"
    assert scheduled and not model_called


def test_async_rule_replay_recovers_records_after_capture_was_saved_without_parse(tmp_path: Path, monkeypatch) -> None:
    import jat.capture.ingest as ingest

    monkeypatch.setattr(ingest, "_start_rule_proposal", lambda *args, **kwargs: None)
    monkeypatch.setattr(ingest, "applications_from_capture", lambda *args, **kwargs: [])
    database = tmp_path / "applications.sqlite3"
    _, summary = ingest_capture_payload(
        payload=UNKNOWN_CAPTURE, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database,
        builtin_rules_path=tmp_path / "isolated-builtin.json",
    )

    assert summary.status == "no_applications"
    assert summary.database_status == "skipped"
    assert summary.rule_status == "queued"
    assert list_applications(database) == []
    task = pending_capture_rule_proposals(database)[0]
    _process_rule_proposal(database, task["proposal_id"], llm=_fixture_rule_proposal)
    assert get_capture_rule_proposal(database, task["proposal_id"])["status"] == "enabled"
    assert len(list_applications(database)) == 1


def test_database_write_failure_does_not_enable_rule(tmp_path: Path, monkeypatch) -> None:
    import jat.capture.ingest as ingest

    def fail_write(*args: object, **kwargs: object) -> tuple[int, int]:
        raise OSError("database unavailable")

    monkeypatch.setattr(ingest, "upsert_capture_applications", fail_write)
    database = tmp_path / "applications.sqlite3"
    _, summary = ingest_capture_payload(payload=UNKNOWN_CAPTURE, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database)
    assert summary.status == "database_write_failed"
    assert summary.database_written is False
    assert load_user_capture_rules(database, "acmejobs") == []


def test_rule_replay_failure_keeps_the_committed_application(tmp_path: Path, monkeypatch) -> None:
    import jat.capture.ingest as ingest

    monkeypatch.setattr(ingest, "_start_rule_proposal", lambda *args, **kwargs: None)
    monkeypatch.setattr(ingest, "applications_from_rule", lambda *args, **kwargs: [])
    database = tmp_path / "applications.sqlite3"
    _, summary = ingest_capture_payload(payload=UNKNOWN_CAPTURE, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database)
    assert summary.status == "synced"
    assert summary.database_written
    assert summary.rule_status == "queued"
    task = pending_capture_rule_proposals(database)[0]
    ingest._process_rule_proposal(database, task["proposal_id"], llm=_fixture_rule_proposal)
    assert get_capture_rule_proposal(database, task["proposal_id"])["status"] == "failed"
    assert load_user_capture_rules(database, "acmejobs") == []
    with connect_database(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 1


def test_verified_empty_list_does_not_remove_previous_application(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    args = {"captures_dir": tmp_path / "captures", "sessions_path": tmp_path / "sessions.toml", "database_path": database}
    _, first = ingest_capture_payload(payload=PDD_CAPTURE, **args)
    assert first.status == "synced"
    empty_payload = {**PDD_CAPTURE, "capture_uuid": "empty-capture",
        "requests": [{**PDD_CAPTURE["requests"][0], "responseJson": {"success": True, "result": {"list": []}}}]}
    _, second = ingest_capture_payload(payload=empty_payload, **args)
    assert second.status == "empty"
    with connect_database(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM applications WHERE company_key='pddglobalhr'").fetchone()[0] == 1


def test_company_key_stays_stable_when_capture_display_label_changes(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    for label, capture_id in (("Acme Jobs", "first"), ("Acme Recruiting", "second")):
        payload = {**UNKNOWN_CAPTURE, "companyLabel": label, "capture_uuid": capture_id}
        ingest_capture_payload(payload=payload, captures_dir=tmp_path / "captures",
            sessions_path=tmp_path / "sessions.toml", database_path=database)
    with connect_database(database) as connection:
        rows = connection.execute("SELECT company_key,company,COUNT(*) OVER() FROM applications").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "acmejobs"


def test_rule_reuses_same_structure_on_later_capture(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    for capture_id in ("one", "two"):
        payload = {**UNKNOWN_CAPTURE, "capture_uuid": capture_id}
        _, summary = ingest_capture_payload(payload=payload, captures_dir=tmp_path / "captures",
            sessions_path=tmp_path / "sessions.toml", database_path=database)
        assert summary.status == "synced"
        if capture_id == "one":
            task = pending_capture_rule_proposals(database)[0]
            _process_rule_proposal(database, task["proposal_id"], llm=_fixture_rule_proposal)
    assert len(load_user_capture_rules(database, "acmejobs")) == 1


def test_user_rule_versions_can_be_disabled_and_rolled_back(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    v1 = CaptureRule(company="acmejobs", method="GET", url_contains="jobs.example.test/api/me/records",
        items_path="rows", job_title_path="title", status_path="status", id_path="recordId", source="user")
    v2 = CaptureRule(company="acmejobs", method="GET", url_contains="jobs.example.test/api/me/records",
        items_path="data.rows", job_title_path="title", status_path="status", id_path="recordId", source="user")
    save_user_capture_rule(database, v1, rule_id="stable-rule", source_capture_uuid="capture-1")
    save_user_capture_rule(database, v2, rule_id="stable-rule", source_capture_uuid="capture-2")
    active = load_user_capture_rules(database, "acmejobs")
    assert len(active) == 1 and active[0].items_path == "data.rows"
    set_user_capture_rule_status(database, "stable-rule", 2, "disabled")
    set_user_capture_rule_status(database, "stable-rule", 1, "active")
    rolled_back = load_user_capture_rules(database, "acmejobs")
    assert len(rolled_back) == 1 and rolled_back[0].items_path == "rows"


def test_search_and_recommendation_results_are_not_candidates() -> None:
    for route in ("/api/search/jobs", "/api/recommendations"):
        payload = {"requests": [{"url": "https://jobs.example.test" + route, "method": "GET",
            "responseStatus": 200, "responseJson": {"rows": [{"applicationId": "job-001",
                "jobTitle": "后端开发工程师", "status": "招聘中"}]}}]}
        assert discover_candidates(payload) == []


def test_public_position_api_and_location_fields_are_not_application_title_evidence() -> None:
    public_positions = {"requests": [{
        "url": "https://jobs.example.test/recruit/campus/api/v1/open/positions/simple",
        "method": "POST", "responseStatus": 200,
        "responseJson": {"result": {"list": [{
            "id": "job-001", "positionName": "后端开发工程师", "positionStatusCode": 1,
        }]}},
    }]}
    assert discover_candidates(public_positions) == []

    personal_applications = {"requests": [{
        "url": "https://jobs.example.test/api/search/user/applications", "method": "POST",
        "responseStatus": 200, "responseJson": {"data": {"delivery_list": [{
            "application_id": "application-001", "current_stage": {"stage_id": 9},
            "job_post_info": {"title": "Platform Engineer", "city_info": {"name": "Shenzhen"},
                              "description": "Long role description"},
        }]}},
    }]}
    candidates = discover_candidates(personal_applications)
    assert candidates
    assert candidates[0].job_title_path == "job_post_info.title"
    assert candidates[0].job_title_paths == ("job_post_info.title",)

    recruit_type_capture = {"pageUrl": "https://jobs.example.test/me/applications", "requests": [{
        "url": "https://jobs.example.test/api/me/application-records", "method": "GET",
        "responseStatus": 200, "responseJson": {"items": [{
            "applicationId": "app-001", "job_post_info": {
                "title": "Platform Engineer", "recruit_type": {"en_name": "Campus Hiring"},
            }, "applicationStatus": "Review",
        }]},
    }]}
    candidates = discover_candidates(recruit_type_capture)
    assert candidates
    assert candidates[0].job_title_path == "job_post_info.title"
    assert "job_post_info.recruit_type.en_name" not in candidates[0].job_title_paths


def test_generic_discovery_accepts_unfamiliar_schema_with_personal_context() -> None:
    payload = {"pageUrl": "https://careers.example.test/account/activity",
        "requests": [{"url": "https://careers.example.test/api/v3/history/list-by-user", "method": "POST",
            "responseStatus": 200, "responseJson": {"payload": {"entries": [{
                "uuid": "entry-847201", "role": {"title": "量子计算平台架构师"},
                "progressStage": "团队评估", "updatedTimestamp": "2026-09-22T10:00:00Z",
            }]}}}]}
    candidates = discover_candidates(payload)
    assert candidates
    assert candidates[0].array_path == "payload.entries"
    assert candidates[0].job_title_path == "role.title"
    assert candidates[0].status_path == "progressStage"
    assert candidates[0].id_path == "uuid"


def test_generic_discovery_handles_submission_reference_and_application_state_aliases() -> None:
    payload = {"pageUrl": "https://jobs.example.test/me/submissions", "requests": [{
        "url": "https://jobs.example.test/api/me/submissions/history", "method": "GET", "responseStatus": 200,
        "responseJson": {"payload": {"entries": [{
            "submissionRef": "fixture-submission-123", "roleName": "Data Platform Lead",
            "applicationState": "screening", "submittedAt": "2026-10-02T10:00:00Z",
        }]}}
    }]}

    candidates = discover_candidates(payload)
    applications = applications_from_capture(payload, company="acmejobs")

    assert candidates
    assert candidates[0].job_title_path == "roleName"
    assert candidates[0].status_path == "applicationState"
    assert candidates[0].id_path == "submissionRef"
    assert candidates[0].applied_at_path == "submittedAt"
    assert len(applications) == 1
    assert applications[0].source_id == "fixture-submission-123"
    assert applications[0].raw_status == "screening"
    assert applications[0].extra["applied_at"] == "2026-10-02T10:00:00Z"


def test_discovery_accepts_personal_application_endpoint_with_search_route_and_rejects_wrong_field_types() -> None:
    capture = {
        "pageUrl": "https://jobs.example.test/account/applications",
        "requests": [{
            "url": "https://jobs.example.test/api/search/user/applications?token=query-secret",
            "method": "POST", "responseStatus": 200,
            "requestBody": {"page": 1, "cursor": "body-secret"},
            "responseJson": {"data": {"records": [{
                "applicationId": "apply-123456", "currentStage": 6,
                "applyPositionVo": {"positionName": "Backend Engineer", "positionId": 123456, "isGuarantee": False},
                "process": {"stepInfo": [{"title": "workflow-only label"}]},
                "createdTimestamp": 1791880026507,
            }, {
                "applicationId": "apply-234567", "currentStage": 8,
                "applyPositionVo": {"positionName": "Data Engineer", "positionId": 234567, "isGuarantee": True},
                "process": {"stepInfo": [{"title": "another workflow label"}]},
                "createdTimestamp": 1791880027507,
            }]}}
        }]
    }

    candidates = discover_candidates(capture)
    assert candidates
    candidate = candidates[0]
    assert candidate.array_path == "data.records"
    assert candidate.job_title_path == "applyPositionVo.positionName"
    assert candidate.status_path == "currentStage"
    assert candidate.id_path == "applicationId"
    assert candidate.applied_at_path == "createdTimestamp"
    assert candidate.job_title_paths == ("applyPositionVo.positionName",)
    assert candidate.status_paths == ("currentStage",)
    assert candidate.pagination_fields
    llm_payload = repr(candidates_for_llm(candidates))
    assert "query-secret" not in llm_payload
    assert "body-secret" not in llm_payload
    assert "Backend Engineer" not in llm_payload
    assert "workflow-only label" not in llm_payload
    parsed = applications_from_capture(capture, company="acmejobs")
    assert len(parsed) == 2
    assert parsed[0].raw_status == "官网查看"
    assert parsed[0].extra["applied_at"] == "2026-10-13T08:27:06.507000+00:00"


def test_numeric_statuses_are_not_guessed_and_epoch_times_are_normalized() -> None:
    from jat.capture.rules import _mapped_status as capture_status
    from jat.core.timestamps import normalize_timestamp
    from jat.capture.discovery import _is_identity_field
    from jat.progress.rule_based import _mapped_status as query_status

    assert capture_status(0, {}, "status") == "官网查看"
    assert query_status(0, {}, "status") == "官网查看"
    assert capture_status(0, {"0": "已投递"}, "status") == "已投递"
    assert normalize_timestamp(1791880026507) == "2026-10-13T08:27:06.507000+00:00"
    assert not _is_identity_field("volunteerItemId")
    assert not _is_identity_field("job_post_info.id")


def test_async_proposal_keeps_numeric_progress_unmapped(tmp_path: Path) -> None:
    payload = json.loads(json.dumps(UNKNOWN_CAPTURE))
    payload["capture_uuid"] = "numeric-progress-capture"
    payload["requests"][0]["responseJson"]["data"]["rows"][0]["flowText"] = 7
    database = tmp_path / "applications.sqlite3"
    _, summary = ingest_capture_payload(
        payload=payload, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database,
    )
    assert summary.database_written and summary.rule_status == "queued"
    task = pending_capture_rule_proposals(database)[0]
    _process_rule_proposal(database, task["proposal_id"], llm=_fixture_rule_proposal)
    assert get_capture_rule_proposal(database, task["proposal_id"])["status"] == "enabled"
    with connect_database(database) as connection:
        row = connection.execute("SELECT official_progress FROM applications WHERE company_key='acmejobs'").fetchone()
    assert row[0] == "官网查看"


def test_4399_incomplete_browser_headers_merge_and_restore_offline_json_query(tmp_path: Path, monkeypatch) -> None:
    import pytest
    from jat.capture.ingest import _session_payload_from_rule
    from jat.capture.session_import import import_session_payload_to_sessions
    from jat.executor import DiagnosticError

    company = "hr-4399om-com"
    url = "https://hr.4399om.com/main/?r=userCenter/myDelivery&v=fixture"
    rule = CaptureRule(
        company=company, method="GET", url_contains="r=userCenter/myDelivery",
        items_path="data.campusCandidate", job_title_path="jobName", status_path="statusName",
        id_path="inboxID", applied_at_path="addTime",
    )
    capture = {"company": company, "companyLabel": "4399", "pageUrl": "https://hr.4399om.com/uc/person-center/my-delivery",
        "requests": [{"url": url, "method": "GET", "responseStatus": 200,
            "responseContentType": "text/html; charset=utf-8", "responseParseStatus": "json",
            "requestHeadersComplete": False,
            "requestHeaders": {"accept": "application/json, text/plain, */*",
                               "content-type": "application/json", "x-requested-with": "XMLHttpRequest"},
            "responseJson": {"code": 0, "data": {"campusCandidate": [{
                "jobName": "Synthetic Engineer", "statusName": "初筛", "inboxID": "fixture-application-1",
                "addTime": "2026-10-15 10:00:00", "jobID": "fixture-job-1",
            }]}},
        }],
    }
    sessions_path = tmp_path / "sessions.toml"
    initial_payload = {"company": company, "enabled": True, "mode": "auto", "base_url": "https://hr.4399om.com",
        "headers": {"cookie": "fixture-session-cookie", "user-agent": "Fixture Browser"},
        "applications": {"method": "GET", "url": "/main/?r=userCenter/myDelivery&v=fixture",
            "items_path": "data.campusCandidate", "job_title_path": "jobName", "status_path": "statusName",
            "id_path": "inboxID", "applied_at_path": "addTime"}}
    import_session_payload_to_sessions(payload=initial_payload, sessions_path=sessions_path)
    initial_session = load_session_configs(sessions_path)[company]

    class FakeResponse(io.BytesIO):
        status = 200

        def __init__(self, body: bytes, content_type: str):
            super().__init__(body)
            self.headers = {"Content-Type": content_type}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

    response_json = {"code": 0, "data": {"campusCandidate": [{
        "jobName": "Synthetic Engineer", "statusName": "初筛", "inboxID": "fixture-query-1",
        "addTime": "2026-10-15 10:00:00",
    }]}}

    def conditional_response(request, **_kwargs):
        headers = {key.lower(): value for key, value in request.header_items()}
        if headers.get("x-requested-with") != "XMLHttpRequest":
            return FakeResponse(b"<html><body>synthetic non-JSON response</body></html>", "text/html")
        return FakeResponse(json.dumps(response_json).encode("utf-8"), "text/html; charset=utf-8")

    monkeypatch.setattr("jat.progress.rule_based.urllib.request.urlopen", conditional_response)
    with pytest.raises(DiagnosticError) as error:
        fetch_rule_based_applications(initial_session)
    assert error.value.issue.code == "capture.RESPONSE_NOT_JSON"

    session_payload = _session_payload_from_rule(capture, rule, request_index=0)
    assert session_payload is not None
    import_session_payload_to_sessions(payload=session_payload, sessions_path=sessions_path)
    refreshed_session = load_session_configs(sessions_path)[company]
    assert refreshed_session.headers["cookie"] == "fixture-session-cookie"
    assert refreshed_session.headers["x-requested-with"] == "XMLHttpRequest"
    queried = fetch_rule_based_applications(refreshed_session)
    assert len(queried) == 1
    assert queried[0].source_id == "fixture-query-1"
    assert queried[0].raw_status == "初筛"


def test_active_query_rejects_status_as_title_and_uses_valid_fallback(monkeypatch) -> None:
    response_json = {"code": 0, "data": {"rows": [
        {"applicationId": "apply-good", "applicationStatus": "已激活", "positionName": "后端工程师", "status": "初筛"},
        {"applicationId": "apply-bad", "applicationStatus": "已激活", "status": "初筛"},
    ]}}

    class FakeResponse(io.BytesIO):
        status = 200
        headers = {"Content-Type": "application/json"}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

    monkeypatch.setattr(
        "jat.progress.rule_based.urllib.request.urlopen",
        lambda *_args, **_kwargs: FakeResponse(json.dumps(response_json).encode("utf-8")),
    )
    session = SessionConfig(
        company="acmejobs", enabled=True, base_url="https://jobs.example.test",
        headers={"cookie": "fixture-cookie"},
        applications=ApplicationEndpointConfig(
            method="GET", url="/api/me/records", items_path="data.rows",
            job_title_path="applicationStatus", job_title_paths=("positionName",),
            status_path="status", id_path="applicationId",
        ),
    )

    applications = fetch_rule_based_applications(session)
    assert len(applications) == 1
    assert applications[0].source_id == "apply-good"
    assert applications[0].job_title == "后端工程师"


def test_paginated_capture_enables_first_page_query_with_user_facing_limit(tmp_path: Path) -> None:
    request = {**UNKNOWN_CAPTURE["requests"][0], "requestBodyCaptured": True,
               "requestBody": {"page": 1, "pageSize": 20}}
    payload = {**UNKNOWN_CAPTURE, "requests": [request]}
    database = tmp_path / "applications.sqlite3"
    _, summary = ingest_capture_payload(
        payload=payload, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database,
    )

    assert summary.status == "synced"
    assert summary.applications_found == 1
    assert summary.rule_status == "queued"
    assert "仅支持首页记录" in summary.message
    assert "后续分页暂不自动同步" in summary.message
    task = pending_capture_rule_proposals(database)[0]
    _process_rule_proposal(database, task["proposal_id"], llm=_fixture_rule_proposal)
    assert get_capture_rule_proposal(database, task["proposal_id"])["status"] == "enabled"
    assert len(load_user_capture_rules(database, "acmejobs")) == 1
    session = load_session_configs(tmp_path / "sessions.toml")["acmejobs"]
    assert session.enabled and session.applications is not None
    assert session.applications.payload == {"page": 1, "pageSize": 20}
    table = read_database_table(database, tmp_path / "sessions.toml")
    assert table["rows"][0][4] == "可查询"


def test_current_capture_integrates_rule_without_committing_its_session(tmp_path: Path) -> None:
    import time

    from jat.capture.ingest import ingest_capture_payload

    payload = {**UNKNOWN_CAPTURE, "capture_uuid": "ephemeral-auth-rule-test"}
    captures = tmp_path / "captures"
    database = tmp_path / "applications.sqlite3"
    sessions = tmp_path / "sessions.toml"
    capture_path, summary = ingest_capture_payload(
        payload=payload, captures_dir=captures, sessions_path=sessions,
        database_path=database, llm=_fixture_rule_proposal,
    )
    assert summary.rule_status == "queued"
    task = pending_capture_rule_proposals(database)[0]
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = get_capture_rule_proposal(database, task["proposal_id"])["status"]
        if status in {"enabled", "parsed", "rejected", "failed"}:
            break
        time.sleep(0.02)

    assert status == "enabled"
    session = load_session_configs(sessions)["acmejobs"]
    assert session.enabled and session.headers.get("cookie")
    latest_capture = json.loads(capture_path.read_text(encoding="utf-8"))
    assert latest_capture["requests"][0].get("requestHeaders", {}).get("cookie")


def test_paginated_capture_on_later_page_does_not_enable_query_rule(tmp_path: Path) -> None:
    request = {**UNKNOWN_CAPTURE["requests"][0], "requestBodyCaptured": True,
               "requestBody": {"page": 2, "pageSize": 20}}
    payload = {**UNKNOWN_CAPTURE, "requests": [request]}
    database = tmp_path / "applications.sqlite3"
    _, summary = ingest_capture_payload(
        payload=payload, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database,
    )

    assert summary.status == "synced"
    assert summary.applications_found == 1
    task = pending_capture_rule_proposals(database)[0]
    _process_rule_proposal(database, task["proposal_id"], llm=_fixture_rule_proposal)
    assert get_capture_rule_proposal(database, task["proposal_id"])["status"] == "rejected"
    assert get_capture_rule_proposal(database, task["proposal_id"])["detail"] == "first_page_not_captured"
    assert load_user_capture_rules(database, "acmejobs") == []
    assert not (tmp_path / "sessions.toml").exists()
    table = read_database_table(database, tmp_path / "sessions.toml")
    assert table["rows"][0][4] == "未接入"


def test_integrate_saved_capture_replays_local_capture_without_browser_recapture(tmp_path: Path, monkeypatch) -> None:
    captures = tmp_path / "captures"
    captures.mkdir()
    payload = {**UNKNOWN_CAPTURE, "capture_uuid": "saved-capture-for-integration"}
    from jat.capture.importer import import_capture_payload
    import_capture_payload(payload=payload, captures_dir=captures)
    monkeypatch.setenv("JAT_DIAGNOSTICS_DIR", str(tmp_path / "diagnostics"))

    result = integrate_saved_capture(
        company_key="acmejobs", captures_dir=captures,
        sessions_path=tmp_path / "sessions.toml", database_path=tmp_path / "applications.sqlite3",
        llm=_fixture_rule_proposal, timeout_seconds=5,
    )

    assert result["ok"] is True
    assert result["status"] == "enabled"
    assert result["proposal_status"] == "enabled"
    assert "仅覆盖捕获的首页记录" in result["message"]
    table = read_database_table(tmp_path / "applications.sqlite3", tmp_path / "sessions.toml")
    assert table["rows"][0][4] == "可查询"


def test_integrate_saved_capture_reports_missing_auth_without_enabling_rule(tmp_path: Path, monkeypatch) -> None:
    captures = tmp_path / "captures"
    captures.mkdir()
    request = {**UNKNOWN_CAPTURE["requests"][0], "requestHeaders": {"accept": "application/json"}}
    payload = {**UNKNOWN_CAPTURE, "capture_uuid": "saved-capture-without-auth", "requests": [request]}
    (captures / "acmejobs-latest.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    database = tmp_path / "applications.sqlite3"
    sessions = tmp_path / "sessions.toml"
    monkeypatch.setenv("JAT_DIAGNOSTICS_DIR", str(tmp_path / "diagnostics"))

    result = integrate_saved_capture(
        company_key="acmejobs", captures_dir=captures, sessions_path=sessions,
        database_path=database, llm=_fixture_rule_proposal, timeout_seconds=5,
    )

    assert result["ok"] is True
    assert result["status"] == "parsed"
    assert result["proposal_status"] == "parsed"
    assert "记录已保存" in result["message"]
    assert load_user_capture_rules(database, "acmejobs")
    assert not sessions.exists()
    table = read_database_table(database, sessions)
    assert table["rows"][0][4] == "未接入"


def test_mixed_application_rows_keep_optional_record_ids_without_using_job_id() -> None:
    payload = {
        "pageUrl": "https://jobs.example.test/account/applications",
        "requests": [{
            "url": "https://jobs.example.test/api/application/record/list", "method": "GET", "responseStatus": 200,
            "responseJson": {"data": {"applyRecords": [
                {"deliverTime": "2026-10-13", "volunteerRecord": {
                    "volunteerId": "record-123", "volunteerItemSchedule": [{"jobName": "Platform Engineer"}],
                    "applyProcess": [{"stepName": "Interview"}],
                }},
                {"deliverTime": "2026-10-14", "generalRecord": {
                    "applyJobId": "job-should-not-be-record-id", "jobName": "Data Engineer", "applyStatus": "Applied",
                }},
            ]}}
        }]
    }

    candidates = discover_candidates(payload)
    assert candidates
    assert candidates[0].array_path == "data.applyRecords"
    applications = applications_from_capture(payload, company="acmejobs")
    assert len(applications) == 2
    assert {application.source_id for application in applications} == {"record-123", None}
    assert {application.job_title for application in applications} == {"Platform Engineer", "Data Engineer"}


def test_generic_ids_do_not_turn_public_job_catalogs_into_personal_records() -> None:
    payload = {"pageUrl": "https://careers.example.test/jobs",
        "requests": [{"url": "https://careers.example.test/api/v3/catalog", "method": "GET",
            "responseStatus": 200, "responseJson": {"items": [{"uuid": "job-847201",
                "jobTitle": "量子计算平台架构师", "status": "招聘中"}]}}]}
    assert discover_candidates(payload) == []


def test_conflicting_generic_interfaces_do_not_silently_select_a_record(tmp_path: Path) -> None:
    first_request = {**UNKNOWN_CAPTURE["requests"][0], "responseJson": {"ok": True, "data": {"rows": [
        {"recordNo": "app-001", "createdOn": "2026-10-01", "appliedRole": {"name": "后端开发工程师"}, "flowText": "笔试中"},
        {"recordNo": "app-healthy", "createdOn": "2026-10-02", "appliedRole": {"name": "数据平台工程师"}, "flowText": "筛选中"},
    ]}}}
    payload = {**UNKNOWN_CAPTURE, "requests": [first_request, {
        "url": "https://jobs.example.test/api/me/applications/history", "method": "GET", "responseStatus": 200,
        "responseJson": {"rows": [
            {"recordNo": "app-001", "createdOn": "2026-10-01", "roleTitle": "数据开发工程师", "applicationStatus": "面试中"},
            {"recordNo": "app-extra", "createdOn": "2026-10-03", "roleTitle": "测试开发工程师", "applicationStatus": "筛选中"},
        ]},
    }]}
    from jat.executor import operation

    with operation(feature="capture", name="parse", directory=tmp_path) as batch:
        applications = applications_from_capture(payload, company="acmejobs")

    assert {app.source_id for app in applications} == {"app-healthy", "app-extra"}
    assert any(event.code == "capture.ENDPOINT_CONFLICT" for event in batch.events)
