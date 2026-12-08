from __future__ import annotations

import http.client
import json
import os
import re
import tomllib
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib import error, request
from typing import Callable

from jat.resume.llm_diagnostics import LlmInteractionLog, endpoint_metadata
from jat.privacy import PrivacyError, assert_model_request_safe


MAX_MODEL_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_TIMEOUT_SECONDS = 600


class ResumeLlmError(RuntimeError):
    pass


class ResumeLlmStreamUnsupported(ResumeLlmError):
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
    ) or "180"
    try:
        timeout_seconds = int(timeout_text)
    except ValueError as exc:
        raise ResumeLlmError("大模型超时时间必须是 1 到 600 秒之间的整数。") from exc
    result = LlmConfig(
        base_url=(
            _config_value("base_url", file_values, "JOB_APPLICATION_LLM_BASE_URL")
            or "https://api.openai.com/v1"
        ).rstrip("/"),
        api_key=api_key,
        model=_config_value("model", file_values, "JOB_APPLICATION_LLM_MODEL") or "gpt-4.1-mini",
        timeout_seconds=timeout_seconds,
    )
    _validate_config(result)
    return result


def test_llm_connection(config: LlmConfig) -> None:
    """Send a tiny completion request without logging or returning secret data."""
    _validate_config(config)
    payload = {
        "model": config.model,
        "messages": [{"role": "user", "content": "Reply with a JSON object like {\"ok\":true}."}],
        "response_format": {"type": "json_object"},
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = request.Request(
        f"{config.base_url}/chat/completions", data=body,
        headers={"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=min(config.timeout_seconds, 20)) as response:
            result = json.loads(response.read(64_000).decode("utf-8"))
    except error.HTTPError as exc:
        message = {
            401: "认证失败，请检查 API Key。",
            403: "服务拒绝访问，请检查账号权限。",
            404: "服务地址或模型名称不存在。",
            429: "服务限流或额度不足。",
        }.get(exc.code, f"模型服务返回 HTTP {exc.code}。")
        raise ResumeLlmError(message) from None
    except (error.URLError, TimeoutError, OSError):
        raise ResumeLlmError("无法连接模型服务，请检查服务地址和网络。") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ResumeLlmError("模型服务响应格式无效。") from None
    choices = result.get("choices") if isinstance(result, dict) else None
    if not isinstance(choices, list) or not choices:
        raise ResumeLlmError("模型服务未返回有效结果，请检查模型名称和接口兼容性。")


def complete_json(
    *,
    system_prompt: str,
    user_prompt: str,
    config: LlmConfig | None = None,
    config_path: Path | None = None,
    diagnostic_operation: str | None = None,
    thinking_mode: str | None = None,
    stream_response: bool = False,
    privacy_purpose: str = "resume",
) -> dict[str, object]:
    journal = LlmInteractionLog(diagnostic_operation) if diagnostic_operation else None
    try:
        llm_config = config or load_llm_config(config_path)
    except Exception as exc:
        if journal:
            journal.record("configuration", outcome="error", error_type=type(exc).__name__)
        raise
    _validate_config(llm_config)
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
        if stream_response:
            payload["stream"] = True
        payload.update(_thinking_parameters(llm_config.base_url, thinking_mode))
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            assert_model_request_safe(body.decode("utf-8"), purpose=privacy_purpose)
        except PrivacyError as exc:
            raise ResumeLlmError(str(exc)) from None
        req = request.Request(
            f"{llm_config.base_url}/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {llm_config.api_key}",
                "Content-Type": "application/json",
                **({"Accept": "text/event-stream"} if stream_response else {}),
            },
            method="POST",
        )
        http_status: int | None = None
        for read_attempt in range(2):
            started_at = time.monotonic()
            try:
                with request.urlopen(req, timeout=llm_config.timeout_seconds) as response:
                    getcode = getattr(response, "getcode", None)
                    http_status = getcode() if callable(getcode) else None
                    if stream_response:
                        raw = _read_streamed_chat_response(response)
                    else:
                        raw_bytes = response.read(MAX_MODEL_RESPONSE_BYTES + 1)
                        if len(raw_bytes) > MAX_MODEL_RESPONSE_BYTES:
                            raise ResumeLlmError("大模型响应超过大小限制，请缩短输入或减少输出后重试。")
                        raw = raw_bytes.decode("utf-8")
                break
            except ResumeLlmError:
                raise
            except http.client.IncompleteRead as exc:
                if journal:
                    journal.record(
                        "request", attempt=attempt * 2 + read_attempt + 1, model=llm_config.model,
                        endpoint_host=endpoint_host, endpoint_path=endpoint_path,
                        request_bytes=len(body), http_status=http_status,
                        elapsed_ms=round((time.monotonic() - started_at) * 1000),
                        outcome="incomplete_read", error_type=type(exc).__name__,
                    )
                if read_attempt == 0:
                    continue
                raise ResumeLlmError("模型服务提前中断了响应，自动重试后仍失败，请稍后重试。") from None
            except (error.URLError, OSError) as exc:
                if journal:
                    journal.record(
                        "request", attempt=attempt * 2 + read_attempt + 1, model=llm_config.model,
                        endpoint_host=endpoint_host, endpoint_path=endpoint_path,
                        request_bytes=len(body), http_status=getattr(exc, "code", None),
                        elapsed_ms=round((time.monotonic() - started_at) * 1000),
                        outcome="error", error_type=type(exc).__name__,
                    )
                raise ResumeLlmError("大模型请求失败，请检查服务地址、网络和模型配置后重试。") from exc

        request_attempt = attempt * 2 + read_attempt + 1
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
                    "response", attempt=request_attempt, model=llm_config.model,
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
                    "response", attempt=request_attempt, model=llm_config.model,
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
                    "response", attempt=request_attempt, model=llm_config.model,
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
                    "response", attempt=request_attempt, model=llm_config.model,
                    endpoint_host=endpoint_host, endpoint_path=endpoint_path,
                    request_bytes=len(body), response_bytes=len(raw.encode("utf-8")),
                    http_status=http_status, finish_reason=finish_reason, elapsed_ms=elapsed_ms,
                    outcome="json_ok", response_key_count=len(parsed),
                )
            return parsed
        except ResumeLlmError as exc:
            if journal:
                journal.record(
                    "response", attempt=request_attempt, model=llm_config.model,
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


def _read_streamed_chat_response(response: object) -> str:
    content: list[str] = []
    finish_reason: object = None
    received_terminal = False
    content_bytes = 0
    for raw_line in response:  # type: ignore[union-attr]
        if not isinstance(raw_line, bytes):
            continue
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            received_terminal = True
            break
        try:
            packet = json.loads(data)
            choice = packet["choices"][0]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError):
            continue
        delta = choice.get("delta") or {}
        piece = delta.get("content")
        if isinstance(piece, str) and piece:
            content_bytes += len(piece.encode("utf-8"))
            if content_bytes > MAX_MODEL_RESPONSE_BYTES:
                raise ResumeLlmError("大模型响应超过大小限制，请缩短输入或减少输出后重试。")
            content.append(piece)
        if choice.get("finish_reason") is not None:
            finish_reason = choice["finish_reason"]
            received_terminal = True
    if not received_terminal:
        raise http.client.IncompleteRead(b"" )
    return json.dumps({"choices": [{"message": {"content": "".join(content)}, "finish_reason": finish_reason}]}, ensure_ascii=False)


def complete_json_stream(
    *, system_prompt: str, user_prompt: str, on_comment: Callable[[dict[str, object]], None],
    config_path: Path | None = None, thinking_mode: str | None = None,
    privacy_purpose: str = "resume",
) -> tuple[dict[str, object], int, int]:
    """Read OpenAI-compatible SSE, forwarding only complete comments from its JSON content."""
    llm_config = load_llm_config(config_path)
    _validate_config(llm_config)
    journal = LlmInteractionLog("category_advice")
    endpoint_host, endpoint_path = endpoint_metadata(llm_config.base_url)
    payload = {"model": llm_config.model, "messages": [{"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt}], "temperature": 0.2,
        "response_format": {"type": "json_object"}, "stream": True}
    payload.update(_thinking_parameters(llm_config.base_url, thinking_mode))
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    try:
        assert_model_request_safe(body.decode("utf-8"), purpose=privacy_purpose)
    except PrivacyError as exc:
        raise ResumeLlmError(str(exc)) from None
    req = request.Request(f"{llm_config.base_url}/chat/completions", data=body, headers={
        "Authorization": f"Bearer {llm_config.api_key}", "Content-Type": "application/json",
        "Accept": "text/event-stream"}, method="POST")
    started = time.monotonic()
    try:
        response = request.urlopen(req, timeout=llm_config.timeout_seconds)
    except error.HTTPError as exc:
        journal.record("request", model=llm_config.model, endpoint_host=endpoint_host,
            endpoint_path=endpoint_path, request_bytes=len(body), http_status=exc.code,
            outcome="stream_unsupported" if exc.code in {400, 404, 405, 422} else "error",
            error_type=type(exc).__name__)
        if exc.code in {400, 404, 405, 422}:
            raise ResumeLlmStreamUnsupported("模型服务不支持兼容的流式响应。") from exc
        raise ResumeLlmError(f"大模型请求失败：HTTP {exc.code}") from exc
    except (error.URLError, OSError) as exc:
        raise ResumeLlmError("大模型请求失败，请检查服务地址、网络和模型配置后重试。") from exc
    content = ""
    emitted = 0
    first_ms = 0
    try:
        for raw_line in response:
            line = raw_line.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                packet = json.loads(data)
                delta = packet["choices"][0].get("delta", {})
                piece = delta.get("content", "")
            except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                continue
            if isinstance(piece, str) and piece:
                content += piece
                if len(content.encode("utf-8")) > MAX_MODEL_RESPONSE_BYTES:
                    raise ResumeLlmError("大模型响应超过大小限制，请缩短输入或减少输出后重试。")
                for comment in _complete_comment_objects(content, emitted):
                    on_comment(comment)
                    emitted += 1
                    if not first_ms:
                        first_ms = round((time.monotonic() - started) * 1000)
    except (TimeoutError, OSError) as exc:
        raise ResumeLlmError("模型流式响应中断，请重新分析；已收到的批注未作为完整结果保存。") from exc
    finally:
        response.close()
    elapsed_ms = round((time.monotonic() - started) * 1000)
    result = parse_json_content(content)
    journal.record("response", model=llm_config.model, endpoint_host=endpoint_host,
        endpoint_path=endpoint_path, request_bytes=len(body), response_bytes=len(content.encode("utf-8")),
        finish_reason="stop", elapsed_ms=elapsed_ms, first_comment_ms=first_ms,
        full_request_ms=elapsed_ms, streamed_comment_count=emitted, outcome="json_ok",
        response_key_count=len(result))
    return result, first_ms, elapsed_ms


def _thinking_parameters(base_url: str, thinking_mode: str | None) -> dict[str, object]:
    if thinking_mode is None:
        return {}
    if thinking_mode not in {"thinking", "non_thinking"}:
        raise ResumeLlmError("思考模式无效，请重新选择。")
    host = (urlsplit(base_url).hostname or "").lower()
    if host != "api.deepseek.com" and not host.endswith(".deepseek.com"):
        return {}
    return {"thinking": {"type": "enabled" if thinking_mode == "thinking" else "disabled"}}


def _complete_comment_objects(content: str, skip: int) -> list[dict[str, object]]:
    """Scan only closed top-level objects inside the comments array; never parse partial JSON."""
    key = re.search(r'"comments"\s*:\s*\[', content)
    if not key:
        return []
    pos = key.end()
    found: list[dict[str, object]] = []
    depth = 0
    start = -1
    quoted = escaped = False
    while pos < len(content):
        char = content[pos]
        if quoted:
            if escaped: escaped = False
            elif char == "\\": escaped = True
            elif char == '"': quoted = False
        elif char == '"': quoted = True
        elif char == "{":
            if depth == 0: start = pos
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    item = json.loads(content[start:pos + 1])
                    if isinstance(item, dict): found.append(item)
                except json.JSONDecodeError:
                    pass
                start = -1
        pos += 1
    return found[skip:]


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


def _validate_config(config: LlmConfig) -> None:
    try:
        parsed = urlsplit(config.base_url)
        valid_url = (
            parsed.scheme in {"http", "https"}
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        valid_url = False
    if not valid_url:
        raise ResumeLlmError("大模型服务地址必须是有效的 HTTP(S) 基础地址，且不能包含账号或查询参数。")
    if not config.api_key.strip() or not config.model.strip():
        raise ResumeLlmError("大模型 API Key 和模型标识不能为空。")
    if not 1 <= config.timeout_seconds <= MAX_TIMEOUT_SECONDS:
        raise ResumeLlmError("大模型超时时间必须是 1 到 600 秒之间的整数。")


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
