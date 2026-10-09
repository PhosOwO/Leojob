from __future__ import annotations

import json
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError

import pytest
from openpyxl import Workbook, load_workbook

from jat.capture.ingest import ingest_capture_payload
from jat.core.models import ApplicationEndpointConfig, ExcelColumns, RawApplication, SessionConfig
from jat.dashboard import _build_handler
from jat.executor import IssueSpec, current_operation, operation, read_reports, record_issue, stage
from jat.executor.diagnostics import store
from jat.progress.registry import AdapterRegistry
from jat.sync import sync_workbook
from jat.capture.rules import CaptureRule, save_builtin_rule
from jat.progress.rule_based import fetch_rule_based_applications


def capture(status: object = "面试中") -> dict[str, object]:
    return {"company": "acme", "companyLabel": "Acme", "pageUrl": "https://jobs.example.test/my/apply",
            "requests": [{"url": "https://jobs.example.test/api/apply/list?token=private", "method": "GET",
                          "responseJson": {"applications": [{"id": "apply-1", "jobTitle": "开发工程师", "status": status}]}}]}


def ingest(tmp_path: Path, payload: dict[str, object], **kwargs):
    return ingest_capture_payload(payload=payload, captures_dir=tmp_path / "captures",
                                  sessions_path=tmp_path / "sessions.toml", workbook_path=tmp_path / "progress.xlsx", **kwargs)


def test_concurrent_operations_are_isolated_and_other_features_can_reuse_collector(tmp_path: Path):
    def run(index: int):
        with operation(feature="resume" if index % 2 else "progress", name="test", directory=tmp_path) as batch:
            with stage("parse", company=f"company-{index}", record_uuid=f"record-{index}"):
                record_issue(IssueSpec("resume.INVALID_TEXT", "文本不可用", "检查输入"))
                assert current_operation() is batch
            return batch.id

    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(run, range(8)))
    reports = read_reports(tmp_path)
    assert len(set(ids)) == len(reports) == 8
    assert len(read_reports(tmp_path, feature="resume")) == 4
    for report in reports:
        companies = {event["company"] for event in report["events"]}
        assert len(companies) == 1
    assert current_operation() is None


def test_nested_exception_has_one_cause_and_stable_batch_id(tmp_path: Path):
    with pytest.raises(ValueError) as caught:
        with operation(feature="progress", name="sync", directory=tmp_path) as batch:
            with stage("outer"):
                with stage("inner"):
                    raise ValueError("token=do-not-save-this")
    report = read_reports(tmp_path)[0]
    errors = [event for event in report["events"] if event["severity"] == "error"]
    assert len(errors) == 1
    assert errors[0]["stage"] == "inner"
    assert errors[0]["location"].startswith("test_diagnostics.py:")
    assert caught.value.diagnostics_id == report["id"] == batch.id
    assert "do-not-save-this" not in json.dumps(report)
    assert current_operation() is None


def test_diagnostics_exclude_credentials_bodies_query_and_contact_info(tmp_path: Path):
    with operation(feature="progress", name="sync", directory=tmp_path):
        record_issue(IssueSpec("capture.TEST", "结构异常", "检查路径"), company="person@example.com",
                     evidence={"url": "https://user:secret@example.test/apply?token=secret#private",
                               "requestHeaders": {"cookie": "secret"}, "responseJson": {"phone": "13812345678"},
                               "raw_status": "token=secret", "status_path": "data.status"})
    report = read_reports(tmp_path)[0]
    text = json.dumps(report)
    assert "secret" not in text and "13812345678" not in text and "person@example.com" not in text
    assert report["events"][0]["evidence"] == {"url": "https://example.test/apply", "raw_status": "[已隐藏]", "status_path": "data.status"}


def test_diagnostic_storage_failure_does_not_fail_completed_work(tmp_path: Path, monkeypatch):
    def fail(*args):
        raise PermissionError("denied")
    monkeypatch.setattr("jat.executor.diagnostics.collector.save_report", fail)
    with operation(feature="progress", name="sync", directory=tmp_path) as batch:
        batch.completed = 1
    assert not batch.saved
    assert batch.status == "warning"
    assert batch.events[-1].code == "sync.DIAGNOSTIC_SAVE_FAILED"


