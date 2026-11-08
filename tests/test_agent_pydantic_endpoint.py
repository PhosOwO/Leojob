from __future__ import annotations

import http.client
import asyncio
import json
import re
import threading
import time
from pathlib import Path
from typing import Any
from http.server import ThreadingHTTPServer

import pytest

from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from jat.agent.pydantic_runtime import AgentEvent, build_applications_agent
from jat.agent import archive_tools, jd_import_tools
from jat.dashboard import server as dashboard_server
from jat.storage import (
    company_uuid_for_key, connect_database, create_job_application_intent, database_session,
    link_job_application, list_applications,
)


@pytest.fixture(autouse=True)
def capture_local_agent_audit(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    monkeypatch.setattr(
        dashboard_server, "append_audit_event",
        lambda record: events.append(dict(record)) or True,
    )
    return events


def _function_model() -> FunctionModel:
    async def stream(messages: list[ModelMessage], _info: Any):
        has_result = any(
            isinstance(part, ToolReturnPart)
            for message in messages
            for part in message.parts
        )
        if has_result:
            yield "找到 1 条投递记录。"
        else:
            yield {
                0: DeltaToolCall(
                    name="applications_search",
                    json_args=json.dumps({"query": "示例公司", "status": "", "limit": 20}),
                    tool_call_id="endpoint-call-1",
                )
            }

    return FunctionModel(stream_function=stream)


def test_v2_endpoint_streams_readonly_query_events_without_model_request(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "test-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "test-model")

    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    link_job_application(database, "test-job", "示例公司", "数据分析师")
    monkeypatch.setattr(
        dashboard_server,
        "build_query_agent",
        lambda _config: build_applications_agent(_function_model()),
    )

    handler = dashboard_server._build_handler(
        database_path=database,
        sessions_path=tmp_path / "sessions",
        captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json",
        llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None,
        opportunities_sheet=None,
        job_catalog_path=tmp_path / "job-catalog.toml",
        job_marks_path=tmp_path / "job-marks.json",
    )
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()
    try:
        connection = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        connection.request("GET", "/api/agent/conversations")
        conversation_response = connection.getresponse()
        conversation = json.loads(conversation_response.read().decode("utf-8"))
        assert conversation_response.status == 200
        conversation_id = conversation["conversation"]["conversation_id"]
        body = json.dumps({"message": "查一下示例公司的投递", "conversation_id": conversation_id}, ensure_ascii=False)
        connection.request("POST", "/api/agent/v2/chat", body=body.encode(), headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        payload = response.read().decode("utf-8")
        connection.request("GET", "/api/agent/conversations")
        saved_response = connection.getresponse()
        saved_conversation = json.loads(saved_response.read().decode("utf-8"))
        assert saved_response.status == 200
        port = http_server.server_port
        connection.request("GET", "/api/agent/conversations", headers={"Host": f"rebinding.example:{port}"})
        rebinding_response = connection.getresponse()
        rebinding_response.read()
        assert rebinding_response.status == 403
        connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        connection.request(
            "POST", "/api/agent/conversations", body=b'{"action":"delete_all"}',
            headers={
                "Host": f"127.0.0.1:{port}",
                "Origin": f"http://attacker.example:{port}",
                "Content-Type": "application/json",
            },
        )
        csrf_response = connection.getresponse()
        csrf_response.read()
        assert csrf_response.status == 403
        connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        connection.request("POST", "/api/agent/v2/cancel", body=json.dumps({
            "task_id": saved_conversation["tasks"][0]["task_id"],
        }).encode(), headers={"Content-Type": "application/json"})
        terminal_cancel = connection.getresponse()
        terminal_cancel.read()
        assert terminal_cancel.status == 409
        connection.request("POST", "/api/agent/conversations", body=json.dumps({
            "action": "delete", "conversation_id": conversation_id,
        }).encode(), headers={"Content-Type": "application/json"})
        delete_response = connection.getresponse()
        delete_response.read()
        assert delete_response.status == 200
        connection.close()
    finally:
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)
        handler.close_agent_resources()


    assert response.status == 200
    events = [
        json.loads(line.removeprefix("data: "))
        for line in payload.splitlines()
        if line.startswith("data: ")
    ]
    assert [event["type"] for event in events[:4]] == [
        "run.started",
        "assistant.delta",
        "tool.started",
        "tool.completed",
    ]
    assert events[1]["text"] == "正在查询本机投递记录…"
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert all(event["conversation_id"] == events[0]["conversation_id"] for event in events)
    assert all(event["run_id"] == events[0]["run_id"] for event in events)
    assert all(event["task_id"] == events[0]["task_id"] for event in events)
    assert events[-2]["type"] == "assistant.message"
    assert events[-2]["text"].startswith("查询到 1 家公司的最新投递记录：")
    assert "示例公司｜数据分析师" in events[-2]["text"]
    assert events[-1]["type"] == "run.completed"
    streamed_answer = "".join(event.get("text", "") for event in events if event["type"] == "assistant.delta")
    assert streamed_answer.endswith(events[-2]["text"])
    assert conversation_id == events[0]["conversation_id"]
    assert [message["role"] for message in saved_conversation["messages"]] == ["user", "assistant"]
    assert saved_conversation["messages"][0]["content"] == "查一下示例公司的投递"
    assert saved_conversation["messages"][1]["content"] == events[-2]["text"]
    assert saved_conversation["tasks"][0]["task_id"] == events[0]["task_id"]
    assert saved_conversation["tasks"][0]["state"] == "succeeded"
    assert saved_conversation["tasks"][0]["tool_steps"][0]["state"] == "completed"
    assert not (database.with_name("agent-conversations") / "tasks" / f"{events[0]['task_id']}.json").exists()


def test_conversation_default_is_new_per_dashboard_process_and_history_remains_selectable(
    tmp_path: Path,
) -> None:
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    legacy_files = [
        database.with_name("agent-sessions.sqlite3"),
        database.with_name("agent-sessions.sqlite3-wal"),
        database.with_name("agent-sessions.sqlite3-shm"),
        database.with_name("agent-sessions.sqlite3-journal"),
    ]
    for legacy_file in legacy_files:
        legacy_file.write_bytes(b"temporary legacy fixture")

    def start_dashboard() -> tuple[ThreadingHTTPServer, threading.Thread, Any]:
        handler = dashboard_server._build_handler(
            database_path=database,
            sessions_path=tmp_path / "sessions",
            captures_dir=tmp_path / "captures",
            jd_categories_path=tmp_path / "categories.json",
            llm_config_path=tmp_path / "llm.toml",
            opportunities_path=None,
            opportunities_sheet=None,
            job_catalog_path=tmp_path / "job-catalog.toml",
            job_marks_path=tmp_path / "job-marks.json",
        )
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread, handler

    def get_json(server: ThreadingHTTPServer, path: str) -> dict[str, Any]:
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        connection.request("GET", path)
        response = connection.getresponse()
        payload = json.loads(response.read().decode("utf-8"))
        connection.close()
        assert response.status == 200
        return payload

    def post_json(server: ThreadingHTTPServer, payload: dict[str, Any]) -> dict[str, Any]:
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        origin = f"http://127.0.0.1:{server.server_port}"
        connection.request("POST", "/api/agent/conversations", body=json.dumps(payload).encode(), headers={
            "Content-Type": "application/json", "Origin": origin,
        })
        response = connection.getresponse()
        result = json.loads(response.read().decode("utf-8"))
        connection.close()
        assert response.status == 200
        return result

    first_server, first_thread, first_handler = start_dashboard()
    try:
        assert all(not legacy_file.exists() for legacy_file in legacy_files)
        assert database.is_file()
        first_default = get_json(first_server, "/api/agent/conversations")
        first_id = first_default["conversation"]["conversation_id"]
        assert first_default["messages"] == []
        assert len(first_default["conversations"]) == 1
        assert get_json(first_server, "/api/agent/conversations")["conversation"]["conversation_id"] == first_id
        second_id = post_json(first_server, {"action": "create"})["conversation"]["conversation_id"]
        selected = get_json(first_server, f"/api/agent/conversations?conversation_id={second_id}")
        assert selected["conversation"]["conversation_id"] == second_id
    finally:
        first_server.shutdown()
        first_server.server_close()
        first_thread.join(timeout=2)
        first_handler.close_agent_resources()

    second_server, second_thread, second_handler = start_dashboard()
    try:
        fresh = get_json(second_server, "/api/agent/conversations")
        fresh_id = fresh["conversation"]["conversation_id"]
        assert fresh_id not in {first_id, second_id}
        assert fresh["messages"] == []
        assert {item["conversation_id"] for item in fresh["conversations"]} == {first_id, second_id, fresh_id}
        restored = get_json(second_server, f"/api/agent/conversations?conversation_id={first_id}")
        assert restored["conversation"]["conversation_id"] == first_id
    finally:
        second_server.shutdown()
        second_server.server_close()
        second_thread.join(timeout=2)
        second_handler.close_agent_resources()


def test_agent_chat_ui_exposes_new_chat_and_history_controls() -> None:
    page = (Path(__file__).resolve().parents[1] / "src/jat/dashboard/static/index.html").read_text(encoding="utf-8")
    assert '<button id="agentChatNew" class="agent-chat-new" type="button" disabled>' in page
    assert '<nav id="agentChatHistoryList" class="agent-chat-history-list"' in page
    assert '<select id="agentChatHistory"' not in page
    assert 'id="agentChatExport"' not in page
    assert 'id="agentChatDeleteAll"' not in page
    assert '对话保存在本机，保留至你删除' not in page

def test_v2_clarification_resumes_same_task_once(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "test-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "test-model")
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    link_job_application(database, "test-job", "示例公司", "数据分析师")

    async def clarify_then_search(messages: list[ModelMessage], _info: Any):
        last_user_text = "\n".join(
            str(part.content) for message in messages for part in message.parts
            if getattr(part, "part_kind", None) == "user-prompt"
        )
        has_result = any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts)
        if has_result:
            yield "已收到查询结果。"
        elif "用户补充" in last_user_text:
            yield {0: DeltaToolCall(name="applications_search", json_args=json.dumps({
                "query": "示例公司", "status": "", "limit": 20,
            }, ensure_ascii=False), tool_call_id="clarified-lookup")}
        else:
            yield "你想查询哪家公司的投递记录？"

    monkeypatch.setattr(
        dashboard_server, "build_query_agent",
        lambda _config: build_applications_agent(FunctionModel(stream_function=clarify_then_search)),
    )
    handler = dashboard_server._build_handler(
        database_path=database, sessions_path=tmp_path / "sessions", captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json", llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None, opportunities_sheet=None, job_catalog_path=tmp_path / "catalog.json",
        job_marks_path=tmp_path / "marks.json",
    )
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()

    def post_chat(body: dict[str, Any]) -> list[dict[str, Any]]:
        connection = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        connection.request("POST", "/api/agent/v2/chat", body=json.dumps(body, ensure_ascii=False).encode(),
                           headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        payload = response.read().decode("utf-8")
        connection.close()
        assert response.status == 200, payload
        return [json.loads(line.removeprefix("data: ")) for line in payload.splitlines() if line.startswith("data: ")]

    try:
        initial_connection = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        initial_connection.request("GET", "/api/agent/conversations")
        initial = json.loads(initial_connection.getresponse().read().decode())
        initial_connection.close()
        conversation_id = initial["conversation"]["conversation_id"]

        question_events = post_chat({"conversation_id": conversation_id, "message": "查一下并总结投递进度"})
        assert [event["type"] for event in question_events[-2:]] == ["question.required", "run.awaiting_input"]
        task_id = question_events[-1]["task_id"]
        question_id = question_events[-2]["question_id"]

        snapshot_connection = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        snapshot_connection.request("GET", f"/api/agent/conversations?conversation_id={conversation_id}")
        snapshot = json.loads(snapshot_connection.getresponse().read().decode())
        snapshot_connection.close()
        waiting_task = next(task for task in snapshot["tasks"] if task["task_id"] == task_id)
        assert waiting_task["state"] == "awaiting_clarification"
        assert waiting_task["pending_question"]["question_id"] == question_id

        result_events = post_chat({
            "conversation_id": conversation_id, "message": "示例公司", "resume_task_id": task_id,
            "question_id": question_id,
        })
        assert result_events[-1]["type"] == "run.completed"
        assert result_events[0]["task_id"] == task_id
        assert result_events[0]["run_id"] != question_events[0]["run_id"]
        assert [event["seq"] for event in result_events] == list(range(1, len(result_events) + 1))

        for _ in range(20):
            replay = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
            replay.request("POST", "/api/agent/v2/chat", body=json.dumps({
                "conversation_id": conversation_id, "message": "示例公司", "resume_task_id": task_id,
                "question_id": question_id,
            }, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"})
            replay_response = replay.getresponse()
            replay_body = replay_response.read()
            replay.close()
            if "已有查询正在运行".encode() not in replay_body:
                break
            time.sleep(0.05)
        assert replay_response.status == 409
        assert "失效".encode() in replay_body

        second_question = post_chat({"conversation_id": conversation_id, "message": "再查一下投递"})
        second_task_id = second_question[-1]["task_id"]
        cancel = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        cancel.request("POST", "/api/agent/v2/cancel", body=json.dumps({"task_id": second_task_id}).encode(),
                       headers={"Content-Type": "application/json"})
        cancel_response = cancel.getresponse()
        cancel_body = json.loads(cancel_response.read().decode())
        cancel.close()
        assert cancel_response.status == 200
        assert cancel_body["state"] == "cancelled"
    finally:
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)
        handler.close_agent_resources()


def test_v2_automatically_compacts_only_when_full_history_exceeds_budget(monkeypatch, tmp_path: Path,
                                                                         capture_local_agent_audit: list[dict[str, Any]]) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "test-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "test-model")
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    monkeypatch.setattr(
        dashboard_server, "build_query_agent",
        lambda _config: build_applications_agent(_function_model()),
    )
    compactions: list[list[ModelMessage]] = []

    def summarize(messages: list[ModelMessage], info: Any) -> ModelResponse:
        compactions.append(messages)
        assert not info.function_tools
        output_tool = info.output_tools[0]
        return ModelResponse(parts=[ToolCallPart(
            tool_name=output_tool.name,
            args={"claims": [{
                "category": "context",
                "text": "较早对话提供了求职背景信息。",
                "source_indexes": [0],
            }]},
            tool_call_id="context-summary-call",
        )])

    monkeypatch.setattr(
        "jat.agent.pydantic_app.build_context_model",
        lambda _config: FunctionModel(function=summarize),
    )
    handler = dashboard_server._build_handler(
        database_path=database,
        sessions_path=tmp_path / "sessions",
        captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json",
        llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None,
        opportunities_sheet=None,
        job_catalog_path=tmp_path / "job-catalog.toml",
        job_marks_path=tmp_path / "job-marks.json",
    )
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()

    def request(method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any] | list[dict[str, Any]] | str]:
        connection = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=20)
        encoded = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        connection.request(method, path, body=encoded,
                           headers={"Content-Type": "application/json"} if encoded is not None else {})
        response = connection.getresponse()
        payload = response.read().decode("utf-8")
        status = response.status
        connection.close()
        if method == "POST":
            if status != 200:
                return status, payload
            return status, [json.loads(line.removeprefix("data: ")) for line in payload.splitlines()
                            if line.startswith("data: ")]
        return status, json.loads(payload)

    def request_action(body: dict[str, Any]) -> tuple[int, dict[str, Any] | str]:
        connection = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=20)
        connection.request("POST", "/api/agent/conversations", body=json.dumps(body).encode(),
                           headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        payload = response.read().decode("utf-8")
        status = response.status
        connection.close()
        try:
            return status, json.loads(payload)
        except json.JSONDecodeError:
            return status, payload

    try:
        status, initial = request("GET", "/api/agent/conversations")
        assert status == 200 and isinstance(initial, dict)
        conversation_id = initial["conversation"]["conversation_id"]
        message = (
            "查一下示例公司的投递记录。\n# 林虚构 - 后端工程师\n电话：13800001234\n"
            "## 工作经历\n虚构科技 平台组后端工程师\n"
            "## 项目经历\n虚构项目：负责求职背景分析与服务改进。\n"
            + "求职背景内容。" * 500
        )
        for index in range(4):
            status, events = request("POST", "/api/agent/v2/chat", {
                "conversation_id": conversation_id, "message": f"第{index + 1}轮：{message}",
            })
            assert status == 200 and isinstance(events, list), events
            assert events[-1]["type"] == "run.completed", events
            assert not compactions
        status, events = request("POST", "/api/agent/v2/chat", {
            "conversation_id": conversation_id, "message": f"第5轮：{message}",
        })
        assert status == 200 and isinstance(events, list), events
        assert events[-1]["type"] == "run.completed"
        assert len(compactions) == 1
        compaction_prompt = "\n".join(
            str(part.content) for msg in compactions[0] for part in msg.parts
            if getattr(part, "part_kind", None) == "user-prompt"
        )
        assert "虚构科技" in compaction_prompt and "虚构项目" in compaction_prompt
        assert "13800001234" not in compaction_prompt

        status, loaded = request("GET", f"/api/agent/conversations?conversation_id={conversation_id}")
        assert status == 200 and isinstance(loaded, dict)
        summary = loaded["context"]["entries"]
        assert summary[0]["text"] == "较早对话提供了求职背景信息。"
        assert summary[0]["source_message_ids"] == [loaded["messages"][0]["message_id"]]
        status, correction = request_action({
            "action": "correct_summary_entry",
            "conversation_id": conversation_id,
            "entry_id": summary[0]["entry_id"],
            "expected_revision": loaded["context"]["revision"],
            "text": "我希望在上海市徐汇区工作；参考岗位链接 https://jobs.example.test/role。",
        })
        assert status == 200, correction
        corrected_revision = correction["context"]["revision"]
        status, rejected = request_action({
            "action": "correct_summary_entry",
            "conversation_id": conversation_id,
            "entry_id": summary[0]["entry_id"],
            "expected_revision": corrected_revision,
            "text": "联系邮箱 user@example.test",
        })
        assert status == 422 and isinstance(rejected, dict)
        assert loaded["messages"][0]["content"].startswith("第1轮：")
        audit_names = [row["event"] for row in capture_local_agent_audit]
        assert audit_names.count("request.accepted") == 5
        assert audit_names.count("context.compacted") == 1
        assert audit_names.count("request.terminal") == 5
        assert audit_names.count("model.configured") == 5
        assert all(not ({"prompt", "result", "content", "base_url", "api_key"} & row.keys())
                   for row in capture_local_agent_audit)
    finally:
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)
        handler.close_agent_resources()


def test_v2_cancel_endpoint_cancels_active_readonly_run(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "test-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "test-model")
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()

    async def wait_stream(_agent, _prompt, _deps, *, run_id, conversation_id, task_id):
        yield AgentEvent("run.started", conversation_id, run_id, 1, task_id=task_id)
        yield AgentEvent("plan.updated", conversation_id, run_id, 2, task_id=task_id, plan_steps=[
            {"step_id": "recommend_jobs", "label": "推荐符合条件的岗位"},
            {"step_id": "read_recommended_job_detail", "label": "读取最匹配岗位的职位详情"},
            {"step_id": "summarize_verified_results", "label": "依据已验证结果整理答复"},
        ])
        yield AgentEvent("task.step", conversation_id, run_id, 3, task_id=task_id,
                         step_id="recommend_jobs", step_state="running")
        await asyncio.sleep(30)

    from jat.agent import pydantic_runtime
    monkeypatch.setattr(dashboard_server, "build_query_agent", lambda _config: object())
    monkeypatch.setattr(pydantic_runtime, "stream_applications_run", wait_stream)
    handler = dashboard_server._build_handler(
        database_path=database, sessions_path=tmp_path / "sessions", captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json", llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None, opportunities_sheet=None, job_catalog_path=tmp_path / "catalog.json",
        job_marks_path=tmp_path / "marks.json",
    )
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()
    conversation_id = ""
    response_data: dict[str, Any] = {}

    def send_chat() -> None:
        connection = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        body = json.dumps({"conversation_id": conversation_id, "message": "查一下投递"}).encode()
        connection.request("POST", "/api/agent/v2/chat", body=body, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        response_data["status"] = response.status
        response_data["body"] = response.read().decode()
        connection.close()

    try:
        connection = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        connection.request("GET", "/api/agent/conversations")
        initial = json.loads(connection.getresponse().read().decode())
        conversation_id = initial["conversation"]["conversation_id"]
        connection.close()

        chat_thread = threading.Thread(target=send_chat, daemon=True)
        chat_thread.start()
        task_id = ""
        for _ in range(100):
            time.sleep(0.02)
            poll = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=5)
            poll.request("GET", f"/api/agent/conversations?conversation_id={conversation_id}")
            snapshot = json.loads(poll.getresponse().read().decode())
            poll.close()
            running = [task for task in snapshot.get("tasks", []) if task["state"] == "running"]
            if running and running[0].get("plan") and running[0]["plan"][0]["state"] == "running":
                task_id = running[0]["task_id"]
                break
        assert task_id

        cancel = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=5)
        cancel.request("POST", "/api/agent/v2/cancel", body=json.dumps({"task_id": task_id}).encode(),
                       headers={"Content-Type": "application/json"})
        cancel_response = cancel.getresponse()
        cancel_payload = json.loads(cancel_response.read().decode())
        cancel.close()
        chat_thread.join(timeout=5)
        assert cancel_response.status == 202 and cancel_payload["ok"] is True
        assert not chat_thread.is_alive()
        assert response_data["status"] == 200
        events = [json.loads(line.removeprefix("data: ")) for line in response_data["body"].splitlines()
                  if line.startswith("data: ")]
        assert events[-1]["type"] == "run.failed" and events[-1]["error_code"] == "cancelled"
        assert [(event.get("step_id"), event.get("step_state")) for event in events if event["type"] == "task.step"] == [
            ("recommend_jobs", "running"),
            ("recommend_jobs", "cancelled"),
            ("read_recommended_job_detail", "skipped"),
            ("summarize_verified_results", "skipped"),
        ]
        poll = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=5)
        poll.request("GET", f"/api/agent/conversations?conversation_id={conversation_id}")
        finished = json.loads(poll.getresponse().read().decode())
        poll.close()
        cancelled_task = next(task for task in finished["tasks"] if task["task_id"] == task_id)
        assert cancelled_task["state"] == "cancelled"
        assert [step["state"] for step in cancelled_task["plan"]] == ["cancelled", "skipped", "skipped"]
    finally:
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)
        handler.close_agent_resources()


