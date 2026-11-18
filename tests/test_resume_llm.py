from __future__ import annotations

import json
from pathlib import Path
from urllib.request import Request

import pytest

from jat.resume.llm import (
    MAX_MODEL_RESPONSE_BYTES, LlmConfig, ResumeLlmError, complete_json,
    load_llm_config, parse_json_content, _complete_comment_objects,
)


def test_load_llm_config_reads_toml_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("JOB_APPLICATION_LLM_API_KEY", raising=False)
    monkeypatch.delenv("JOB_APPLICATION_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("JOB_APPLICATION_LLM_MODEL", raising=False)
    monkeypatch.delenv("JOB_APPLICATION_LLM_TIMEOUT_SECONDS", raising=False)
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
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "env-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "env-model")

    config = load_llm_config(config_path)

    assert config.api_key == "env-key"
    assert config.model == "env-model"
    assert config.base_url == "https://llm.example/v1"


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ('{"ok": true}', {"ok": True}),
        ('```json\n{"ok": true}\n```', {"ok": True}),
        ('下面是 JSON：\n{"ok": true, "text": "括号 { 在字符串里 }"}\n请查收。', {"ok": True, "text": "括号 { 在字符串里 }"}),
    ],
)
def test_parse_json_content_accepts_common_llm_wrappers(content: str, expected: dict[str, object]) -> None:
    assert parse_json_content(content) == expected


def test_parse_json_content_rejects_missing_json_object() -> None:
    with pytest.raises(ResumeLlmError, match="不是合法 JSON"):
        parse_json_content("我无法生成。")


def test_stream_scanner_emits_only_closed_comment_objects() -> None:
    partial = '{"comments":[{"title":"完整","reason":"包含 } 符号"},{"title":"未完成"'
    assert _complete_comment_objects(partial, 0) == [{"title": "完整", "reason": "包含 } 符号"}]
    completed = partial + "}]}"
    assert _complete_comment_objects(completed, 1) == [{"title": "未完成"}]


def test_complete_json_retries_once_after_invalid_model_json(monkeypatch) -> None:
    outputs = iter([
        {"choices": [{"message": {"content": '{"ok": true,'}, "finish_reason": "stop"}]},
        {"choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}]},
    ])
    requests: list[dict[str, object]] = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, size: int = -1) -> bytes:
            return json.dumps(next(outputs)).encode("utf-8")[:size]

    def fake_urlopen(req: Request, timeout: int):
        requests.append(json.loads(req.data.decode("utf-8")))
        return FakeResponse()

    monkeypatch.setattr("jat.resume.llm.request.urlopen", fake_urlopen)
    result = complete_json(
        system_prompt="Return JSON.",
        user_prompt="Analyze data.",
        config=LlmConfig("https://llm.example/v1", "test-key", "test-model", 10),
    )

    assert result == {"ok": True}
    assert len(requests) == 2
    assert requests[0]["response_format"] == {"type": "json_object"}
    assert len(requests[1]["messages"]) == 3


def test_complete_json_can_collect_streamed_json_response(monkeypatch) -> None:
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def __iter__(self):
            yield b'data: {"choices":[{"delta":{"content":"{\\"ok\\":"},"finish_reason":null}]}\n'
            yield b'data: {"choices":[{"delta":{"content":"true}"},"finish_reason":"stop"}]}\n'
            yield b"data: [DONE]\n"

    requests: list[dict[str, object]] = []

    def fake_urlopen(req: Request, timeout: int):
        requests.append(json.loads(req.data.decode("utf-8")))
        return FakeResponse()

    monkeypatch.setattr("jat.resume.llm.request.urlopen", fake_urlopen)
    result = complete_json(
        system_prompt="Return JSON.", user_prompt="Analyze data.", stream_response=True,
        thinking_mode="non_thinking",
        config=LlmConfig("https://api.deepseek.com/v1", "test-key", "test-model", 10),
    )

    assert result == {"ok": True}
    assert requests[0]["stream"] is True
    assert requests[0]["thinking"] == {"type": "disabled"}


def test_complete_json_reports_repeated_invalid_json(monkeypatch) -> None:
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, size: int = -1) -> bytes:
            body = {"choices": [{"message": {"content": "not JSON"}, "finish_reason": "stop"}]}
            return json.dumps(body).encode("utf-8")[:size]

    monkeypatch.setattr("jat.resume.llm.request.urlopen", lambda *_args, **_kwargs: FakeResponse())
    with pytest.raises(ResumeLlmError, match="连续两次未返回合法 JSON"):
        complete_json(
            system_prompt="Return JSON.",
            user_prompt="Analyze data.",
            config=LlmConfig("https://llm.example/v1", "test-key", "test-model", 10),
        )


@pytest.mark.parametrize(
    "config",
    [
        LlmConfig("file:///tmp/model", "key", "model", 10),
        LlmConfig("https://user:pass@llm.example/v1", "key", "model", 10),
        LlmConfig("https://llm.example/v1?token=secret", "key", "model", 10),
        LlmConfig("https://llm.example/v1", "key", "model", 0),
        LlmConfig("https://llm.example/v1", "key", "model", 601),
    ],
)
def test_complete_json_rejects_invalid_config_before_network(config: LlmConfig, monkeypatch) -> None:
    monkeypatch.setattr("jat.resume.llm.request.urlopen", lambda *_args, **_kwargs: pytest.fail("network must not be called"))
    with pytest.raises(ResumeLlmError):
        complete_json(system_prompt="s", user_prompt="u", config=config)


def test_complete_json_hides_transport_exception_details(monkeypatch) -> None:
    def fail(*_args, **_kwargs):
        raise OSError("https://llm.example/?token=private")

    monkeypatch.setattr("jat.resume.llm.request.urlopen", fail)
    with pytest.raises(ResumeLlmError) as raised:
        complete_json(
            system_prompt="s", user_prompt="u",
            config=LlmConfig("https://llm.example/v1", "key", "model", 10),
        )
    assert "private" not in str(raised.value)


def test_complete_json_rejects_oversized_response(monkeypatch) -> None:
    class LargeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, size: int = -1) -> bytes:
            return b"x" * size

    monkeypatch.setattr("jat.resume.llm.request.urlopen", lambda *_args, **_kwargs: LargeResponse())
    with pytest.raises(ResumeLlmError, match="超过大小限制"):
        complete_json(
            system_prompt="s", user_prompt="u",
            config=LlmConfig("https://llm.example/v1", "key", "model", 10),
        )
    assert MAX_MODEL_RESPONSE_BYTES == 16 * 1024 * 1024