def test_store_retention_and_read_does_not_create_missing_database(tmp_path: Path, monkeypatch):
    assert read_reports(tmp_path) == []
    assert not tmp_path.joinpath("diagnostics.sqlite3").exists()
    monkeypatch.setattr(store, "MAX_REPORTS", 3)
    for index in range(5):
        with operation(feature="progress", name=str(index), directory=tmp_path):
            pass
    assert len(read_reports(tmp_path)) == 3


def test_invalid_json_is_located_and_old_workbook_is_unchanged(tmp_path: Path):
    _, first = ingest(tmp_path, capture())
    old = (tmp_path / "progress.xlsx").read_bytes()
    bad = capture()
    bad["requests"][0].pop("responseJson")
    bad["requests"][0]["responseText"] = '{"data":'
    _, summary = ingest(tmp_path, bad)
    assert summary.diagnostics_status == "failed"
    assert old == (tmp_path / "progress.xlsx").read_bytes()
    report = next(report for report in read_reports(tmp_path / "diagnostics") if report["id"] == summary.diagnostics_id)
    error = next(event for event in report["events"] if event["code"] == "capture.JSON_INVALID")
    assert error["evidence"]["line"] == 1
    assert error["evidence"]["url"].endswith("/api/apply/list")
    assert first.diagnostics_id != summary.diagnostics_id


def test_numeric_status_uses_text_fallback_and_record_uuid(tmp_path: Path):
    _, summary = ingest(tmp_path, capture(123))
    workbook = load_workbook(tmp_path / "progress.xlsx")
    sheet = workbook.active
    assert sheet.cell(2, 3).value == "状态待识别"
    headers = [cell.value for cell in sheet[1]]
    record_uuid = sheet.cell(2, headers.index("__row_uuid") + 1).value
    report = read_reports(tmp_path / "diagnostics")[0]
    warning = next(event for event in report["events"] if event["code"] == "capture.STATUS_UNMAPPED")
    assert warning["record_uuid"] == record_uuid
    assert warning["evidence"]["raw_status"] == "123"
    assert summary.diagnostics_status == "warning"


def test_conflicting_endpoints_do_not_write_and_report_reason(tmp_path: Path):
    payload = capture()
    second = capture("笔试中")["requests"][0]
    second["url"] = "https://jobs.example.test/api/apply/history"
    payload["requests"].append(second)
    with pytest.raises(RuntimeError):
        ingest(tmp_path, payload)
    assert not (tmp_path / "progress.xlsx").exists()
    report = read_reports(tmp_path / "diagnostics")[0]
    assert any(event["code"] == "capture.ENDPOINT_CONFLICT" for event in report["events"])


def test_active_query_does_not_silently_fall_back_to_capture(tmp_path: Path, monkeypatch):
    ingest(tmp_path, capture())
    previous = load_workbook(tmp_path / "progress.xlsx").active.cell(2, 4).value
    def denied(session):
        raise HTTPError("https://jobs.example.test/api/apply?token=secret", 403, "denied", {}, None)
    monkeypatch.setattr("jat.sync.workbook.fetch_rule_based_applications", denied)
    summary = sync_workbook(tmp_path / "progress.xlsx", sheet_name=None, registry=AdapterRegistry(),
                            sessions={"acme": SessionConfig("acme", True, "https://jobs.example.test", {"cookie": "secret"},
                                                           applications=ApplicationEndpointConfig("GET", "/api/apply"))},
                            columns=ExcelColumns(), captures_dir=tmp_path / "captures", active_query=True)
    assert summary.rows_updated == 0 and summary.diagnostics_status == "failed"
    sheet = load_workbook(tmp_path / "progress.xlsx").active
    assert sheet.cell(2, 3).value == "面试中" and sheet.cell(2, 4).value == previous
    report = next(report for report in read_reports(tmp_path / "diagnostics") if report["id"] == summary.diagnostics_id)
    error = next(event for event in report["events"] if event["code"] == "progress.ACCESS_DENIED")
    assert error["certainty"] == "unknown"
    assert "secret" not in json.dumps(report)


