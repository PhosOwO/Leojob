from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib import error, request


class ResumeLlmError(RuntimeError):
    pass


@dataclass(frozen=True)
class LlmConfig:
    base_url: str
    api_key: str
    model: str
    timeout_seconds: int


def load_llm_config(config_path: Path | None = None) -> LlmConfig:
    file_values = _load_llm_config_file(config_path)
    api_key = _config_value("api_key", file_values, "JOB_APPLICATION_LLM_API_KEY")
    if not api_key:
        path_hint = f" 或填写 {config_path}" if config_path else ""
        raise ResumeLlmError(f"未配置大模型 API Key，请设置 JOB_APPLICATION_LLM_API_KEY{path_hint}。")
    timeout_text = _config_value(
        "timeout_seconds",
        file_values,
        "JOB_APPLICATION_LLM_TIMEOUT_SECONDS",
    ) or "60"
    try:
        timeout_seconds = int(timeout_text)
    except ValueError:
        timeout_seconds = 60
    return LlmConfig(
        base_url=(
            _config_value("base_url", file_values, "JOB_APPLICATION_LLM_BASE_URL")
            or "https://api.openai.com/v1"
        ).rstrip("/"),
        api_key=api_key,
        model=_config_value("model", file_values, "JOB_APPLICATION_LLM_MODEL") or "gpt-4.1-mini",
        timeout_seconds=timeout_seconds,
    )


def complete_json(
    *,
    system_prompt: str,
    user_prompt: str,
    config: LlmConfig | None = None,
    config_path: Path | None = None,
) -> dict[str, object]:
    llm_config = config or load_llm_config(config_path)
    payload = {
        "model": llm_config.model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = request.Request(
        f"{llm_config.base_url}/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {llm_config.api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=llm_config.timeout_seconds) as response:
            raw = response.read().decode("utf-8")
    except error.URLError as exc:
        raise ResumeLlmError(f"大模型请求失败：{exc}") from exc

    try:
        data = json.loads(raw)
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise ResumeLlmError("大模型响应格式异常。") from exc

    return parse_json_content(str(content))


def _load_llm_config_file(config_path: Path | None) -> dict[str, object]:
    if config_path is None or not config_path.exists():
        return {}
    try:
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ResumeLlmError(f"大模型配置文件格式错误：{config_path}") from exc
    if not isinstance(data, dict):
        return {}
    return data


def _config_value(name: str, file_values: dict[str, object], *env_names: str) -> str:
    for env_name in env_names:
        env_value = os.environ.get(env_name, "").strip()
        if env_value:
            return env_value
    value = file_values.get(name)
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.upper() == "TODO":
        return ""
    return text


def parse_json_content(content: str) -> dict[str, object]:
    content = content.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", content, flags=re.DOTALL)
    if fenced:
        content = fenced.group(1).strip()
    else:
        content = _extract_json_object(content)
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ResumeLlmError("大模型返回的内容不是合法 JSON。") from exc
    if not isinstance(data, dict):
        raise ResumeLlmError("大模型返回的 JSON 根节点不是对象。")
    return data


def _extract_json_object(content: str) -> str:
    start = content.find("{")
    if start < 0:
        return content
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(content)):
        char = content[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return content[start : index + 1].strip()
    return content
