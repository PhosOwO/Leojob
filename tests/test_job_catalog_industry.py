from __future__ import annotations

import json
from pathlib import Path

from jat.dashboard.job_catalog import industry_key, read_catalog, update_industry_mappings


def test_industry_key_deduplicates_format_variants() -> None:
    assert industry_key(" AI、 大模型 ") == industry_key("大模型/AI")
    assert industry_key("ＡＩ") == industry_key("ai")


def test_industry_mappings_reclassify_rows_and_can_be_reset(tmp_path: Path) -> None:
    catalog_path = tmp_path / "catalog.json"
    marks_path = tmp_path / "marks.json"
    catalog_path.write_text(json.dumps({"rows": [
        {"id": "job-1", "company": "Acme", "job": "算法", "industry": "AI、大模型", "active": True},
        {"id": "job-2", "company": "Beta", "job": "产品", "industry": "大模型/AI", "active": True},
    ]}), encoding="utf-8")

    update_industry_mappings(marks_path, [{"source": "AI、大模型", "target": "人工智能"}])
    rows = read_catalog(catalog_path, marks_path)["rows"]
    assert [row["industry"] for row in rows] == ["人工智能", "人工智能"]
    assert [row["industry_source"] for row in rows] == ["AI、大模型", "大模型/AI"]
    assert len({row["industry_key"] for row in rows}) == 1

    update_industry_mappings(marks_path, [{"source": "大模型/AI", "target": ""}])
    rows = read_catalog(catalog_path, marks_path)["rows"]
    assert [row["industry"] for row in rows] == ["AI、大模型", "大模型/AI"]