def test_partial_company_failure_is_not_reported_as_success(tmp_path: Path, monkeypatch):
    workbook = Workbook()
    workbook.active.append(["公司", "岗位", "官网进度"])
    workbook.active.append(["acme", "岗位一", "旧状态"])
    workbook.active.append(["other", "岗位二", "旧状态"])
    workbook.save(tmp_path / "progress.xlsx")
    def fetch(session):
        if session.company == "other":
            raise TimeoutError()
        return [RawApplication("acme", "岗位一", "面试中")]
    monkeypatch.setattr("jat.sync.workbook.fetch_rule_based_applications", fetch)
    sessions = {name: SessionConfig(name, True, "https://example.test", {"cookie": "secret"},
                                   applications=ApplicationEndpointConfig("GET", "/api/apply")) for name in ("acme", "other")}
    summary = sync_workbook(tmp_path / "progress.xlsx", sheet_name=None, registry=AdapterRegistry(), sessions=sessions,
                            columns=ExcelColumns(), captures_dir=tmp_path / "captures", active_query=True)
    assert summary.diagnostics_status == "partial" and summary.rows_updated == 1
    report = read_reports(tmp_path / "diagnostics")[0]
    assert report["failed"] == 1
    assert any(event["code"] == "progress.REQUEST_TIMEOUT" and event["company"] == "other" for event in report["events"])


def test_dashboard_details_reads_shared_capture_reports(tmp_path: Path):
    _, summary = ingest(tmp_path, capture(456))
    handler = _build_handler(excel_path=tmp_path / "progress.xlsx", sheet_name=None,
                             sessions_path=tmp_path / "sessions.toml", captures_dir=tmp_path / "captures",
                             jd_matches_path=tmp_path / "jd.json", jd_categories_path=tmp_path / "categories.json",
                             llm_config_path=tmp_path / "llm.toml", opportunities_path=None, opportunities_sheet=None,
                             columns=ExcelColumns())
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/api/diagnostics") as response:
            result = json.load(response)
        assert result["ok"] and result["reports"][0]["id"] == summary.diagnostics_id
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.parametrize(("response", "expected"), [
    ({"code": 401, "message": "请先登录"}, "progress.AUTH_REJECTED"),
    ({"success": False, "message": "登录已过期"}, "progress.SESSION_EXPIRED"),
    ({"success": False, "code": 900}, "progress.RESPONSE_REJECTED"),
    ({"data": {}}, "capture.ITEMS_PATH_MISMATCH"),
])
def test_official_business_failures_have_specific_codes(tmp_path: Path, monkeypatch, response, expected):
    from io import BytesIO

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: BytesIO(json.dumps(response).encode()))
    session = SessionConfig("acme", True, "https://example.test", {"cookie": "private"},
                            applications=ApplicationEndpointConfig("GET", "/api/apply", items_path="data.list"))
    with pytest.raises(RuntimeError):
        with operation(feature="progress", name="sync", directory=tmp_path):
            with stage("official_query", company="acme", record_uuid="row-1"):
                fetch_rule_based_applications(session)
    report = read_reports(tmp_path)[0]
    errors = [event for event in report["events"] if event["severity"] == "error"]
    assert len(errors) == 1 and errors[0]["code"] == expected
    assert errors[0]["record_uuid"] == "row-1"


def test_known_empty_endpoint_is_valid_and_preserves_history(tmp_path: Path):
    ingest(tmp_path, capture())
    previous = (tmp_path / "progress.xlsx").read_bytes()
    rules_path = tmp_path / "rules.json"
    save_builtin_rule(CaptureRule("acme", "GET", "/api/apply/list", "applications", "jobTitle", "status"), rules_path)
    payload = capture()
    payload["requests"][0]["responseJson"] = {"applications": []}
    _, summary = ingest(tmp_path, payload, builtin_rules_path=rules_path)
    assert summary.status == "empty" and summary.diagnostics_status == "success"
    assert (tmp_path / "progress.xlsx").read_bytes() == previous


def test_workbook_write_failure_is_reported_with_original_file_preserved(tmp_path: Path, monkeypatch):
    ingest(tmp_path, capture())
    previous = (tmp_path / "progress.xlsx").read_bytes()
    def locked(*args):
        raise PermissionError("locked")
    monkeypatch.setattr("openpyxl.workbook.workbook.Workbook.save", locked)
    with pytest.raises(RuntimeError):
        ingest(tmp_path, capture("笔试中"))
    assert (tmp_path / "progress.xlsx").read_bytes() == previous
    report = read_reports(tmp_path / "diagnostics")[0]
    assert report["status"] == "failed"
    assert any(event["code"] == "sync.FILE_ACCESS_DENIED" and event["stage"] == "workbook_write" for event in report["events"])
