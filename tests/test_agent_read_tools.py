from pathlib import Path

import pytest

from jat.agent import read_tools


def _checker_calls():
    payloads = []

    def check(payload: str) -> None:
        payloads.append(payload)

    return payloads, check


def test_applications_search_filters_bounds_and_omits_database_row_id(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(read_tools, "list_applications", lambda _path: [
        {"record_uuid": "private-row-id", "company": "Example Co", "job_title": "Engineer",
         "application_status": "已投", "official_progress": "笔试", "sync_status": "已同步"},
        {"record_uuid": "private-row-id-2", "company": "Other Co", "job_title": "Designer",
         "application_status": "待投", "official_progress": "", "sync_status": ""},
    ])
    payloads, checker = _checker_calls()

    result = read_tools.applications_search(
        read_tools.ApplicationsSearchArgs(query="example", limit=1),
        database_path=tmp_path / "business.sqlite3",
        privacy_checker=checker,
    )

    assert result["total"] == 1
    assert result["records"] == [{
        "company": "Example Co", "job_title": "Engineer", "application_status": "已投",
        "official_progress": "笔试", "sync_status": "已同步",
    }]
    assert "private-row-id" not in payloads[0]
    assert len(payloads) == 1


def test_applications_search_defaults_to_latest_per_company_and_can_return_explicit_history(monkeypatch, tmp_path: Path):
    rows = [
        {"record_uuid": "old", "company_uuid": "company-1", "company": "Example Co", "job_title": "Old Role",
         "application_status": "已投", "official_progress": "简历筛选", "sync_status": "", "applied_at": "2025-01-01",
         "created_at": "2025-01-01T10:00:00"},
        {"record_uuid": "new", "company_uuid": "company-1", "company": "Example Co", "job_title": "New Role",
         "application_status": "已投", "official_progress": "面试", "sync_status": "", "applied_at": "2025-02-01",
         "created_at": "2025-02-01T10:00:00"},
        {"record_uuid": "other", "company_uuid": "company-2", "company": "Other Co", "job_title": "Designer",
         "application_status": "已投", "official_progress": "笔试", "sync_status": "", "applied_at": "2025-01-10",
         "created_at": "2025-01-10T10:00:00"},
    ]
    monkeypatch.setattr(read_tools, "list_applications", lambda _path: rows)
    _payloads, checker = _checker_calls()
    args = read_tools.ApplicationsSearchArgs(query="Example")

    latest = read_tools.applications_search(
        args, database_path=tmp_path / "business.sqlite3", privacy_checker=checker,
    )
    history = read_tools.applications_search(
        args, database_path=tmp_path / "business.sqlite3", privacy_checker=checker, history_requested=True,
    )

    assert latest["mode"] == "latest_per_company"
    assert latest["total"] == 1
    assert [row["job_title"] for row in latest["records"]] == ["New Role"]
    assert history["mode"] == "history"
    assert history["total"] == 2
    assert {row["job_title"] for row in history["records"]} == {"Old Role", "New Role"}


def test_jobs_search_and_recommend_use_only_catalog_facts(monkeypatch, tmp_path: Path):
    rows = [
        {"id": "job-1", "company": "Example", "job": "Backend", "industry": "Tech",
         "location": "Shanghai", "apply_url": "https://careers.example/jobs/1",
         "active": True, "applied": False, "mark": ""},
        {"id": "job-2", "company": "Example", "job": "Frontend", "industry": "Tech",
         "location": "Shanghai", "active": True, "applied": True, "mark": ""},
        {"id": "job-3", "company": "Other", "job": "Backend", "industry": "Tech",
         "location": "Beijing", "active": False, "applied": False, "mark": ""},
    ]
    monkeypatch.setattr(read_tools, "_catalog_rows", lambda *_args: rows)
    _payloads, checker = _checker_calls()
    common = {
        "database_path": tmp_path / "business.sqlite3",
        "catalog_path": tmp_path / "jobs.json",
        "marks_path": tmp_path / "marks.json",
        "privacy_checker": checker,
    }

    searched = read_tools.jobs_search(read_tools.JobsSearchArgs(query="backend"), **common)
    recommended = read_tools.jobs_recommend(read_tools.JobsRecommendArgs(query="backend"), **common)

    assert searched["total"] == 1
    assert searched["jobs"][0]["id"] == "job-1"
    assert searched["jobs"][0]["apply_url"] == "https://careers.example/jobs/1"
    assert recommended["total"] == 1
    assert recommended["jobs"][0]["id"] == "job-1"


def test_job_detail_requires_active_snapshot_and_returns_bounded_fields(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(read_tools, "_catalog_rows", lambda *_args: [{
        "id": "job-1", "company": "Example", "job": "Backend",
        "apply_url": "https://careers.example/jobs/1", "description": "D" * 3500,
        "active": True,
    }])
    payloads, checker = _checker_calls()
    kwargs = {
        "database_path": tmp_path / "business.sqlite3", "catalog_path": tmp_path / "jobs.json",
        "marks_path": tmp_path / "marks.json", "privacy_checker": checker,
    }

    detail = read_tools.job_detail(read_tools.JobDetailArgs(job_id="job-1"), **kwargs)
    assert len(detail["job"]["description"]) <= 3000
    assert detail["job"]["apply_url"] == "https://careers.example/jobs/1"
    assert len(payloads) == 1
    with pytest.raises(ValueError, match="找不到该岗位"):
        read_tools.job_detail(read_tools.JobDetailArgs(job_id="missing"), **kwargs)


def test_job_apply_links_require_http_hosts_without_credentials() -> None:
    assert read_tools._is_public_http_url("https://careers.example/jobs/1")
    assert not read_tools._is_public_http_url("javascript:alert(1)")
    assert not read_tools._is_public_http_url("http://localhost/jobs/1")
    assert not read_tools._is_public_http_url("https://user:pass@careers.example/jobs/1")


def test_diagnostics_summary_allowlists_aggregate_fields_only(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(read_tools, "collect_metrics", lambda **_kwargs: {
        "since": "7d", "files_read": 4, "malformed_lines": 2,
        "evidence": "must not escape", "path": "C:/private/path",
        "features": {
            "sync": {
                "operations": 2, "normal_return": 1, "exception_end": 1,
                "business_outcomes": {"success": 1, "failed": 1},
                "stages": {"fetch": {"succeeded": 1, "failed": 1,
                                       "duration_ms": {"n": 2, "p50": 10.0, "p95": 20.0}}},
                "issue_batches": [{"code": "NETWORK_TIMEOUT", "batches": 1, "evidence": "secret"}],
            },
        },
    })
    payloads, checker = _checker_calls()

    result = read_tools.diagnostics_summary(
        read_tools.DiagnosticsSummaryArgs(), diagnostics_path=tmp_path / "diagnostics", privacy_checker=checker,
    )

    assert result["features"]["sync"]["operations"] == 2
    assert "evidence" not in result
    assert "path" not in payloads[0]
    assert "must not escape" not in payloads[0]
    assert "secret" not in payloads[0]


def test_diagnostics_summary_bounds_untrusted_labels_and_omitted_categories(monkeypatch, tmp_path: Path):
    features = {
        f"feature-{index}": {
            "operations": 1, "normal_return": 1, "exception_end": 0,
            "business_outcomes": {"done": 1},
            "stages": {
                f"stage-{stage}": {"succeeded": 1, "failed": 0, "skipped": 0,
                                    "duration_ms": {"n": 0, "p50": None, "p95": None}}
                for stage in range(25)
            },
            "issue_batches": [{"code": "bad label with instructions", "batches": 1}],
        }
        for index in range(23)
    }
    monkeypatch.setattr(read_tools, "collect_metrics", lambda **_kwargs: {
        "since": "7d", "files_read": 1, "features": features,
    })
    payloads, checker = _checker_calls()

    result = read_tools.diagnostics_summary(
        read_tools.DiagnosticsSummaryArgs(), diagnostics_path=tmp_path / "diagnostics", privacy_checker=checker,
    )

    assert len(result["features"]) == 8
    assert result["omitted_feature_count"] == 15
    first = next(iter(result["features"].values()))
    assert first["omitted_stage_count"] == 20
    assert first["issue_batches"][0]["code"] == "其他"
    assert "bad label with instructions" not in payloads[0]
    assert len(payloads[0]) <= 12_000


def test_result_schema_rejects_unexpected_fields_and_argument_limits():
    with pytest.raises(Exception):
        read_tools.ApplicationsSearchArgs(query="x" * 501)
    with pytest.raises(Exception):
        read_tools.validate_tool_result("jobs_search", {"total": 0, "jobs": [], "path": "private"})


def test_privacy_checker_rejection_prevents_result_delivery(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(read_tools, "list_applications", lambda _path: [])

    def reject(_payload: str) -> None:
        raise ValueError("privacy blocked")

    with pytest.raises(ValueError, match="privacy blocked"):
        read_tools.applications_search(
            read_tools.ApplicationsSearchArgs(), database_path=tmp_path / "business.sqlite3", privacy_checker=reject,
        )

