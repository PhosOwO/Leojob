from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from jat.company import default_catalog
from jat.company.identity import capture_filename, company_key_from_host, validate_company_key


REPO_ROOT = Path(__file__).resolve().parents[1]
GENERATOR_PATH = REPO_ROOT / "scripts" / "generate_company_catalog.py"
GENERATOR_SPEC = importlib.util.spec_from_file_location("generate_company_catalog", GENERATOR_PATH)
assert GENERATOR_SPEC is not None and GENERATOR_SPEC.loader is not None
GENERATOR = importlib.util.module_from_spec(GENERATOR_SPEC)
GENERATOR_SPEC.loader.exec_module(GENERATOR)
def test_catalog_resolves_known_company_domains_and_aliases() -> None:
    catalog = default_catalog()

    assert catalog.company_for_host("join.qq.com").key == "tencent"
    assert catalog.company_for_host("sub.campus.jd.com").key == "jd"
    assert catalog.company_for_host("jobs.bilibili.com").key == "bilibili"
    assert catalog.company_for_host("poizon.jobs.feishu.cn").key == "dewu"
    assert catalog.company_for_host("zhaopin.meituan.com").key == "meituan"
    assert catalog.resolve_company_key("腾讯控股") == "tencent"
    assert catalog.resolve_company_key("DJI 大疆") == "dji"
    assert catalog.resolve_company_key("哔哩哔哩") == "bilibili"
    assert catalog.resolve_company_key("得物") == "dewu"
    assert catalog.resolve_company_key("美团") == "meituan"


def test_catalog_resolves_provider_domains() -> None:
    catalog = default_catalog()

    assert catalog.provider_for_host("abc.mokahr.com").key == "moka"
    assert catalog.provider_for_host("tenant.italent.cn").key == "beisen"
    assert catalog.provider_for_host("campus.nowcoder.com").key == "niuke"


def test_company_identity_allows_labels_but_rejects_path_values() -> None:
    assert validate_company_key("小红书") == "小红书"
    assert capture_filename("DJI 大疆") == "dji大疆-latest.json"

    with pytest.raises(ValueError):
        validate_company_key("../secret")

    with pytest.raises(ValueError):
        validate_company_key("bad:name")


def test_company_key_from_host_prefers_company_like_segment() -> None:
    assert company_key_from_host("job.xiaohongshu.com") == "xiaohongshu"
    assert company_key_from_host("apply.careers.dji.com") == "dji"


def test_extension_catalog_generator_is_deterministic_and_check_detects_stale_output(tmp_path: Path) -> None:
    source = REPO_ROOT / "src" / "jat" / "company" / "catalog.json"
    generated = REPO_ROOT / "extensions" / "job-application-tracker-capture" / "data" / "catalog.generated.json"
    temporary_output = tmp_path / "catalog.generated.json"

    assert GENERATOR.is_catalog_current(source, generated)
    GENERATOR.generate_catalog(source, temporary_output)
    assert temporary_output.read_text(encoding="utf-8") == generated.read_text(encoding="utf-8")
    assert GENERATOR.is_catalog_current(source, temporary_output)

    temporary_output.write_text('{"companies": [], "providers": []}\n', encoding="utf-8")
    assert not GENERATOR.is_catalog_current(source, temporary_output)
    assert GENERATOR.main(["--check", "--source", str(source), "--output", str(temporary_output)]) == 1

