from __future__ import annotations

from pathlib import Path

from jat.capture.discovery import discover_candidates
from jat.capture import applications_from_capture
from jat.capture.ingest import ingest_capture_payload
from jat.capture.rules import CaptureRule, applications_from_rules, load_builtin_rules
from jat.core.config import load_session_configs
from jat.dashboard.data import read_database_table
from jat.storage import connect_database, load_user_capture_rules, save_user_capture_rule, set_user_capture_rule_status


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
