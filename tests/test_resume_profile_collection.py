from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from jat.storage import (
    _collected_field_signature,
    connect_database,
    get_active_resume_fill_profile,
    save_resume_fill_profile,
    collect_resume_fill_fields,
)


@pytest.fixture
def profile_database(tmp_path: Path) -> Path:
    path = tmp_path / "applications.sqlite"
    connection = connect_database(path)
    connection.close()
    save_resume_fill_profile(path, "resume-1", {
        "basic": {"name": "Test Candidate"},
        "job_intent": {},
        "experience": [],
        "application_extra": {"custom_fields": {}},
    })
    return path


def _profile(path: Path) -> dict:
    active = get_active_resume_fill_profile(path)
    assert active is not None
    return active["profile"]


def test_collection_deduplicates_same_section_but_preserves_distinct_sections(profile_database: Path) -> None:
    fields = [
        {"label": "工作内容", "value": "交付工作A", "module": "experience", "scope": "record", "recordIndex": 0, "section": "工作经历"},
        {"label": "工作内容", "value": "交付实习B", "module": "experience", "scope": "record", "recordIndex": 0, "section": "实习经历"},
    ]

    first = collect_resume_fill_fields(profile_database, source_host="jobs.example.test", fields=fields)
    assert first["saved"] == 2
    assert first["skipped"] == 0
    assert [item["status"] for item in first["results"]] == ["saved", "saved"]
    assert {item["source_section"] for item in _profile(profile_database)["application_extra"]["custom_fields"].values()} == {"工作经历", "实习经历"}

    second = collect_resume_fill_fields(profile_database, source_host="jobs.example.test", fields=fields)
    assert second["saved"] == 0
    assert second["skipped"] == 2
    assert [item["status"] for item in second["results"]] == ["skipped", "skipped"]


def test_collection_does_not_deduplicate_different_labels_with_same_value(profile_database: Path) -> None:
    result = collect_resume_fill_fields(profile_database, source_host="jobs.example.test", fields=[
        {"label": "当前城市", "value": "北京", "module": "basic", "section": "个人信息"},
        {"label": "期望城市", "value": "北京", "module": "job_intent", "section": "求职意向"},
    ])

    assert result["saved"] == 2
    assert len(_profile(profile_database)["application_extra"]["custom_fields"]) == 2


def test_legacy_sectionless_signature_only_matches_sectionless_input(profile_database: Path) -> None:
    label, module, scope, record_index = "补充问题", "other", "module", 0
    old_signature = _collected_field_signature(label, module, scope, record_index)
    old_id = hashlib.sha256(old_signature.encode("utf-8")).hexdigest()[:24]
    profile = _profile(profile_database)
    profile["application_extra"]["custom_fields"][old_id] = {
        "label": label, "value": "历史答案", "module": module, "scope": scope,
        "record_index": record_index, "values": {},
    }
    save_resume_fill_profile(profile_database, "resume-1", profile)

    legacy_repeat = collect_resume_fill_fields(profile_database, source_host="jobs.example.test", fields=[
        {"label": label, "value": "新的答案", "module": module, "scope": scope},
    ])
    sectioned_candidate = collect_resume_fill_fields(profile_database, source_host="jobs.example.test", fields=[
        {"label": label, "value": "区块答案", "module": module, "scope": scope, "section": "补充问题"},
    ])

    assert legacy_repeat["results"][0]["status"] == "skipped"
    assert sectioned_candidate["results"][0]["status"] == "saved"
    assert len(_profile(profile_database)["application_extra"]["custom_fields"]) == 2


