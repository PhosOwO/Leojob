from __future__ import annotations

from pathlib import Path
import json
import threading
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer

from jat.storage import (
    connect_database,
    create_job_application_intent,
    job_application_links,
    update_job_application_intent,
    link_job_application,
)
from jat.dashboard import _build_handler


def test_intents_are_separate_from_application_records_until_confirmed(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    first = create_job_application_intent(database, "job-1", "Acme", "Software Engineer")
    second = create_job_application_intent(database, "job-1", "Acme", "Software Engineer")

    assert first["status"] == second["status"] == "待确认"
    assert first["intent_id"] == second["intent_id"]
    with connect_database(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM job_application_intents").fetchone()[0] == 1


def test_verified_empty_attempt_preserves_existing_history(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    record_uuid = link_job_application(database, "old-job", "Acme", "Software Engineer")
    intent = create_job_application_intent(database, "job-1", "Acme", "Software Engineer")

    result = update_job_application_intent(database, intent["intent_id"], "待确认", "官网接口返回空列表")

    assert result["status"] == "待确认"
    with connect_database(database) as connection:
        rows = connection.execute("SELECT record_uuid FROM applications").fetchall()
    assert [row[0] for row in rows] == [record_uuid]


def test_success_does_not_link_opportunity_to_application_record(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    intent = create_job_application_intent(database, "job-1", "Acme", "Software Engineer")
    update_job_application_intent(database, intent["intent_id"], "已记录", "written")
    assert job_application_links(database) == {}

    record_uuid = link_job_application(database, "existing-job", "Acme", "Software Engineer")
    result = update_job_application_intent(database, intent["intent_id"], "已记录", "written")

    assert result["status"] == "已记录"
    assert job_application_links(database) == {"existing-job": record_uuid}


def test_dashboard_intent_routes_track_opportunity_and_refresh_link_state(tmp_path: Path) -> None:
    database = tmp_path / "applications.sqlite3"
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(json.dumps({"rows": [{
        "id": "job-1", "company": "Acme", "job": "Software Engineer", "active": True,
        "apply_url": "https://careers.example/jobs/1",
    }]}), encoding="utf-8")
    handler = _build_handler(
        database_path=database, sessions_path=tmp_path / "sessions.toml", captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json", llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None, opportunities_sheet=None, job_catalog_path=catalog_path, job_marks_path=tmp_path / "marks.json",
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def post(path: str, payload: dict[str, object]) -> dict[str, object]:
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}{path}", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as response:
            return json.loads(response.read())

    try:
        intent = post("/api/job-catalog/intents", {"job_id": "job-1", "company": "Acme", "job": "Software Engineer"})
        assert intent["ok"] is True
        assert intent["company_key"] == "acme"
        assert intent["apply_url"] == "https://careers.example/jobs/1"
        assert post("/api/job-catalog/intents", {"job_id": "job-1", "company": "Wrong", "job": "Software Engineer"})["ok"] is False
        catalog_path.write_text(json.dumps({"rows": [{
            "id": "job-1", "company": "Acme", "job": "Software Engineer", "active": True,
            "apply_url": "javascript:alert(1)",
        }]}), encoding="utf-8")
        assert post("/api/job-catalog/intents", {"job_id": "job-1", "company": "Acme", "job": "Software Engineer"})["ok"] is False
        link_job_application(database, "existing", "Acme", "Software Engineer")
        updated = post("/api/job-catalog/intents/update", {"intent_id": intent["intent_id"], "status": "已记录", "detail": "written"})
        assert updated["status"] == "已记录"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
