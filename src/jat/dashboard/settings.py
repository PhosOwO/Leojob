from __future__ import annotations

import json
import os
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from jat.resume.llm import LlmConfig, ResumeLlmError, load_llm_config, test_llm_connection


def read_api_settings(llm_config_path: Path, tencent_config_path: Path) -> dict[str, object]:
    llm_file = _read_toml(llm_config_path)
    tencent_file = _read_toml(tencent_config_path)
    llm_key_source = "environment" if _env("JOB_APPLICATION_LLM_API_KEY") else "file" if _text(llm_file.get("api_key")) else ""
    tencent_environment = _tencent_environment_source()
    tencent_source = "environment" if tencent_environment else ("file" if _text(tencent_file.get("token")) else "")
    return {
        "llm": {
            "base_url": _env("JOB_APPLICATION_LLM_BASE_URL") or _text(llm_file.get("base_url")) or "https://api.openai.com/v1",
            "model": _env("JOB_APPLICATION_LLM_MODEL") or _text(llm_file.get("model")) or "gpt-4.1-mini",
            "timeout_seconds": _env("JOB_APPLICATION_LLM_TIMEOUT_SECONDS") or _text(llm_file.get("timeout_seconds")) or "180",
            "api_key_configured": bool(llm_key_source),
            "api_key_source": llm_key_source,
            "environment_override": any(_env(name) for name in (
                "JOB_APPLICATION_LLM_API_KEY", "JOB_APPLICATION_LLM_BASE_URL",
                "JOB_APPLICATION_LLM_MODEL", "JOB_APPLICATION_LLM_TIMEOUT_SECONDS",
            )),
        },
        "tencent_docs": {
            "token_configured": bool(tencent_source),
            "token_source": tencent_source,
            "environment_override": bool(tencent_environment),
        },
    }


def save_api_settings(
    *, llm_config_path: Path, tencent_config_path: Path, payload: dict[str, object],
) -> dict[str, object]:
    service = str(payload.get("service") or "")
    if service == "llm":
        existing = _read_toml(llm_config_path)
        base_url = str(payload.get("base_url") or "").strip().rstrip("/")
        model = str(payload.get("model") or "").strip()
        api_key = str(payload.get("api_key") or "").strip()
        timeout = str(payload.get("timeout_seconds") or "180").strip()
        if not _valid_base_url(base_url):
            raise ValueError("请输入有效的 HTTP(S) 服务地址。")
        if not model or len(model) > 200:
            raise ValueError("请输入有效的模型名称。")
        if len(api_key) > 4096:
            raise ValueError("API Key 长度无效。")
        try:
            timeout_seconds = int(timeout)
        except ValueError as exc:
            raise ValueError("超时时间需为 1 到 600 秒。") from exc
        if not 1 <= timeout_seconds <= 600:
            raise ValueError("超时时间需为 1 到 600 秒。")
        saved_key = api_key or _text(existing.get("api_key"))
        if not saved_key and not _env("JOB_APPLICATION_LLM_API_KEY"):
            raise ValueError("请输入 API Key。")
        values: dict[str, str | int] = {
            "base_url": base_url,
            "model": model,
            "timeout_seconds": timeout_seconds,
        }
        if saved_key:
            values["api_key"] = saved_key
        _write_toml(llm_config_path, values)
    elif service == "tencent_docs":
        token = str(payload.get("token") or "").strip()
        if token:
            if len(token) > 8192:
                raise ValueError("腾讯文档令牌长度无效。")
            _write_toml(tencent_config_path, {"token": token})
        elif not _text(_read_toml(tencent_config_path).get("token")) and not _tencent_environment_source():
            raise ValueError("请输入腾讯文档令牌。")
    else:
        raise ValueError("未知配置项。")
    return read_api_settings(llm_config_path, tencent_config_path)


def test_api_connection(
    *, llm_config_path: Path, tencent_config_path: Path, payload: dict[str, object],
) -> None:
    service = str(payload.get("service") or "")
    if service == "llm":
        try:
            existing = load_llm_config(llm_config_path)
        except ResumeLlmError:
            existing = None
        base_url = str(payload.get("base_url") or "").strip().rstrip("/")
        model = str(payload.get("model") or "").strip()
        api_key = str(payload.get("api_key") or "").strip()
        timeout = str(payload.get("timeout_seconds") or (existing.timeout_seconds if existing else 180)).strip()
        try:
            timeout_seconds = int(timeout)
        except ValueError as exc:
            raise ValueError("超时时间需为 1 到 600 秒。") from exc
        config = LlmConfig(
            base_url=base_url or (existing.base_url if existing else "https://api.openai.com/v1"),
            api_key=api_key or (existing.api_key if existing else ""),
            model=model or (existing.model if existing else ""),
            timeout_seconds=timeout_seconds,
        )
        try:
            test_llm_connection(config)
        except ResumeLlmError as exc:
            raise ValueError(str(exc)) from exc
        return
    if service == "tencent_docs":
        from jat.dashboard.job_catalog import test_tencent_docs_connection

        test_tencent_docs_connection(
            tencent_config_path,
            str(payload.get("token") or "").strip(),
        )
        return
    raise ValueError("未知配置项。")


def read_tencent_docs_token(config_path: Path | None) -> str:
    source = _tencent_environment_source()
    if source:
        return source[1]
    if config_path is None:
        return ""
    return _text(_read_toml(config_path).get("token"))


def _read_toml(path: Path) -> dict[str, object]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"本地配置文件无法读取：{path.name}") from exc
    return data if isinstance(data, dict) else {}


def _write_toml(path: Path, values: dict[str, str | int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(
        f"{key} = {json.dumps(value, ensure_ascii=False)}\n"
        for key, value in values.items()
    )
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as temporary:
            temporary.write(content)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _valid_base_url(value: str) -> bool:
    if not value or len(value) > 2048:
        return False
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme in {"http", "https"}
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


def _tencent_environment_source() -> tuple[str, str] | None:
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as env_key:
                token = str(winreg.QueryValueEx(env_key, "TENCENT_DOCS_TOKEN")[0]).strip()
                if token:
                    return "environment", token
        except (OSError, ImportError):
            pass
    token = _env("TENCENT_DOCS_TOKEN")
    return ("environment", token) if token else None


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _text(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text.upper() == "TODO" else text
