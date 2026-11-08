from __future__ import annotations

import pytest

from jat.agent.application_tools import (
    ApplicationIntentAmbiguous, ApplicationIntentNotFound, execute_application_intent_update,
    preview_application_intent_update, resolve_application_intent_for_update,
)
from jat.storage import connect_database, create_job_application_intent, update_job_application_intent


def test_preview_and_update_are_scoped_to_one_status_and_preserve_detail(tmp_path):
    database = tmp_path / "applications.sqlite3"
    intent = create_job_application_intent(database, "job-1", "Acme", "Engineer")
    update_job_application_intent(database, intent["intent_id"], "待确认", "保留的跟踪说明")

    preview = preview_application_intent_update(database, intent["intent_id"], "需要处理")
    assert resolve_application_intent_for_update(database, "Acme", "Engineer", "需要处理") == preview
    assert preview == {
        "intent_id": intent["intent_id"], "company": "Acme", "job_title": "Engineer",
        "current_status": "待确认", "new_status": "需要处理",
    }
    result = execute_application_intent_update(
        {"company": "Acme", "job_title": "Engineer", "status": "需要处理"},
        {"database": str(database), "approved_intent_id": intent["intent_id"], "approved_expected_status": "待确认"},
    )
    assert result == {
        "company": "Acme", "job_title": "Engineer",
        "status": "需要处理", "previous_status": "待确认",
    }
    with connect_database(database) as connection:
        row = connection.execute("SELECT status,detail FROM job_application_intents WHERE intent_id=?", (intent["intent_id"],)).fetchone()
    assert tuple(row) == ("需要处理", "保留的跟踪说明")


def test_agent_update_rejects_linking_status_and_stale_preview(tmp_path):
    database = tmp_path / "applications.sqlite3"
    intent = create_job_application_intent(database, "job-1", "Acme", "Engineer")
    with pytest.raises(ValueError):
        preview_application_intent_update(database, intent["intent_id"], "已记录")

    update_job_application_intent(database, intent["intent_id"], "需要处理", "")
    with pytest.raises(ValueError, match="已变化"):
        execute_application_intent_update(
            {"company": "Acme", "job_title": "Engineer", "status": "需要处理"},
            {"database": str(database), "approved_intent_id": intent["intent_id"], "approved_expected_status": "待确认"},
        )


def test_target_resolution_requires_exact_unique_company_and_job(tmp_path):
    database = tmp_path / "applications.sqlite3"
    create_job_application_intent(database, "job-1", "Acme", "Engineer")
    with pytest.raises(ApplicationIntentNotFound):
        resolve_application_intent_for_update(database, "Acme", "Other Role", "需要处理")
    create_job_application_intent(database, "job-2", "Acme", "Engineer")
    with pytest.raises(ApplicationIntentAmbiguous):
        resolve_application_intent_for_update(database, "Acme", "Engineer", "需要处理")