@pytest.mark.parametrize("decision, expected_status", [
    ("approved", "需要处理"), ("rejected", "待确认"),
    ("cancelled", "待确认"), ("stale", "待确认"),
])
def test_v2_application_update_requires_bound_approval_before_local_write(
    tmp_path: Path, monkeypatch, decision: str, expected_status: str,
) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "test-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "test-model")
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    intent = create_job_application_intent(database, "test-job", "示例公司", "数据分析师")

    async def update_model(messages: list[ModelMessage], _info: Any):
        has_tool_result = any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts)
        if has_tool_result:
            yield "更新完成。"
        else:
            yield {0: DeltaToolCall(
                name="application_tracking_update",
                json_args=json.dumps({"company": "示例公司", "job_title": "数据分析师", "status": "需要处理"}, ensure_ascii=False),
                tool_call_id="endpoint-update-call",
            )}

    monkeypatch.setattr(
        dashboard_server, "build_query_agent",
        lambda _config: build_applications_agent(FunctionModel(stream_function=update_model)),
    )
    handler = dashboard_server._build_handler(
        database_path=database, sessions_path=tmp_path / "sessions", captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json", llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None, opportunities_sheet=None, job_catalog_path=tmp_path / "catalog.json",
        job_marks_path=tmp_path / "marks.json",
    )
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()
    try:
        initial_connection = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        initial_connection.request("GET", "/api/agent/conversations")
        initial = json.loads(initial_connection.getresponse().read().decode())
        initial_connection.close()
        conversation_id = initial["conversation"]["conversation_id"]

        chat = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        body = json.dumps({"message": "把示例公司数据分析师的投递跟踪改成需要处理", "conversation_id": conversation_id}, ensure_ascii=False)
        chat.request("POST", "/api/agent/v2/chat", body=body.encode(), headers={"Content-Type": "application/json"})
        response = chat.getresponse()
        assert response.status == 200
        approval_event = None
        events = []
        while approval_event is None:
            line = response.readline().decode("utf-8")
            if not line:
                break
            if line.startswith("data: "):
                candidate = json.loads(line[6:])
                events.append(candidate)
                if candidate.get("type") == "approval.requested":
                    approval_event = candidate
        assert approval_event is not None
        assert approval_event["approval_target"] == "示例公司 · 数据分析师"
        assert approval_event["approval_change"] == "投递跟踪状态：待确认 → 需要处理"
        assert "call" not in json.dumps(approval_event).casefold()

        approval_connection = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        if decision == "cancelled":
            approval_connection.request(
                "POST", "/api/agent/v2/cancel",
                body=json.dumps({"task_id": approval_event["task_id"]}).encode(),
                headers={"Content-Type": "application/json"},
            )
            cancelled = approval_connection.getresponse()
            assert cancelled.status == 202
            cancelled.read()
        elif decision == "stale":
            with connect_database(database) as business_connection:
                business_connection.execute(
                    "UPDATE job_application_intents SET company=? WHERE intent_id=?",
                    ("已变更公司", intent["intent_id"]),
                )
            approval_connection.request(
                "POST", "/api/agent/v2/approval",
                body=json.dumps({"approval_id": approval_event["approval_id"], "decision": "approved"}).encode(),
                headers={"Content-Type": "application/json"},
            )
            stale_response = approval_connection.getresponse()
            assert stale_response.status == 409
            stale_response.read()
        else:
            approval_connection.request(
                "POST", "/api/agent/v2/approval",
                body=json.dumps({"approval_id": approval_event["approval_id"], "decision": decision}).encode(),
                headers={"Content-Type": "application/json"},
            )
            approved = approval_connection.getresponse()
            assert approved.status == 200
            approved.read()
            approval_connection.request(
                "POST", "/api/agent/v2/approval",
                body=json.dumps({"approval_id": approval_event["approval_id"], "decision": decision}).encode(),
                headers={"Content-Type": "application/json"},
            )
            repeated = approval_connection.getresponse()
            assert repeated.status == 409
            repeated.read()
        approval_connection.close()

        for line in response:
            decoded = line.decode("utf-8")
            if decoded.startswith("data: "):
                events.append(json.loads(decoded[6:]))
        chat.close()
        assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
        if decision == "approved":
            assert events[-1]["type"] == "run.completed"
            assert "已将 示例公司｜数据分析师 的投递跟踪状态从 待确认 更新为 需要处理。" == events[-2]["text"]
        elif decision == "rejected":
            assert events[-1]["type"] == "run.failed" and events[-1]["error_code"] == "approval_rejected"
        elif decision == "cancelled":
            assert events[-1]["type"] == "run.failed" and events[-1]["error_code"] == "cancelled"
        else:
            assert events[-1]["type"] == "run.failed" and events[-1]["error_code"] == "approval_expired"

        from jat.storage import connect_database as connect_business_db
        with connect_business_db(database) as connection:
            row = connection.execute("SELECT status,detail FROM job_application_intents WHERE intent_id=?", (intent["intent_id"],)).fetchone()
        expected_company = "已变更公司" if decision == "stale" else "示例公司"
        assert tuple(row) == (expected_status, "已打开官网，等待个人投递记录")
        with connect_database(database) as business_connection:
            company = business_connection.execute(
                "SELECT company FROM job_application_intents WHERE intent_id=?", (intent["intent_id"],),
            ).fetchone()[0]
        assert company == expected_company
    finally:
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)
        handler.close_agent_resources()


