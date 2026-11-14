from __future__ import annotations

import json
from pathlib import Path

import pytest

from jat.capture import applications_from_capture
from jat.capture import load_capture
from jat.capture.discovery import discover_candidates
from jat.capture.importer import session_payload_from_capture
from jat.core.models import RawApplication
from jat.core.response import classify_response
from jat.capture.diagnostics import inspect_responses
from jat.executor import operation
from jat.storage import (archive_application, connect_database, job_application_links,
                         link_job_application, list_applications, restore_company_applications,
                         upsert_capture_applications)
from jat.progress.diagnostics import ISSUES as PROGRESS_ISSUES, query_exception
from jat.executor import DiagnosticError


CAPTURE_SAMPLES = sorted((Path(__file__).parents[1] / "config" / "captures").glob("*.json"))


@pytest.mark.parametrize(
    ("request_case", "expected"),
    [
        ({"responseStatus": 401, "responseJson": {"message": "please login"}}, "http_error"),
        ({"responseStatus": 200, "responseParseStatus": "non_json", "responseBodyCaptured": True}, "non_json"),
        ({"responseStatus": 200, "responseParseStatus": "invalid_json", "responseBodyCaptured": True}, "invalid_json"),
        ({"responseStatus": 200, "responseParseStatus": "binary", "responseBodyCaptured": True, "responseBodySize": 128}, "non_json"),
        ({"responseStatus": 200, "responseJson": {"code": 401, "message": "未登录"}}, "login_invalid"),
        ({"responseStatus": 200, "responseJson": {"code": 403, "message": "无权限"}}, "permission_denied"),
        ({"responseStatus": 200, "responseJson": {"code": -1, "message": "page不能为空"}}, "required_field_missing"),
        ({"responseStatus": 200, "responseJson": {"code": 0, "data": []}}, "valid"),
        ({"responseStatus": 200, "responseJson": {"data": None}}, "undetermined"),
        ({"responseStatus": 200, "responseJson": {"data": {"unexpected": []}}}, "valid"),
        ({"responseStatus": 201, "responseJson": {"data": []}}, "http_error"),
        ({"responseStatus": 200, "responseBodyCaptured": True, "responseJson": "  "}, "missing_response"),
    ],
)
def test_response_classifier_distinguishes_failure_empty_and_shape(request_case: dict[str, object], expected: str) -> None:
    assert classify_response(request_case)["kind"] == expected


def test_query_availability_is_independent_from_business_and_parse_classification() -> None:
    unknown_nonempty = classify_response({"responseStatus": 200, "responseJson": {}})
    business_rejected = classify_response({"responseStatus": 200, "responseJson": {"code": "FAIL", "data": []}})
    wrong_status = classify_response({"responseStatus": 204, "responseJson": []})
    unreadable_nonempty = classify_response({
        "responseStatus": 200, "responseBodyCaptured": True, "responseParseStatus": "invalid_json",
    })
    encrypted_binary = classify_response({
        "responseStatus": 200, "responseBodyCaptured": True, "responseParseStatus": "binary", "responseBodySize": 128,
    })

    assert unknown_nonempty["query_available"] is True
    assert unknown_nonempty["kind"] == "valid"
    assert business_rejected["query_available"] is True
    assert business_rejected["kind"] == "business_rejected"
    assert wrong_status["query_available"] is False
    assert wrong_status["kind"] == "http_error"
    assert unreadable_nonempty["query_available"] is True
    assert unreadable_nonempty["kind"] == "invalid_json"
    assert encrypted_binary["query_available"] is True
    assert encrypted_binary["kind"] == "non_json"
    assert encrypted_binary["response_type"] == "binary"