def test_collection_accepts_all_profile_modules_and_reports_unknown_module(profile_database: Path) -> None:
    modules = [
        "basic", "job_intent", "education", "experience", "internships", "projects",
        "campus_experience", "language_skills", "computer_skills", "certificates", "family_members",
        "awards", "publications", "patents", "portfolio", "competitions", "skills",
        "self_evaluation", "hobbies", "other",
    ]
    fields = [
        {"label": f"字段-{module}", "value": "值", "module": module, "section": module}
        for module in modules
    ]
    fields.append({"label": "不支持字段", "value": "值", "module": "future_module", "section": "未来模块"})

    result = collect_resume_fill_fields(profile_database, source_host="jobs.example.test", fields=fields)

    assert result["saved"] == len(modules)
    assert result["skipped"] == 0
    assert [item["status"] for item in result["results"][:-1]] == ["saved"] * len(modules)
    assert result["results"][-1]["status"] == "error"
    assert result["results"][-1]["reason"] == "资料模块不受支持"


@pytest.mark.parametrize("source_host", ["", "https://jobs.example.test", "bad host", "-bad.example", "bad-.example", "jobs..example", "a" * 64 + ".test"])
def test_collection_rejects_invalid_source_host(profile_database: Path, source_host: str) -> None:
    with pytest.raises(ValueError, match="来源网站无效"):
        collect_resume_fill_fields(profile_database, source_host=source_host, fields=[
            {"label": "字段", "value": "值", "module": "other"},
        ])


@pytest.mark.parametrize("source_host", ["jobs.example.test", "example.test.", "127.0.0.1", "[::1]"])
def test_collection_accepts_dns_and_ip_hosts(profile_database: Path, source_host: str) -> None:
    result = collect_resume_fill_fields(profile_database, source_host=source_host, fields=[
        {"label": "字段", "value": "值", "module": "other"},
    ])
    assert result["saved"] == 1


@pytest.mark.parametrize("fields", [[], [{}] * 201])
def test_collection_rejects_empty_or_oversized_batches(profile_database: Path, fields: list[dict]) -> None:
    with pytest.raises(ValueError, match="待保存字段数量无效"):
        collect_resume_fill_fields(profile_database, source_host="jobs.example.test", fields=fields)


def test_collection_reports_bad_fields_without_discarding_valid_siblings(profile_database: Path) -> None:
    fields = [
        {"label": "学校", "value": "示例大学", "module": "education", "section": "教育经历"},
        {"label": "错误模块", "value": "值", "module": "unknown"},
        {"label": "错误范围", "value": "值", "module": "other", "scope": "row"},
        {"label": "错误序号", "value": "值", "module": "education", "scope": "record", "recordIndex": True},
        {"label": "错误来源", "value": "值", "module": "other", "frameHost": "not a host"},
        {"label": 17, "value": "值", "module": "other"},
    ]

    result = collect_resume_fill_fields(profile_database, source_host="jobs.example.test", fields=fields)

    assert result["saved"] == 1
    assert result["skipped"] == 0
    assert [item["status"] for item in result["results"]] == ["saved", "error", "error", "error", "error", "error"]
    assert len(_profile(profile_database)["application_extra"]["custom_fields"]) == 1


def test_collection_capacity_boundary_is_reported_per_item(profile_database: Path) -> None:
    fields = [
        {"label": f"自定义字段{i}", "value": f"值{i}", "module": "other", "section": "其他"}
        for i in range(81)
    ]

    result = collect_resume_fill_fields(profile_database, source_host="jobs.example.test", fields=fields)

    assert result["saved"] == 80
    assert result["skipped"] == 1
    assert result["results"][-1] == {"index": 80, "status": "skipped", "reason": "自定义资料数量已达上限"}
    assert len(_profile(profile_database)["application_extra"]["custom_fields"]) == 80


def test_concurrent_collection_requests_preserve_all_distinct_fields(profile_database: Path) -> None:
    workers = 4
    barrier = Barrier(workers)

    def collect(index: int) -> dict:
        barrier.wait(timeout=5)
        return collect_resume_fill_fields(profile_database, source_host="jobs.example.test", fields=[
            {"label": f"并发字段{index}", "value": f"值{index}", "module": "other", "section": "并发"},
        ])

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(collect, range(workers)))

    assert [result["saved"] for result in results] == [1] * workers
    assert len(_profile(profile_database)["application_extra"]["custom_fields"]) == workers
