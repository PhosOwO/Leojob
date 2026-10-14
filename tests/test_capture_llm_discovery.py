from __future__ import annotations

import io
import json
from pathlib import Path

from jat.capture.discovery import candidates_for_llm, discover_candidates
from jat.capture import applications_from_capture
from jat.capture.ingest import ingest_capture_payload
from jat.capture.rules import CaptureRule, applications_from_rules, load_builtin_rules
from jat.core.config import load_session_configs
from jat.core.models import ApplicationEndpointConfig, SessionConfig
from jat.dashboard.data import read_database_table
from jat.progress.rule_based import fetch_rule_based_applications
from jat.storage import connect_database, list_applications, load_user_capture_rules, save_user_capture_rule, set_user_capture_rule_status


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


def test_unknown_parse_persists_record_then_enables_a_local_replayed_rule(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    builtin_path = tmp_path / "rules.builtin.json"
    _, summary = ingest_capture_payload(payload=UNKNOWN_CAPTURE, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database, builtin_rules_path=builtin_path)
    assert summary.status == "synced"
    assert summary.database_written
    assert summary.rule_status == "enabled"
    assert summary.session_status == "saved"
    assert not builtin_path.exists()
    assert len(load_user_capture_rules(database, "acmejobs")) == 1
    session = load_session_configs(tmp_path / "sessions.toml")["acmejobs"]
    assert session.enabled and session.applications is not None
    assert session.applications.url == "/api/me/records"
    table = read_database_table(database, tmp_path / "sessions.toml")
    assert table["rows"][0][4] == "可查询"
    assert table["site_urls"][0] == "https://jobs.example.test/me/applications"
    with connect_database(database) as connection:
        row = connection.execute("SELECT company_key,job_title,official_progress FROM applications").fetchone()
    assert tuple(row) == ("acmejobs", "后端开发工程师", "笔试中")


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
    assert summary.status == "synced" and summary.session_status == "saved"
    assert summary.rule_status == "enabled"
    assert summary.session_status == "saved"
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


def test_generic_parse_does_not_consume_model_output(tmp_path: Path) -> None:
    def invalid_model(*args: object) -> dict[str, object]:
        raise AssertionError("generic parsing and rule derivation must not trust model output")

    _, summary = ingest_capture_payload(payload=UNKNOWN_CAPTURE, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=tmp_path / "applications.sqlite3", llm=invalid_model)
    assert summary.status == "synced"
    assert summary.database_written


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

    monkeypatch.setattr(ingest, "applications_from_rule", lambda *args, **kwargs: [])
    database = tmp_path / "applications.sqlite3"
    _, summary = ingest_capture_payload(payload=UNKNOWN_CAPTURE, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=database)
    assert summary.status == "synced"
    assert summary.database_written
    assert summary.rule_status == "replay_failed"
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


def test_paginated_capture_does_not_enable_a_single_page_query_rule(tmp_path: Path) -> None:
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
    assert summary.rule_status == "rejected_pagination_unverified"
    assert load_user_capture_rules(database, "acmejobs") == []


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


def test_conflicting_generic_interfaces_do_not_silently_select_a_record() -> None:
    payload = {**UNKNOWN_CAPTURE, "requests": [*UNKNOWN_CAPTURE["requests"], {
        "url": "https://jobs.example.test/api/me/applications/history", "method": "GET", "responseStatus": 200,
        "responseJson": {"rows": [{"recordNo": "app-001", "createdOn": "2026-10-01",
            "roleTitle": "数据开发工程师", "applicationStatus": "面试中"}]},
    }]}
    try:
        applications_from_capture(payload, company="acmejobs")
    except Exception as exc:
        assert getattr(getattr(exc, "issue", None), "code", "") == "capture.ENDPOINT_CONFLICT"
    else:
        raise AssertionError("conflicting personal-record endpoints should require handling")
