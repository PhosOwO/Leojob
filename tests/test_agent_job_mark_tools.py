import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from jat.agent.job_mark_tools import build_job_mark_preview, execute_job_mark_update
from jat.dashboard.job_catalog import update_mark


def _catalog_files(tmp_path: Path):
    catalog = tmp_path / "catalog.json"
    marks = tmp_path / "marks.json"
    catalog.write_text(json.dumps({"rows": [
        {"id": "a1", "company": "Example Inc", "job": "Backend", "active": True},
        {"id": "a2", "company": "Example Incorporated", "job": "Frontend", "active": True},
        {"id": "a3", "company": "Example Inc", "job": "Closed", "active": False},
        {"id": "b1", "company": "Other Co", "job": "Designer", "active": True},
    ]}), encoding="utf-8")
    marks.write_text(json.dumps({"company:example": "不投"}), encoding="utf-8")
    return catalog, marks


def test_preview_shows_company_scope_without_internal_keys_or_ids(tmp_path: Path):
    catalog, marks = _catalog_files(tmp_path)

    preview = build_job_mark_preview(catalog, marks, "a1", "已投")

    assert preview.company_key == "example"
    assert preview.active_job_count == 2
    assert preview.current_mark == "不投"
    assert "Example" in preview.display_target
    assert "2 个在招岗位" in preview.display_change
    assert "company:example" not in preview.display_target
    assert "a1" not in preview.display_target


def test_execute_rechecks_exact_approved_target_under_lock_and_writes_mark(tmp_path: Path):
    catalog, marks = _catalog_files(tmp_path)
    preview = build_job_mark_preview(catalog, marks, "a1", "已投")
    checked = []
    context = {
        "job_catalog_path": str(catalog), "job_marks_path": str(marks),
        "approved_job_id": "a1", "approved_company_key": preview.company_key,
        "approved_digest": preview.digest, "approved_previous_mark": preview.current_mark,
        "approved_new_mark": preview.new_mark,
    }

    result = execute_job_mark_update(
        {"job_id": "a1", "mark": "已投"}, context,
        privacy_checker=lambda payload: checked.append(payload),
    )

    assert result["mark"] == "已投"
    assert result["affected_job_count"] == 2
    assert json.loads(marks.read_text(encoding="utf-8"))["company:example"] == "已投"
    assert checked and "company:example" not in checked[0]


@pytest.mark.parametrize("job_id", ["missing", "a3"])
def test_preview_rejects_missing_or_inactive_job(tmp_path: Path, job_id: str):
    catalog, marks = _catalog_files(tmp_path)
    with pytest.raises(ValueError, match="有效岗位"):
        build_job_mark_preview(catalog, marks, job_id, "已投")


@pytest.mark.parametrize("change", ["mark", "group"])
def test_execute_rejects_stale_preview_without_writing(tmp_path: Path, change: str):
    catalog, marks = _catalog_files(tmp_path)
    preview = build_job_mark_preview(catalog, marks, "a1", "已投")
    context = {
        "job_catalog_path": str(catalog), "job_marks_path": str(marks),
        "approved_job_id": "a1", "approved_company_key": preview.company_key,
        "approved_digest": preview.digest, "approved_previous_mark": preview.current_mark,
        "approved_new_mark": preview.new_mark,
    }
    if change == "mark":
        marks.write_text(json.dumps({"company:example": ""}), encoding="utf-8")
    else:
        data = json.loads(catalog.read_text(encoding="utf-8"))
        data["rows"].append({"id": "a4", "company": "Example Inc", "job": "Data", "active": True})
        catalog.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="发生变化"):
        execute_job_mark_update({"job_id": "a1", "mark": "已投"}, context, privacy_checker=lambda _p: None)
    stored = json.loads(marks.read_text(encoding="utf-8"))
    assert stored.get("company:example") != "已投"


def test_args_cannot_request_favorite_or_extra_fields():
    from jat.agent.job_mark_tools import JobMarkArgs
    with pytest.raises(Exception):
        JobMarkArgs(job_id="a1", mark="收藏")
    with pytest.raises(Exception):
        JobMarkArgs(job_id="a1", mark="已投", company_key="other")


def test_concurrent_company_mark_writes_do_not_lose_each_other(tmp_path: Path):
    marks = tmp_path / "marks.json"
    marks.write_text("{}", encoding="utf-8")

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(update_mark, marks, "company-a", "已投")
        second = pool.submit(update_mark, marks, "company-b", "不投")
        first.result()
        second.result()

    stored = json.loads(marks.read_text(encoding="utf-8"))
    assert stored == {"company:company-a": "已投", "company:company-b": "不投"}
