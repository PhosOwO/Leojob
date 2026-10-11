from __future__ import annotations

import json
import os
import re
import tomllib
import time
from dataclasses import dataclass
from pathlib import Path
from urllib import error, request

from jat.resume.llm_diagnostics import LlmInteractionLog, endpoint_metadata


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
    diagnostic_operation: str | None = None,
) -> dict[str, object]:
    journal = LlmInteractionLog(diagnostic_operation) if diagnostic_operation else None
    try:
        llm_config = config or load_llm_config(config_path)
    except Exception as exc:
        if journal:
            journal.record("configuration", outcome="error", error_type=type(exc).__name__)
        raise
    endpoint_host, endpoint_path = endpoint_metadata(llm_config.base_url)
    truncated = False
    for attempt in range(2):
        messages = [{"role": "system", "content": system_prompt}]
        if attempt:
            messages.append({
                "role": "system",
                "content": (
                    "上一轮结果未通过 JSON 解析。请重新完成原任务，只输出一个完整、合法的 JSON 对象；"
                    "不要使用 Markdown 代码围栏，不要在 JSON 前后添加说明；保持内容简洁，确保所有字符串和括号闭合。"
                ),
            })
        messages.append({"role": "user", "content": user_prompt})
        payload = {
            "model": llm_config.model,
            "messages": messages,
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
        started_at = time.monotonic()
        http_status: int | None = None
        try:
            with request.urlopen(req, timeout=llm_config.timeout_seconds) as response:
                getcode = getattr(response, "getcode", None)
                http_status = getcode() if callable(getcode) else None
                raw = response.read().decode("utf-8")
        except error.URLError as exc:
            if journal:
                journal.record(
                    "request", attempt=attempt + 1, model=llm_config.model,
                    endpoint_host=endpoint_host, endpoint_path=endpoint_path,
                    request_bytes=len(body), http_status=getattr(exc, "code", None),
                    elapsed_ms=round((time.monotonic() - started_at) * 1000),
                    outcome="error", error_type=type(exc).__name__,
                )
            raise ResumeLlmError(f"大模型请求失败：{exc}") from exc

        elapsed_ms = round((time.monotonic() - started_at) * 1000)

        try:
            data = json.loads(raw)
            choice = data["choices"][0]
            message = choice["message"]
            content = message.get("content")
            finish_reason = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError, AttributeError, json.JSONDecodeError) as exc:
            if journal:
                journal.record(
                    "response", attempt=attempt + 1, model=llm_config.model,
                    endpoint_host=endpoint_host, endpoint_path=endpoint_path,
                    request_bytes=len(body), response_bytes=len(raw.encode("utf-8")),
                    http_status=http_status, elapsed_ms=elapsed_ms, outcome="invalid_response",
                    error_type=type(exc).__name__,
                )
            raise ResumeLlmError("大模型响应格式异常。") from exc

        truncated = truncated or finish_reason == "length"
        if message.get("refusal"):
            if journal:
                journal.record(
                    "response", attempt=attempt + 1, model=llm_config.model,
                    endpoint_host=endpoint_host, endpoint_path=endpoint_path,
                    request_bytes=len(body), response_bytes=len(raw.encode("utf-8")),
                    http_status=http_status, finish_reason=finish_reason, elapsed_ms=elapsed_ms,
                    outcome="refused",
                )
            raise ResumeLlmError("模型拒绝生成评审内容，请检查输入后重试。")
        if isinstance(content, list):
            content = "".join(
                item.get("text", "") for item in content if isinstance(item, dict) and isinstance(item.get("text"), str)
            )
        if not isinstance(content, str) or not content.strip():
            if journal:
                journal.record(
                    "response", attempt=attempt + 1, model=llm_config.model,
                    endpoint_host=endpoint_host, endpoint_path=endpoint_path,
                    request_bytes=len(body), response_bytes=len(raw.encode("utf-8")),
                    http_status=http_status, finish_reason=finish_reason, elapsed_ms=elapsed_ms,
                    outcome="empty_content",
                )
            if attempt == 0:
                continue
            raise ResumeLlmError("大模型连续两次未返回内容，请重试或检查模型配置。")
        try:
            parsed = parse_json_content(content)
            if journal:
                journal.record(
                    "response", attempt=attempt + 1, model=llm_config.model,
                    endpoint_host=endpoint_host, endpoint_path=endpoint_path,
                    request_bytes=len(body), response_bytes=len(raw.encode("utf-8")),
                    http_status=http_status, finish_reason=finish_reason, elapsed_ms=elapsed_ms,
                    outcome="json_ok", response_key_count=len(parsed),
                )
            return parsed
        except ResumeLlmError as exc:
            if journal:
                journal.record(
                    "response", attempt=attempt + 1, model=llm_config.model,
                    endpoint_host=endpoint_host, endpoint_path=endpoint_path,
                    request_bytes=len(body), response_bytes=len(raw.encode("utf-8")),
                    http_status=http_status, finish_reason=finish_reason, elapsed_ms=elapsed_ms,
                    outcome="invalid_json", error_type=type(exc).__name__,
                )
            if attempt == 0:
                continue
            if truncated:
                raise ResumeLlmError("大模型连续两次未能完整输出 JSON，可能是结果被截断；请减少评审内容后重试。") from exc
            raise ResumeLlmError("大模型连续两次未返回合法 JSON，请重试或检查模型配置。") from exc

    raise ResumeLlmError("大模型连续两次未返回合法 JSON，请重试或检查模型配置。")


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