def test_v2_job_mark_approval_shows_company_scope_and_rechecks_before_write(
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "test-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "test-model")
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    catalog = tmp_path / "catalog.json"
    marks = tmp_path / "marks.json"
    catalog.write_text(json.dumps({"rows": [
        {"id": "job-1", "company": "Example Inc", "job": "Backend", "active": True},
        {"id": "job-2", "company": "Example Incorporated", "job": "Frontend", "active": True},
        {"id": "job-3", "company": "Other Co", "job": "Designer", "active": True},
    ]}), encoding="utf-8")
    marks.write_text("{}", encoding="utf-8")

    async def mark_model(messages: list[ModelMessage], _info: Any):
        has_tool_result = any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts)
        if has_tool_result:
            yield "岗位标记已更新。"
        else:
            yield {0: DeltaToolCall(
                name="job_mark_update", json_args=json.dumps({"job_id": "job-1", "mark": "不投"}),
                tool_call_id="endpoint-mark-call",
            )}

    monkeypatch.setattr(
        dashboard_server, "build_query_agent",
        lambda _config: build_applications_agent(FunctionModel(stream_function=mark_model)),
    )
    handler = dashboard_server._build_handler(
        database_path=database, sessions_path=tmp_path / "sessions", captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json", llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None, opportunities_sheet=None, job_catalog_path=catalog, job_marks_path=marks,
    )
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()
    try:
        initial = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        initial.request("GET", "/api/agent/conversations")
        conversation = json.loads(initial.getresponse().read().decode())
        initial.close()
        conversation_id = conversation["conversation"]["conversation_id"]

        chat = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        chat.request(
            "POST", "/api/agent/v2/chat",
            body=json.dumps({"message": "把 Example 公司岗位都标为不投", "conversation_id": conversation_id}).encode(),
            headers={"Content-Type": "application/json"},
        )
        response = chat.getresponse()
        approval = None
        events = []
        while approval is None:
            line = response.readline().decode("utf-8")
            if not line:
                break
            if line.startswith("data: "):
                candidate = json.loads(line[6:])
                events.append(candidate)
                if candidate.get("type") == "approval.requested":
                    approval = candidate
        assert approval is not None, [(event["type"], event.get("error_code"), event.get("text")) for event in events]
        assert approval["approval_target"] == "Example Inc、Example Incorporated"
        assert "影响当前 2 个在招岗位" in approval["approval_change"]
        assert "后续岗位也会继承" in approval["approval_change"]
        assert "company:example" not in json.dumps(approval)
        assert "job-1" not in json.dumps(approval)

        click = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        click.request(
            "POST", "/api/agent/v2/approval",
            body=json.dumps({"approval_id": approval["approval_id"], "decision": "approved"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        approved = click.getresponse()
        assert approved.status == 200
        approved.read()
        click.request(
            "POST", "/api/agent/v2/approval",
            body=json.dumps({"approval_id": approval["approval_id"], "decision": "approved"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        repeated = click.getresponse()
        assert repeated.status == 409
        repeated.read()
        click.close()

        for line in response:
            decoded = line.decode("utf-8")
            if decoded.startswith("data: "):
                events.append(json.loads(decoded[6:]))
        chat.close()
        assert events[-1]["type"] == "run.completed"
        assert "影响 2 个当前岗位" in events[-2]["text"]
        stored = json.loads(marks.read_text(encoding="utf-8"))
        assert stored["company:example"] == "不投"
    finally:
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)
        handler.close_agent_resources()


def test_v2_jd_import_approval_identifies_current_message_and_saves_after_confirmation(
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "test-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "test-model")
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    with database_session(database) as connection:
        connection.execute(
            """INSERT INTO applications(
                record_uuid,company_key,company,job_title,created_at,updated_at,jd_data
            ) VALUES('record-jd','exampleco','Example Co','Backend','2026-01-01','2026-01-01','{}')"""
        )

    async def jd_model(messages: list[ModelMessage], _info: Any):
        has_tool_result = any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts)
        if has_tool_result:
            await asyncio.sleep(0.25)
            yield "JD 已导入。"
        else:
            prompt = "\n".join(
                str(getattr(part, "content", ""))
                for message in messages for part in message.parts
            )
            match = re.search(r"当前请求的来源 message_id=([0-9a-f-]{36})", prompt)
            assert match is not None
            yield {0: DeltaToolCall(
                name="jd_import",
                json_args=json.dumps({
                    "company": "Example Co", "job_title": "Backend", "source_message_id": match.group(1),
                }),
                tool_call_id="endpoint-jd-call",
            )}

    parser_calls = []
    monkeypatch.setattr(
        jd_import_tools, "complete_json",
        lambda **kwargs: parser_calls.append(kwargs) or {"responsibilities": "Build reliable services"},
    )
    monkeypatch.setattr(
        dashboard_server, "build_query_agent",
        lambda _config: build_applications_agent(FunctionModel(stream_function=jd_model)),
    )
    handler = dashboard_server._build_handler(
        database_path=database, sessions_path=tmp_path / "sessions", captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json", llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None, opportunities_sheet=None, job_catalog_path=tmp_path / "catalog.json",
        job_marks_path=tmp_path / "marks.json",
    )
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()
    try:
        initial = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        initial.request("GET", "/api/agent/conversations")
        conversation = json.loads(initial.getresponse().read().decode())
        initial.close()

        source = "请把下面的 JD 导入到我的投递记录：\n岗位职责：建设可靠服务。"
        chat = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        chat.request(
            "POST", "/api/agent/v2/chat",
            body=json.dumps({"message": source, "conversation_id": conversation["conversation"]["conversation_id"]}).encode(),
            headers={"Content-Type": "application/json"},
        )
        response = chat.getresponse()
        events = []
        approval = None
        while approval is None:
            line = response.readline().decode("utf-8")
            if not line:
                break
            if line.startswith("data: "):
                event = json.loads(line[6:])
                events.append(event)
                if event.get("type") == "approval.requested":
                    approval = event
        assert approval is not None, [(item["type"], item.get("error_code")) for item in events]
        assert approval["approval_target"] == "Example Co · Backend"
        assert "当前用户消息" in approval["approval_change"]
        assert "发送到已配置模型解析并保存" in approval["approval_change"]
        assert "record-jd" not in json.dumps(approval)
        assert "建设可靠服务" not in json.dumps(approval)
        assert parser_calls == []

        click = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        click.request(
            "POST", "/api/agent/v2/approval",
            body=json.dumps({"approval_id": approval["approval_id"], "decision": "approved"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        approved = click.getresponse()
        assert approved.status == 200
        approved.read()
        click.close()
        tool_completed = False
        deadline = time.monotonic() + 10
        while not tool_completed and time.monotonic() < deadline:
            line = response.readline().decode("utf-8")
            if not line:
                break
            if line.startswith("data: "):
                event = json.loads(line[6:])
                events.append(event)
                tool_completed = event.get("type") == "tool.completed" and event.get("tool_name") == "jd_import"
        assert tool_completed, [(item["type"], item.get("tool_name")) for item in events]
        # Drop the streaming connection after the write succeeds but before the final answer arrives.
        chat.close()
        time.sleep(0.4)
        assert len(parser_calls) == 1
        with database_session(database) as connection:
            row = connection.execute(
                "SELECT jd_source,jd_responsibilities FROM applications WHERE record_uuid='record-jd'"
            ).fetchone()
        assert row["jd_source"] == 3
        assert row["jd_responsibilities"] == "Build reliable services"
        recovered = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        recovered.request("GET", f"/api/agent/conversations?conversation_id={conversation['conversation']['conversation_id']}")
        saved = json.loads(recovered.getresponse().read().decode())
        recovered.close()
        assert saved["tasks"][0]["state"] == "succeeded"
        assert any(message["role"] == "assistant" and "已将 Example Co｜Backend 的 JD 保存" in message["content"]
                   for message in saved["messages"])
    finally:
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)
        handler.close_agent_resources()


def test_v2_batch_sync_requires_scope_confirmation_and_persists_safe_status(
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "test-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "test-model")
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    with database_session(database) as connection:
        connection.execute(
            """INSERT INTO applications(
                record_uuid,company_key,company,job_title,created_at,updated_at,jd_data
            ) VALUES('record-sync','exampleco','Example Co','Backend','2026-01-01','2026-01-01','{}')"""
        )
    sync_calls = []

    def fake_sync(**kwargs):
        sync_calls.append(kwargs)
        return type("Summary", (), {
            "rows_updated": 1, "failure_details": [], "database_write_failures": 1,
        })()

    monkeypatch.setattr(dashboard_server, "sync_database", fake_sync)

    async def sync_model(messages: list[ModelMessage], _info: Any):
        has_tool_result = any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts)
        if has_tool_result:
            yield "同步任务已创建。"
        else:
            yield {0: DeltaToolCall(
                name="start_batch_sync", json_args="{}", tool_call_id="endpoint-sync-call",
            )}

    monkeypatch.setattr(
        dashboard_server, "build_query_agent",
        lambda _config: build_applications_agent(FunctionModel(stream_function=sync_model)),
    )
    handler = dashboard_server._build_handler(
        database_path=database, sessions_path=tmp_path / "sessions", captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json", llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None, opportunities_sheet=None, job_catalog_path=tmp_path / "catalog.json",
        job_marks_path=tmp_path / "marks.json",
    )
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()
    try:
        initial = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        initial.request("GET", "/api/agent/conversations")
        conversation = json.loads(initial.getresponse().read().decode())
        initial.close()
        chat = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        chat.request(
            "POST", "/api/agent/v2/chat",
            body=json.dumps({
                "message": "请同步全部投递状态", "conversation_id": conversation["conversation"]["conversation_id"],
            }).encode(),
            headers={"Content-Type": "application/json"},
        )
        response = chat.getresponse()
        events = []
        approval = None
        while approval is None:
            line = response.readline().decode("utf-8")
            if not line:
                break
            if line.startswith("data: "):
                item = json.loads(line[6:])
                events.append(item)
                if item.get("type") == "approval.requested":
                    approval = item
        assert approval is not None, [(item["type"], item.get("error_code")) for item in events]
        assert approval["approval_target"] == "全部未归档投递记录"
        assert "1 家公司" in approval["approval_change"]
        assert "本机 1 条投递记录" in approval["approval_change"]
        assert sync_calls == []

        click = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        click.request(
            "POST", "/api/agent/v2/approval",
            body=json.dumps({"approval_id": approval["approval_id"], "decision": "approved"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        approved = click.getresponse()
        assert approved.status == 200
        approved.read()
        click.close()
        for line in response:
            decoded = line.decode("utf-8")
            if decoded.startswith("data: "):
                events.append(json.loads(decoded[6:]))
        chat.close()
        assert events[-1]["type"] == "run.completed"
        assert "官网同步已启动" in events[-2]["text"]
        assert "完成 1/1" not in events[-2]["text"]
        started_event = next(item for item in events if item["type"] == "tool.completed")
        sync_job_id = started_event["background_job_id"]
        deadline = time.monotonic() + 3
        jobs_root = database.with_name("agent-conversations") / "sync-jobs"
        while time.monotonic() < deadline:
            files = list(jobs_root.glob("*.json"))
            if files and json.loads(files[0].read_text(encoding="utf-8"))["state"] == "succeeded":
                break
            time.sleep(0.02)
        job = json.loads(files[0].read_text(encoding="utf-8"))
        assert job["state"] == "partial_failure"
        assert job["failure_count"] == 1
        assert sync_calls and sync_calls[0]["record_uuid"] is None
        persisted = json.dumps(job)
        assert "Example Co" not in persisted
        assert "record-sync" not in persisted

        status = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        status_path = (
            f"/api/agent/sync-jobs/{sync_job_id}?conversation_id="
            f"{conversation['conversation']['conversation_id']}"
        )
        status.request("GET", status_path)
        status_response = status.getresponse()
        safe_status = json.loads(status_response.read().decode())
        assert status_response.status == 200
        assert safe_status["job"]["state"] == "partial_failure"
        status.request(
            "POST", "/api/agent/sync-jobs/cancel",
            body=json.dumps({
                "job_id": sync_job_id,
                "conversation_id": conversation["conversation"]["conversation_id"],
            }).encode(),
            headers={"Content-Type": "application/json"},
        )
        terminal_cancel = status.getresponse()
        assert terminal_cancel.status == 200
        assert json.loads(terminal_cancel.read().decode())["state"] == "partial_failure"
        status.request(
            "POST", "/api/agent/sync-jobs/cancel",
            body=json.dumps({"job_id": sync_job_id, "conversation_id": "other-conversation"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        foreign_cancel = status.getresponse()
        assert foreign_cancel.status == 404
        foreign_cancel.read()
        status.request("GET", f"/api/agent/sync-jobs/{sync_job_id}?conversation_id=other-conversation")
        cross_conversation = status.getresponse()
        assert cross_conversation.status == 404
        cross_conversation.read()
        status.close()
    finally:
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)
        handler.close_agent_resources()


@pytest.mark.parametrize("change_scope", [False, True])
def test_v2_company_archive_requires_scope_confirmation_and_archives_all_records(
    change_scope: bool,
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "test-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "test-model")
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    company_uuid = company_uuid_for_key(database, "exampleco", "Example Co")
    with database_session(database) as connection:
        for record_id, title in (("archive-one", "Backend"), ("archive-two", "Data Engineer")):
            connection.execute(
                "INSERT INTO applications(record_uuid,company_key,company,job_title,application_status,created_at,updated_at,company_uuid) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (record_id, "exampleco", "Example Co", title, "已投", "2026-01-01", "2026-01-01", company_uuid),
            )

    async def archive_model(messages: list[ModelMessage], _info: Any):
        has_result = any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts)
        if has_result:
            yield "归档完成。"
        else:
            yield {0: DeltaToolCall(
                name="archive_company_applications",
                json_args=json.dumps({"company": "Example Co"}),
                tool_call_id="endpoint-archive-call",
            )}

    monkeypatch.setattr(
        dashboard_server, "build_query_agent",
        lambda _config: build_applications_agent(FunctionModel(stream_function=archive_model)),
    )
    handler = dashboard_server._build_handler(
        database_path=database, sessions_path=tmp_path / "sessions", captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json", llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None, opportunities_sheet=None, job_catalog_path=tmp_path / "catalog.json",
        job_marks_path=tmp_path / "marks.json",
    )
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()
    try:
        initial = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        initial.request("GET", "/api/agent/conversations")
        conversation = json.loads(initial.getresponse().read().decode())
        initial.close()
        conversation_id = conversation["conversation"]["conversation_id"]
        chat = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        chat.request(
            "POST", "/api/agent/v2/chat",
            body=json.dumps({"message": "归档 Example Co 的投递记录", "conversation_id": conversation_id}).encode(),
            headers={"Content-Type": "application/json"},
        )
        response = chat.getresponse()
        events = []
        approval = None
        while approval is None:
            line = response.readline().decode("utf-8")
            if not line:
                break
            if line.startswith("data: "):
                item = json.loads(line[6:])
                events.append(item)
                if item.get("type") == "approval.requested":
                    approval = item
        assert approval is not None, [(event["type"], event.get("error_code")) for event in events]
        assert approval["approval_target"] == "Example Co"
        assert "全部未归档投递记录（2 条）" in approval["approval_change"]
        assert len(list_applications(database)) == 2
        if change_scope:
            with database_session(database) as connection:
                connection.execute(
                    "INSERT INTO applications(record_uuid,company_key,company,job_title,application_status,created_at,updated_at,company_uuid) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    ("archive-three", "exampleco", "Example Co", "Product", "已投", "2026-01-01", "2026-01-01", company_uuid),
                )

        click = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        click.request(
            "POST", "/api/agent/v2/approval",
            body=json.dumps({"approval_id": approval["approval_id"], "decision": "approved"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        approved = click.getresponse()
        assert approved.status == (409 if change_scope else 200)
        approved.read()
        click.close()
        for line in response:
            decoded = line.decode("utf-8")
            if decoded.startswith("data: "):
                events.append(json.loads(decoded[6:]))
        chat.close()
        if change_scope:
            assert events[-1]["type"] == "run.failed"
            assert events[-1]["error_code"] == "approval_expired"
            assert len(list_applications(database)) == 3
        else:
            assert events[-1]["type"] == "run.completed"
            assert "全部未归档投递记录，共 2 条" in events[-2]["text"]
            assert list_applications(database) == []
            with database_session(database) as connection:
                assert connection.execute(
                    "SELECT is_archived FROM companies WHERE company_uuid=?", (company_uuid,),
                ).fetchone()[0] == 1
                assert connection.execute("SELECT COUNT(*) FROM archived_applications").fetchone()[0] == 2
    finally:
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)
        handler.close_agent_resources()


def test_v2_company_archive_cancel_during_commit_reports_unknown_and_does_not_replay(
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setenv("JOB_APPLICATION_LLM_API_KEY", "test-key")
    monkeypatch.setenv("JOB_APPLICATION_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("JOB_APPLICATION_LLM_MODEL", "test-model")
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    company_uuid = company_uuid_for_key(database, "exampleco", "Example Co")
    with database_session(database) as connection:
        connection.execute(
            "INSERT INTO applications(record_uuid,company_key,company,job_title,application_status,created_at,updated_at,company_uuid) "
            "VALUES(?,?,?,?,?,?,?,?)",
            ("cancel-archive-one", "exampleco", "Example Co", "Backend", "已投", "2026-01-01", "2026-01-01", company_uuid),
        )

    execution_started = threading.Event()
    release_execution = threading.Event()
    execution_calls = 0
    original_execute = archive_tools.execute_company_archive

    def delayed_execute(*args, **kwargs):
        nonlocal execution_calls
        execution_calls += 1
        result = original_execute(*args, **kwargs)
        execution_started.set()
        if not release_execution.wait(timeout=10):
            raise TimeoutError("test execution barrier timed out")
        return result

    monkeypatch.setattr(archive_tools, "execute_company_archive", delayed_execute)

    async def archive_model(messages: list[ModelMessage], _info: Any):
        has_result = any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts)
        if has_result:
            yield "归档完成。"
        else:
            yield {0: DeltaToolCall(
                name="archive_company_applications", json_args='{"company":"Example Co"}',
                tool_call_id="cancel-archive-call",
            )}

    monkeypatch.setattr(
        dashboard_server, "build_query_agent",
        lambda _config: build_applications_agent(FunctionModel(stream_function=archive_model)),
    )
    handler = dashboard_server._build_handler(
        database_path=database, sessions_path=tmp_path / "sessions", captures_dir=tmp_path / "captures",
        jd_categories_path=tmp_path / "categories.json", llm_config_path=tmp_path / "llm.toml",
        opportunities_path=None, opportunities_sheet=None, job_catalog_path=tmp_path / "catalog.json",
        job_marks_path=tmp_path / "marks.json",
    )
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()
    try:
        initial = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        initial.request("GET", "/api/agent/conversations")
        conversation = json.loads(initial.getresponse().read().decode())
        initial.close()
        conversation_id = conversation["conversation"]["conversation_id"]
        chat = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        chat.request(
            "POST", "/api/agent/v2/chat",
            body=json.dumps({"message": "归档 Example Co", "conversation_id": conversation_id}).encode(),
            headers={"Content-Type": "application/json"},
        )
        response = chat.getresponse()
        approval = None
        task_id = None
        while approval is None:
            line = response.readline().decode("utf-8")
            if not line:
                break
            if line.startswith("data: "):
                item = json.loads(line[6:])
                if item.get("type") == "run.started":
                    task_id = item.get("task_id")
                if item.get("type") == "approval.requested":
                    approval = item
        assert approval is not None and isinstance(task_id, str)
        click = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        click.request(
            "POST", "/api/agent/v2/approval",
            body=json.dumps({"approval_id": approval["approval_id"], "decision": "approved"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        approved = click.getresponse()
        assert approved.status == 200
        approved.read()
        assert execution_started.wait(timeout=5)
        click.request(
            "POST", "/api/agent/v2/cancel", body=json.dumps({"task_id": task_id}).encode(),
            headers={"Content-Type": "application/json"},
        )
        cancelled = click.getresponse()
        assert cancelled.status == 202
        cancelled.read()
        release_execution.set()
        events = []
        for line in response:
            decoded = line.decode("utf-8")
            if decoded.startswith("data: "):
                events.append(json.loads(decoded[6:]))
        click.close()
        assert events[-1]["type"] == "run.failed"
        assert events[-1]["error_code"] in {"outcome_unknown", "partial_effects"}
        for _ in range(100):
            if not list_applications(database):
                break
            time.sleep(0.02)
        assert list_applications(database) == []
        snapshot = http.client.HTTPConnection("127.0.0.1", http_server.server_port, timeout=10)
        snapshot.request("GET", f"/api/agent/conversations?conversation_id={conversation_id}")
        state = json.loads(snapshot.getresponse().read().decode())
        snapshot.close()
        task = next(item for item in state["tasks"] if item["task_id"] == task_id)
        assert task["state"] == "cancelled"
        assert task["outcome_unknown"] or task["partial_effects_possible"]
        assert execution_calls == 1
        assert len(list_applications(database)) == 0
    finally:
        release_execution.set()
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)
        handler.close_agent_resources()
