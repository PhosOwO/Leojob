from __future__ import annotations

import json
from pathlib import Path

from job_excel.jd_categories import normalize_categories, read_jd_categories, regenerate_jd_categories
from job_excel.resume_jd import build_job_digest, read_job_digests


def test_read_job_digests_builds_stable_job_key(tmp_path: Path) -> None:
    path = tmp_path / "jd_matches.json"
    path.write_text(
        json.dumps(
            [
                {
                    "company": "tencent",
                    "company_label": "腾讯",
                    "applied_title": "AI全栈工程师",
                    "requirements": "熟悉 RAG 和 Agent。",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    jobs = read_job_digests(path)

    assert jobs[0].job_key == "腾讯|AI全栈工程师"
    assert "熟悉 RAG 和 Agent" in jobs[0].raw_text


def test_normalize_categories_adds_other_for_missing_jobs() -> None:
    jobs = [
        build_job_digest({"company_label": "腾讯", "applied_title": "AI全栈工程师"}),
        build_job_digest({"company_label": "京东", "applied_title": "Java后端工程师"}),
    ]

    categories = normalize_categories(
        {
            "categories": [
                {
                    "id": "ai_agent",
                    "label": "AI Agent",
                    "summary": "Agent",
                    "common_requirements": ["LLM"],
                    "representative_job_keys": ["腾讯|AI全栈工程师"],
                    "job_keys": ["腾讯|AI全栈工程师"],
                }
            ]
        },
        jobs,
    )

    assert [category.id for category in categories] == ["ai_agent", "other"]
    assert categories[1].job_keys == ["京东|Java后端工程师"]


def test_regenerate_jd_categories_writes_file_with_fake_llm(tmp_path: Path) -> None:
    jd_matches = tmp_path / "jd_matches.json"
    categories_path = tmp_path / "jd_categories.json"
    jd_matches.write_text(
        json.dumps(
            [
                {"company_label": "腾讯", "applied_title": "AI全栈工程师"},
                {"company_label": "大疆", "applied_title": "AI全栈开发工程师"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    categories = regenerate_jd_categories(
        jd_matches_path=jd_matches,
        categories_path=categories_path,
        llm=lambda jobs: {
            "categories": [
                {
                    "id": "ai_agent",
                    "label": "AI Agent",
                    "summary": "强调 Agent 和 AI 应用。",
                    "common_requirements": ["Agent"],
                    "representative_job_keys": ["腾讯|AI全栈工程师"],
                    "job_keys": [job["job_key"] for job in jobs],
                }
            ]
        },
    )

    assert categories[0].label == "AI Agent"
    assert categories_path.exists()
    assert read_jd_categories(categories_path)[0].job_keys == ["腾讯|AI全栈工程师", "大疆|AI全栈开发工程师"]