def test_missing_body_warning_ignores_unrelated_resume_resources(tmp_path: Path) -> None:
    payload = {"requests": [
        {"url": "https://talent.baidu.com/resume/attachment/list", "method": "GET",
         "responseStatus": 200, "responseParseStatus": "body_not_captured"},
        {"url": "https://talent.baidu.com/resume/deliver/list/new", "method": "GET",
         "responseStatus": 200, "responseParseStatus": "body_not_captured"},
    ]}

    with operation(feature="capture", name="inspect", directory=tmp_path) as batch:
        inspect_responses(payload)

    missing_body = [event for event in batch.events if event.code == "capture.RESPONSE_BODY_MISSING"]
    assert len(missing_body) == 1
    assert missing_body[0].evidence["request_index"] == 1


def test_required_request_field_diagnostic_names_confirmed_field(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jat.progress.diagnostics.record_exception", lambda *args, **kwargs: None)
    error = DiagnosticError(PROGRESS_ISSUES["REQUEST_FIELD_MISSING"], {
        "required_field": "ajSessionId", "business_code": -101, "http_status": 200,
    })
    issue = query_exception(error, company="bilibili")
    assert "ajSessionId" in issue.message
    assert "重新捕获" in issue.message


@pytest.mark.parametrize("capture_path", CAPTURE_SAMPLES, ids=lambda path: path.name)
def test_saved_capture_samples_exercise_generic_candidate_validation(capture_path: Path) -> None:
    capture = load_capture(capture_path)
    requests = capture.get("requests", [])
    candidates = discover_candidates(capture)

    assert isinstance(requests, list)
    assert all(
        0 <= candidate.request_index < len(requests)
        and isinstance(requests[candidate.request_index], dict)
        and classify_response(requests[candidate.request_index])["kind"] == "valid"
        for candidate in candidates
    ), "generic discovery selected a request without a validated successful response"

    # Run the full generic-facing parser on each real sample without placing any
    # captured body, credentials, or parsed personal fields in assertion output.
    applications_from_capture(
        capture,
        company=str(capture.get("company") or capture_path.stem),
    )


def test_saved_capture_corpus_contains_generic_parser_candidates() -> None:
    assert CAPTURE_SAMPLES, "config/captures contains no JSON regression samples"
    candidate_count = sum(len(discover_candidates(load_capture(path))) for path in CAPTURE_SAMPLES)
    assert candidate_count > 0, "saved capture corpus no longer exercises generic discovery"


def test_same_url_requests_keep_distinct_records_and_session_uses_selected_request() -> None:
    capture = {
        "company": "acmejobs",
        "pageUrl": "https://jobs.acme.test/personal/applications",
        "requests": [
            {
                "requestId": "web-1", "url": "https://jobs.acme.test/api/application/list?page=1", "method": "POST",
                "requestBody": {"page": 1}, "requestHeaders": {"authorization": "Bearer first"},
                "responseStatus": 500, "responseJson": {"code": "ERROR", "data": []},
            },
            {
                "captureId": "hook-2", "url": "https://jobs.acme.test/api/application/list?page=1", "method": "POST",
                "requestBody": {"page": 2}, "requestHeaders": {"authorization": "Bearer second"},
                "responseStatus": 200, "responseJson": {"data": {"records": [{
                    "id": "apply-22", "positionName": "平台研发", "stage": "面试中",
                }] }},
            },
            {
                "captureId": "hook-3", "url": "https://jobs.acme.test/api/application/list?page=1", "method": "POST",
                "requestBody": {"page": 3}, "requestHeaders": {"authorization": "Bearer third"},
                "responseStatus": 200, "responseJson": {"data": {"records": [{
                    "id": "apply-23", "positionName": "数据平台", "stage": "简历筛选",
                }] }},
            },
        ],
    }

    apps = applications_from_capture(capture, company="acmejobs")
    assert {(app.source_id, app.job_title) for app in apps} == {
        ("apply-22", "平台研发"), ("apply-23", "数据平台")}
    first = next(app for app in apps if app.source_id == "apply-22")
    evidence = first.extra["_capture_evidence"]
    assert evidence["request_index"] == 1
    session = session_payload_from_capture(capture, request_index=evidence["request_index"])
    assert session is not None
    assert session["headers"]["authorization"] == "Bearer second"
    assert session["applications"]["payload"] == {"page": 2}
    assert session["applications"]["url"].endswith("?page=1")


def test_recommendation_and_search_records_are_not_personal_applications() -> None:
    capture = {
        "company": "acmejobs", "pageUrl": "https://jobs.acme.test/personal/applications",
        "requests": [{
            "requestId": "jobs", "url": "https://jobs.acme.test/api/recommend/application/list", "method": "GET",
            "responseStatus": 200, "responseJson": {"data": {"records": [{
                "id": "job-1", "positionName": "平台研发", "stage": "招聘中",
            }]}},
        }],
    }
    assert applications_from_capture(capture, company="acmejobs") == []


def test_generic_discovery_accepts_personal_application_list_without_source_id() -> None:
    capture = {
        "company": "acmejobs", "pageUrl": "https://jobs.acme.test/personal/applications",
        "captureUuid": "capture-no-id", "requests": [{
            "url": "https://jobs.acme.test/api/my/application/list", "method": "GET",
            "responseStatus": 200, "responseJson": {"data": {"applications": [{
                "positionName": "平台研发", "applicationStatus": "筛选中", "applyTime": "2026-10-01T10:00:00Z",
                "privateNote": "synthetic-sensitive-marker",
            }] }},
        }],
    }

    candidates = discover_candidates(capture)
    applications = applications_from_capture(capture, company="acmejobs")

    assert len(candidates) == 1
    assert candidates[0].id_path == ""
    assert len(applications) == 1
    assert applications[0].source_id is None
    assert applications[0].job_title == "平台研发"
    assert "synthetic-sensitive-marker" not in repr(applications[0].extra)
    assert applications[0].extra["_capture_evidence"]["job_title_path"] == "positionName"


def test_generic_record_missing_status_is_retained_with_partial_diagnostic(tmp_path: Path) -> None:
    capture = {
        "company": "acmejobs", "pageUrl": "https://jobs.acme.test/personal/applications",
        "requests": [{
            "url": "https://jobs.acme.test/api/my/application/list", "method": "GET", "responseStatus": 200,
            "responseJson": {"data": {"applications": [{
                "applicationId": "synthetic-apply-1", "positionName": "平台研发", "applyTime": "2026-10-01T10:00:00Z",
            }]}},
        }],
    }

    with operation(feature="capture", name="parse", directory=tmp_path) as batch:
        applications = applications_from_capture(capture, company="acmejobs")

    assert len(applications) == 1
    assert applications[0].source_id == "synthetic-apply-1"
    assert applications[0].raw_status == "官网查看"
    assert any(event.code == "capture.STATUS_FIELD_MISSING" for event in batch.events)


def test_same_capture_without_source_id_replays_idempotently_and_keeps_same_title_rows(tmp_path: Path) -> None:
    db = tmp_path / "applications.sqlite3"
    capture = {
        "company": "acmejobs", "captureUuid": "capture-stable", "pageUrl": "https://jobs.acme.test/personal/applications",
        "requests": [{
            "url": "https://jobs.acme.test/api/my/application/list", "method": "GET", "responseStatus": 200,
            "responseJson": {"data": {"applications": [
                {"positionName": "平台研发", "applicationStatus": "筛选中", "applyTime": "2026-10-01T10:00:00Z"},
                {"positionName": "平台研发", "applicationStatus": "面试中", "applyTime": "2026-10-01T10:00:00Z"},
            ]}},
        }],
    }
    records = applications_from_capture(capture, company="acmejobs")

    assert upsert_capture_applications(db, records, company_label="Acme", capture_uuid="capture-stable", capture_host="jobs.acme.test") == (2, 0)
    with connect_database(db) as connection:
        first = connection.execute(
            "SELECT record_uuid,source_application_id,company_uuid,source_system,extra_data FROM applications"
        ).fetchall()
        company_ids = {row[2] for row in first}
        assert len(company_ids) == 1
        assert all(row[3] == "jobs.acme.test" for row in first)
        assert all('"request_index": 0' in row[4] for row in first)
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert len(first) == 2
    assert all(row[1] is None for row in first)

    assert upsert_capture_applications(db, records, company_label="Acme", capture_uuid="capture-stable", capture_host="jobs.acme.test") == (2, 0)
    with connect_database(db) as connection:
        after = connection.execute("SELECT record_uuid FROM applications").fetchall()
    assert {row[0] for row in after} == {row[0] for row in first}


def test_same_title_with_distinct_application_ids_keeps_stable_record_uuids(tmp_path: Path) -> None:
    db = tmp_path / "applications.sqlite3"
    apps = [
        RawApplication(company="acmejobs", job_title="平台研发", raw_status="已投递", source_id="apply-1"),
        RawApplication(company="acmejobs", job_title="平台研发", raw_status="面试中", source_id="apply-2"),
    ]
    assert upsert_capture_applications(db, apps, company_label="Acme", capture_uuid="c1", capture_host="jobs.acme.test") == (2, 0)
    with connect_database(db) as connection:
        first = connection.execute("SELECT record_uuid, extra_data FROM applications ORDER BY json_extract(extra_data, '$.source_id')").fetchall()
        assert len(first) == 2
        identities = [row[0] for row in first]

    refreshed = [RawApplication(company="acmejobs", job_title="平台研发", raw_status="已投递", source_id="apply-1")]
    assert upsert_capture_applications(db, refreshed, company_label="Acme Renamed", capture_uuid="c2", capture_host="jobs.acme.test") == (1, 0)
    with connect_database(db) as connection:
        after = connection.execute("SELECT record_uuid, company_key, company FROM applications ORDER BY json_extract(extra_data, '$.source_id')").fetchall()
    assert [row[0] for row in after] == identities
    assert all(row[1] == "acmejobs" for row in after)
    assert all(row[2] == "Acme Renamed" for row in after)


def test_missing_official_ids_use_local_fingerprint_without_faking_source_id(tmp_path: Path) -> None:
    db = tmp_path / "applications.sqlite3"
    records = [
        RawApplication(company="acmejobs", job_title="Platform Engineer", raw_status="官网查看", extra={
            "applied_at": "2026-10-01T10:00:00+00:00", "jobId": "job-1",
        }),
        RawApplication(company="acmejobs", job_title="Platform Engineer", raw_status="官网查看", extra={
            "applied_at": "2026-10-02T10:00:00+00:00", "jobId": "job-1",
        }),
    ]

    assert upsert_capture_applications(db, records, company_label="Acme", capture_uuid="capture-1", capture_host="jobs.acme.test") == (2, 0)
    with connect_database(db) as connection:
        first = connection.execute(
            "SELECT record_uuid, json_extract(extra_data, '$.source_id'), json_extract(extra_data, '$.source_fingerprint') "
            "FROM applications ORDER BY json_extract(extra_data, '$.source_fingerprint')"
        ).fetchall()
    assert len(first) == 2
    assert all(row[1] is None and row[2] for row in first)

    assert upsert_capture_applications(db, records, company_label="Acme", capture_uuid="capture-2", capture_host="jobs.acme.test") == (2, 0)
    with connect_database(db) as connection:
        after = connection.execute(
            "SELECT record_uuid FROM applications ORDER BY json_extract(extra_data, '$.source_fingerprint')"
        ).fetchall()
    assert [row[0] for row in first] == [row[0] for row in after]


def test_company_aliases_share_uuid_and_unknown_company_keys_stay_distinct(tmp_path: Path) -> None:
    db = tmp_path / "applications.sqlite3"
    upsert_capture_applications(
        db,
        [RawApplication(company="dji", job_title="工程师", raw_status="已投递", source_id="apply-dji")],
        company_label="大疆", capture_uuid="c1", capture_host="apply.careers.dji.com",
    )
    upsert_capture_applications(
        db,
        [RawApplication(company="DJI", job_title="测试工程师", raw_status="已投递", source_id="apply-dji-2")],
        company_label="DJI 大疆", capture_uuid="c2", capture_host="apply.careers.dji.com",
    )
    upsert_capture_applications(
        db,
        [RawApplication(company="custom-company-one", job_title="岗位甲", raw_status="已投递", source_id="apply-one")],
        company_label="未登记公司", capture_uuid="c3", capture_host="jobs.one.test",
    )
    upsert_capture_applications(
        db,
        [RawApplication(company="custom-company-two", job_title="岗位乙", raw_status="已投递", source_id="apply-two")],
        company_label="未登记公司", capture_uuid="c4", capture_host="jobs.two.test",
    )
    upsert_capture_applications(
        db,
        [RawApplication(company="dewu", job_title="岗位丙", raw_status="已投递", source_id="apply-dewu")],
        company_label="得物", capture_uuid="c5", capture_host="poizon.jobs.feishu.cn",
    )
    upsert_capture_applications(
        db,
        [RawApplication(company="poizon-jobs-feishu-cn", job_title="岗位丁", raw_status="已投递", source_id="apply-dewu-2")],
        company_label="POIZON", capture_uuid="c6", capture_host="poizon.jobs.feishu.cn",
    )

    with connect_database(db) as connection:
        dji_ids = {row[0] for row in connection.execute(
            "SELECT DISTINCT company_uuid FROM applications WHERE company_key IN ('dji','DJI')"
        )}
        custom_ids = {row[0] for row in connection.execute(
            "SELECT DISTINCT company_uuid FROM applications WHERE company_key LIKE 'custom-company-%'"
        )}
        dewu_ids = {row[0] for row in connection.execute(
            "SELECT DISTINCT company_uuid FROM applications WHERE company_key IN ('dewu','poizon-jobs-feishu-cn')"
        )}
    assert len(dji_ids) == 1
    assert len(custom_ids) == 2
    assert len(dewu_ids) == 1


def test_recapturing_archived_identity_restores_it_to_the_dashboard(tmp_path: Path) -> None:
    db = tmp_path / "applications.sqlite3"
    app = RawApplication(
        company="acmejobs", job_title="平台研发", raw_status="简历筛选", source_id="apply-archive-1",
    )
    assert upsert_capture_applications(
        db, [app], company_label="Acme", capture_uuid="c1", capture_host="jobs.acme.test",
    ) == (1, 0)
    original_uuid = list_applications(db)[0]["record_uuid"]
    archive_application(db, original_uuid)
    assert list_applications(db) == []

    assert upsert_capture_applications(
        db, [RawApplication(company="acmejobs", job_title="平台研发", raw_status="面试中", source_id="apply-archive-1")],
        company_label="Acme", capture_uuid="c2", capture_host="jobs.acme.test",
    ) == (1, 0)
    restored = list_applications(db)
    assert len(restored) == 1
    assert restored[0]["record_uuid"] == original_uuid
    assert restored[0]["official_progress"] == "面试中"
    with connect_database(db) as connection:
        assert connection.execute(
            "SELECT is_archived FROM companies WHERE company_uuid=?", (restored[0]["company_uuid"],)
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT state FROM application_identity_registry WHERE record_uuid=?", (original_uuid,)
        ).fetchone()[0] == "active"


def test_company_archive_keeps_opportunity_link_and_restore_reveals_it(tmp_path: Path) -> None:
    db = tmp_path / "applications.sqlite3"
    assert upsert_capture_applications(
        db,
        [RawApplication(company="acmejobs", job_title="平台研发", raw_status="已投递", source_id="apply-linked")],
        company_label="Acme", capture_uuid="c1", capture_host="jobs.acme.test",
    ) == (1, 0)
    application_uuid = link_job_application(db, "catalog-job-1", "Acme", "平台研发")
    assert job_application_links(db) == {"catalog-job-1": application_uuid}

    archive_application(db, application_uuid)
    assert job_application_links(db) == {}
    with connect_database(db) as connection:
        assert connection.execute("SELECT 1 FROM job_catalog_application_links WHERE job_id='catalog-job-1'").fetchone()

    company_uuid = list_applications(db, include_archived=True)[0]["company_uuid"]
    restore_company_applications(db, company_uuid)
    assert job_application_links(db) == {"catalog-job-1": application_uuid}


def test_same_title_records_without_stable_identity_are_reported_not_collapsed(tmp_path: Path) -> None:
    db = tmp_path / "applications.sqlite3"
    records = [
        RawApplication(company="acmejobs", job_title="平台研发", raw_status="已投递"),
        RawApplication(company="acmejobs", job_title="平台研发", raw_status="筛选中"),
    ]
    assert upsert_capture_applications(
        db, records, company_label="Acme", capture_uuid="c1", capture_host="jobs.acme.test",
    ) == (0, 2)
    assert list_applications(db) == []


def test_legacy_capture_extra_data_migration_keeps_required_hints_and_removes_raw_payload(tmp_path: Path) -> None:
    db = tmp_path / "applications.sqlite3"
    connection = connect_database(db)
    raw_extra = {
        "source_id": "application-1", "capture_uuid": "capture-1", "capture_host": "jobs.example.test",
        "applied_at": "2026-11-01 09:00:00", "projectId": "project-7", "projectName": "秋招",
        "recruitSubProjectCode": "campus-2026", "applyPositionId": "position-4",
        "resumeId": "resume-4", "personId": "person-9", "statusName": "简历筛选",
        "personalEmail": "private@example.test", "resume": {"phone": "123456"},
        "_capture_evidence": {"items_path": "data.list", "job_title_path": "positionName",
                              "request_id": "request-private", "status_path": "status"},
    }
    now = "2026-11-14T12:00:00"
    connection.execute(
        "INSERT INTO applications(record_uuid,company_key,company,job_title,created_at,updated_at,extra_data) "
        "VALUES(?,?,?,?,?,?,?)",
        ("record-1", "example", "Example", "后端工程师", now, now, json.dumps(raw_extra)),
    )
    connection.execute(
        "INSERT INTO archived_applications(record_uuid,company_key,archived_at,reason,record_json) "
        "VALUES(?,?,?,?,?)",
        ("record-archive-1", "example", now, "legacy", json.dumps({
            "record_uuid": "record-archive-1", "company_key": "example", "company": "Example",
            "job_title": "后端工程师", "extra_data": raw_extra,
        })),
    )
    connection.execute("DELETE FROM app_metadata WHERE key='capture_extra_data_minimal_v1'")
    connection.commit()
    connection.close()

    with connect_database(db) as migrated:
        active = json.loads(migrated.execute(
            "SELECT extra_data FROM applications WHERE record_uuid='record-1'"
        ).fetchone()[0])
        archived = json.loads(migrated.execute(
            "SELECT record_json FROM archived_applications WHERE record_uuid='record-archive-1'"
        ).fetchone()[0])
        archived_extra = json.loads(archived["extra_data"])
        assert active["projectId"] == "project-7"
        assert active["recruitSubProjectCode"] == "campus-2026"
        assert active["resumeId"] == "resume-4"
        assert active["personId"] == "person-9"
        assert active["statusName"] == "简历筛选"
        assert active["source_id"] == "application-1"
        assert "personalEmail" not in active and "resume" not in active
        assert "request_id" not in active["_capture_evidence"]
        assert "personalEmail" not in archived_extra and "resume" not in archived_extra
        assert archived_extra["resumeId"] == "resume-4"
        assert archived_extra["personId"] == "person-9"
        assert archived_extra["statusName"] == "简历筛选"
        assert active["projectId"] == archived_extra["projectId"]


