from __future__ import annotations

from pathlib import Path

from job_excel.resume_llm import load_llm_config


def test_load_llm_config_reads_toml_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("JOB_EXCEL_LLM_API_KEY", raising=False)
    monkeypatch.delenv("JOB_EXCEL_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("JOB_EXCEL_LLM_MODEL", raising=False)
    monkeypatch.delenv("JOB_EXCEL_LLM_TIMEOUT_SECONDS", raising=False)
    config_path = tmp_path / "llm.toml"
    config_path.write_text(
        """
base_url = "https://llm.example/v1"
api_key = "file-key"
model = "example-model"
timeout_seconds = 12
""".strip(),
        encoding="utf-8",
    )

    config = load_llm_config(config_path)

    assert config.base_url == "https://llm.example/v1"
    assert config.api_key == "file-key"
    assert config.model == "example-model"
    assert config.timeout_seconds == 12


def test_load_llm_config_env_overrides_file(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "llm.toml"
    config_path.write_text(
        """
base_url = "https://llm.example/v1"
api_key = "file-key"
model = "file-model"
timeout_seconds = 12
""".strip(),
        encoding="utf-8",
    )
    monkeypatch.setenv("JOB_EXCEL_LLM_API_KEY", "env-key")
    monkeypatch.setenv("JOB_EXCEL_LLM_MODEL", "env-model")

    config = load_llm_config(config_path)

    assert config.api_key == "env-key"
    assert config.model == "env-model"
    assert config.base_url == "https://llm.example/v1"
