from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from urllib.error import HTTPError

from jat.capture import applications_from_capture
from jat.capture import load_capture
from jat.capture.discovery import discover_candidates
from jat.capture.importer import session_payload_from_capture
from jat.core.models import RawApplication
from jat.core.response import classify_response
from jat.storage import connect_database, upsert_capture_applications
from jat.progress import build_default_registry
from jat.progress.diagnostics import ISSUES as PROGRESS_ISSUES, query_exception
from jat.core.models import ApplicationEndpointConfig, SessionConfig
from jat.executor import DiagnosticError
from jat.sync.workbook import ExcelColumns, sync_workbook


CAPTURE_SAMPLES = sorted((Path(__file__).parents[1] / "config" / "captures").glob("*.json"))


@pytest.mark.parametrize(
    ("request_case", "expected"),
    [
        ({"responseStatus": 401, "responseJson": {"message": "please login"}}, "http_error"),
        ({"responseStatus": 200, "responseParseStatus": "non_json", "responseBodyCaptured": True}, "non_json"),
        ({"responseStatus": 200, "responseParseStatus": "invalid_json", "responseBodyCaptured": True}, "invalid_json"),
        ({"responseStatus": 200, "responseJson": {"code": 401, "message": "未登录"}}, "login_invalid"),
        ({"responseStatus": 200, "responseJson": {"code": 403, "message": "无权限"}}, "permission_denied"),
        ({"responseStatus": 200, "responseJson": {"code": -1, "message": "page不能为空"}}, "required_field_missing"),
        ({"responseStatus": 200, "responseJson": {"code": 0, "data": []}}, "valid"),
        ({"responseStatus": 200, "responseJson": {"data": None}}, "undetermined"),
        ({"responseStatus": 200, "responseJson": {"data": {"unexpected": []}}}, "valid"),
    ],
)
def test_response_classifier_distinguishes_failure_empty_and_shape(request_case: dict[str, object], expected: str) -> None:
    assert classify_response(request_case)["kind"] == expected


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


def test_live_http_failure_preserves_progress_query_time_and_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位", "官网进度", "同步状态", "上次同步", "__row_uuid", "__company_key"])
    sheet.append(["快手", "平台研发", "历史面试中", "已同步", "2026-10-01 12:00:00", "row-1", "kuaishou"])
    workbook.save(workbook_path)

    def fail_request(request: object, timeout: int) -> object:
        raise HTTPError("https://campus.kuaishou.cn/api/application/list", 401, "Unauthorized", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", fail_request)
    sync_workbook(
        workbook_path, sheet_name=None, registry=build_default_registry(),
        sessions={"kuaishou": SessionConfig(
            company="kuaishou", enabled=True, base_url="https://campus.kuaishou.cn",
            headers={"authorization": "Bearer local"}, applications=ApplicationEndpointConfig(
                method="GET", url="/api/application/list", items_path="data.list",
                job_title_path="jobName", status_path="status", id_path="id"))},
        columns=ExcelColumns(), active_query=True,
    )
    result = load_workbook(workbook_path, data_only=True)
    row = next(result.active.iter_rows(min_row=2, values_only=True))
    assert row[2] == "历史面试中"
    assert row[4] == "2026-10-01 12:00:00"
    assert row[5] == "row-1"
    assert row[6] == "kuaishou"
