from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.models import ModelRequestParameters

from jat.agent.pydantic_runtime import (
    ApplicationSearchDeps,
    PrivacyCheckedModel,
    _is_capabilities_question,
    _requests_application_history,
    _requests_recommendation_then_details,
    build_applications_agent,
    stream_applications_run,
)
from jat.agent import sync_tools
from jat.privacy import assert_model_request_safe
from jat.privacy import PrivacyError
from jat.storage import connect_database


def _messages_have_tool_return(messages: list[ModelMessage]) -> bool:
    return any(
        isinstance(part, ToolReturnPart)
        for message in messages
        for part in message.parts
    )


def _function_model(*, final_text: str = "找到 1 条投递记录。") -> FunctionModel:
    async def stream(
        messages: list[ModelMessage], _info: Any
    ):
        if _messages_have_tool_return(messages):
            yield final_text
        else:
            yield {
                0: DeltaToolCall(
                    name="applications_search",
                    json_args=json.dumps({"query": "示例公司", "status": "", "limit": 20}),
                    tool_call_id="lookup-1",
                )
            }

    return FunctionModel(stream_function=stream)


def _update_model(*, args: dict[str, Any] | list[dict[str, Any]]) -> FunctionModel:
    async def stream(messages: list[ModelMessage], _info: Any):
        if _messages_have_tool_return(messages):
            yield "工具结果收到。"
            return
        calls = args if isinstance(args, list) else [args]
        yield {
            index: DeltaToolCall(
                name="application_tracking_update",
                json_args=json.dumps(item),
                tool_call_id=f"update-{index + 1}",
            )
            for index, item in enumerate(calls)
        }

    return FunctionModel(stream_function=stream)


def _update_result(args: dict[str, str]) -> dict[str, str]:
    return {
        "company": args["company"],
        "job_title": args["job_title"],
        "previous_status": "待确认",
        "status": args["status"],
    }


def _safe_result() -> dict[str, Any]:
    return {
        "total": 1,
        "status_summary": {"已投递": 1},
        "records": [{"company": "示例公司", "job_title": "数据分析师", "application_status": "已投递"}],
    }


def test_stream_separates_tool_events_and_final_answer_without_private_payloads(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    calls: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    def execute(name: str, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        calls.append((name, args, context))
        return _safe_result()

    deps = ApplicationSearchDeps(
        database_path=Path("applications.sqlite3"),
        tool_context={"database": "untrusted.sqlite3", "aliases": []},
        tool_executor=execute,
    )
    agent = build_applications_agent(_function_model())

    events = asyncio.run(
        _collect(agent, "查一下示例公司的投递", deps, "run_123")
    )

    assert [event.type for event in events[:3]] == ["run.started", "tool.started", "tool.completed"]
    assert all(event.conversation_id == "run_123" and event.run_id == "run_123" for event in events)
    assert [event.seq for event in events] == list(range(1, len(events) + 1))
    assert [event.as_dict()["event_id"] for event in events] == [f"run_123:{i}" for i in range(1, len(events) + 1)]
    assert len(events[2].tool_call_id or "") == 16
    assert events[2].tool_call_id != "lookup-1"
    assert events[-2].type == "assistant.message"
    assert events[-2].text.startswith("小狸查到了 **1 条投递记录**～🦊")
    assert "**示例公司**的数据分析师" in events[-2].text
    assert "".join(event.text or "" for event in events if event.type == "assistant.delta").endswith(events[-2].text)
    assert len(calls) == 1
    assert calls[0][0] == "applications_search"
    assert calls[0][2]["database"] == "applications.sqlite3"
    serialized_tool_events = json.dumps(
        [event.as_dict() for event in events if event.type in {"tool.started", "tool.completed"}],
        ensure_ascii=False,
    )
    assert "示例公司" not in serialized_tool_events
    assert "数据分析师" not in serialized_tool_events
    assert "query" not in serialized_tool_events


def test_multistep_summary_request_emits_fixed_plan_and_verified_step_progress(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    deps = ApplicationSearchDeps(Path("applications.sqlite3"), tool_executor=lambda *_args: _safe_result())
    events = asyncio.run(_collect(
        build_applications_agent(_function_model()), "查一下并总结投递进度", deps, "run_plan",
    ))
    plan = next(event for event in events if event.type == "plan.updated")
    assert [step["step_id"] for step in plan.plan_steps or []] == [
        "search_applications", "summarize_verified_records",
    ]
    progress = [(event.step_id, event.step_state) for event in events if event.type == "task.step"]
    assert progress == [
        ("search_applications", "running"),
        ("search_applications", "completed"),
        ("summarize_verified_records", "running"),
        ("summarize_verified_records", "completed"),
    ]
    assert events[-1].type == "run.completed"


def test_personal_data_in_user_prompt_is_blocked_before_model_or_tool(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    calls = 0

    def execute(_name: str, _args: dict[str, Any], _context: dict[str, Any]) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return _safe_result()

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), tool_executor=execute)
    agent = build_applications_agent(_function_model())

    events = asyncio.run(
        _collect(agent, "我的手机号是 13800138000，查投递", deps, "run_124")
    )

    assert [(event.type, event.error_code) for event in events] == [
        ("run.started", None),
        ("run.failed", "privacy_blocked"),
    ]
    assert calls == 0


def test_provider_boundary_checks_the_serialized_request_messages() -> None:
    model = PrivacyCheckedModel(_function_model(), assert_model_request_safe)
    request = ModelRequest(parts=[UserPromptPart(content="联系号码 13800138000")])

    try:
        model._check_request([request], ModelRequestParameters())
    except PrivacyError as exc:
        assert "phone" in exc.categories
    else:
        raise AssertionError("unsafe provider request was not blocked")


def test_multiple_readonly_search_calls_are_bounded_and_delivered_independently(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)

    async def two_queries(messages: list[ModelMessage], _info: Any):
        if _messages_have_tool_return(messages):
            yield "完成"
        else:
            yield {
                0: DeltaToolCall(
                    name="applications_search",
                    json_args=json.dumps({"query": "甲公司", "status": "", "limit": 20}),
                    tool_call_id="lookup-1",
                ),
                1: DeltaToolCall(
                    name="applications_search",
                    json_args=json.dumps({"query": "乙公司", "status": "", "limit": 20}),
                    tool_call_id="lookup-2",
                ),
            }

    execute_calls = 0

    def execute(*_args):
        nonlocal execute_calls
        execute_calls += 1
        return _safe_result()

    deps = ApplicationSearchDeps(
        Path("applications.sqlite3"), tool_executor=execute, privacy_checker=lambda _text: None,
    )
    agent = build_applications_agent(FunctionModel(stream_function=two_queries))
    events = asyncio.run(_collect(agent, "查询投递", deps, "run_multi"))

    assert events[-1].type == "run.completed"
    assert len([event for event in events if event.type == "tool.completed"]) == 2
    assert len([event for event in events if event.type == "assistant.message"]) == 1
    assert execute_calls == 2


def test_empty_search_result_is_not_reported_alongside_later_matches(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)

    async def refined_search(messages: list[ModelMessage], _info: Any):
        returns = [part for message in messages for part in message.parts if isinstance(part, ToolReturnPart)]
        if not returns:
            yield {0: DeltaToolCall(
                    name="jobs_search",
                    json_args=json.dumps({"query": "腾讯", "industry": "", "location": "", "limit": 20}),
                    tool_call_id="search-empty",
                )}
        elif len(returns) == 1:
            yield {0: DeltaToolCall(
                    name="jobs_search",
                    json_args=json.dumps({"query": "腾讯音乐", "industry": "", "location": "", "limit": 20}),
                    tool_call_id="search-matches",
                )}
        else:
            yield "完成"

    calls = 0

    def execute(_name: str, _args: dict[str, Any], _context: dict[str, Any]) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"total": 0, "jobs": []}
        return {"total": 1, "jobs": [{
            "id": "job-1", "company": "腾讯音乐", "job": "工程师",
        }]}

    deps = ApplicationSearchDeps(
        Path("applications.sqlite3"), tool_executor=execute, privacy_checker=lambda _text: None,
    )
    agent = build_applications_agent(FunctionModel(stream_function=refined_search))
    events = asyncio.run(_collect(agent, "查看腾讯的 JD", deps, "run_refined_search"))

    answer = next(event.text for event in events if event.type == "assistant.message")
    assert "小狸找到 **1 个岗位**啦～🦊" in answer
    assert "没有找到符合条件的岗位" not in answer
    assert calls == 2


def test_capabilities_question_gets_application_answer_without_model_or_tool(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    calls = 0

    async def unexpected_model_call(_messages: list[ModelMessage], _info: Any):
        nonlocal calls
        calls += 1
        yield "不应调用模型"

    deps = ApplicationSearchDeps(
        Path("applications.sqlite3"),
        current_user_request="你可以做什么？",
        tool_executor=lambda *_args: pytest.fail("capabilities must not query business data"),
        privacy_checker=lambda _text: None,
    )
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=unexpected_model_call)),
        "你可以做什么？", deps, "run_capabilities",
    ))

    assert events[-1].type == "run.completed"
    assert events[-2].type == "assistant.message"
    assert "查询每家公司的最新投递进度" in events[-2].text
    assert calls == 0


def test_application_history_and_capability_intents_are_explicit() -> None:
    assert _requests_application_history("查看腾讯的历史投递")
    assert _requests_application_history("查询我之前的投递")
    assert not _requests_application_history("查一下我的投递进度")
    assert not _requests_application_history("打开历史聊天记录")
    assert _is_capabilities_question("你可以做什么？")
    assert _is_capabilities_question("小狸可以做什么")
    assert not _is_capabilities_question("你可以做什么修改")


def test_job_and_diagnostics_read_tools_use_typed_results_and_fixed_paths(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    outputs: dict[str, dict[str, Any]] = {
        "jobs_search": {"total": 1, "jobs": [{"id": "job-1", "company": "示例公司", "job": "工程师"}]},
        "jobs_recommend": {"total": 1, "jobs": [{"id": "job-1", "company": "示例公司", "job": "工程师"}]},
        "job_detail": {"job": {"id": "job-1", "company": "示例公司", "job": "工程师", "description": "负责系统开发"}},
        "diagnostics_summary": {"since": "7d", "files_read": 2, "features": {
            "sync": {"operations": 1, "normal_return": 1, "exception_end": 0,
                     "business_outcomes": {"success": 1}, "stages": {}, "issue_batches": []},
        }},
    }
    args_by_name = {
        "jobs_search": {"query": "工程", "industry": "", "location": "", "limit": 20},
        "jobs_recommend": {"query": "工程", "industry": "", "location": "", "limit": 20},
        "job_detail": {"job_id": "job-1"},
        "diagnostics_summary": {"since": "7d"},
    }
    observed: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    for tool_name, tool_args in args_by_name.items():
        async def call_tool(messages: list[ModelMessage], _info: Any, *, name=tool_name, args=tool_args):
            if _messages_have_tool_return(messages):
                yield "已读取"
            else:
                yield {0: DeltaToolCall(name=name, json_args=json.dumps(args), tool_call_id=f"call-{name}")}

        def execute(name: str, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
            observed.append((name, args, context))
            return outputs[name]

        deps = ApplicationSearchDeps(
            Path("business.sqlite3"), job_catalog_path=Path("jobs.json"), job_marks_path=Path("marks.json"),
            diagnostics_path=Path("diagnostics"), tool_executor=execute, privacy_checker=lambda _text: None,
        )
        events = asyncio.run(_collect(
            build_applications_agent(FunctionModel(stream_function=call_tool)), "查求职信息", deps, f"run_{tool_name}"
        ))
        assert events[-1].type == "run.completed"
        assert events[-2].type == "assistant.message"

    assert [row[0] for row in observed] == list(args_by_name)
    context = observed[0][2]
    assert context["database"] == "business.sqlite3"
    assert context["job_catalog"] == "jobs.json"
    assert context["job_marks"] == "marks.json"
    assert context["diagnostics"] == "diagnostics"


def test_resume_analysis_uses_only_server_bound_sources_and_explicit_request(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    generated: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "jat.agent.resume_tools.resume_analysis",
        lambda args, **kwargs: generated.append({"args": args, **kwargs}) or {
            "review_summary": "突出与岗位相关的成果。",
            "delivery_decision": {"decision": "recommend_apply", "label": "推荐投递", "reason": "经历匹配。"},
            "resume_version": {"suggested_name": "产品经理简历", "positioning": "聚焦增长产品。", "reason": "岗位相关。"},
            "comments": [],
        },
    )

    async def stream(messages: list[ModelMessage], _info: Any):
        if _messages_have_tool_return(messages):
            yield "简历分析已完成。"
        else:
            yield {0: DeltaToolCall(
                name="resume_analysis",
                json_args=json.dumps({"category_id": "product", "source_message_ids": ["user-1"]}),
                tool_call_id="resume-call-1",
            )}

    deps = ApplicationSearchDeps(
        Path("business.sqlite3"), resume_sources={"user-1": "当前会话用户简历内容"},
        resume_analysis_allowed=True, resume_categories_path=Path("categories.json"),
        resume_llm_config_path=Path("llm.toml"), privacy_checker=lambda _text: None,
    )
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=stream)), "请分析简历", deps, "run_resume"
    ))

    assert events[-1].type == "run.completed"
    assert generated[0]["args"].source_message_ids == ["user-1"]
    assert generated[0]["sources"] == {"user-1": "当前会话用户简历内容"}
    assert "business.sqlite3" == str(generated[0]["database_path"])
    assert any(event.type == "assistant.message" and "简历分析完成" in (event.text or "") for event in events)


def test_resume_analysis_without_server_intent_only_requests_clarification(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setattr(
        "jat.agent.resume_tools.resume_analysis",
        lambda *_args, **_kwargs: pytest.fail("resume provider must not be called"),
    )

    async def stream(messages: list[ModelMessage], _info: Any):
        if _messages_have_tool_return(messages):
            yield "需要确认。"
        else:
            yield {0: DeltaToolCall(
                name="resume_analysis",
                json_args=json.dumps({"category_id": "product", "source_message_ids": ["user-1"]}),
                tool_call_id="resume-call-2",
            )}

    deps = ApplicationSearchDeps(
        Path("business.sqlite3"), resume_sources={"user-1": "简历内容"},
        resume_analysis_allowed=False, privacy_checker=lambda _text: None,
    )
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=stream)), "这是我的简历", deps, "run_resume_gate"
    ))

    assert events[-1].type == "run.awaiting_input", [(event.type, event.error_code) for event in events]
    assert events[-2].type == "question.required"
    assert "请分析简历" in (events[-2].text or "")


def test_readonly_busy_failure_retries_within_three_retry_budget(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    execute_calls = 0

    def execute(*_args):
        nonlocal execute_calls
        execute_calls += 1
        if execute_calls == 1:
            raise sqlite3.OperationalError("database is locked")
        return _safe_result()

    observed_retries: list[tuple[str, int]] = []
    deps = ApplicationSearchDeps(
        Path("applications.sqlite3"), tool_executor=execute,
        retry_observer=lambda category, attempt: observed_retries.append((category, attempt)),
    )
    events = asyncio.run(_collect(build_applications_agent(_function_model()), "查一下投递", deps, "run_retry"))

    assert events[-1].type == "run.completed"
    assert execute_calls == 2
    assert deps.retry_count == 1
    assert deps.retry_budget.retries_used == 1
    assert observed_retries == [("tool", 1)]


def test_readonly_busy_failure_is_not_retried_after_budget_is_exhausted(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    execute_calls = 0

    def execute(*_args):
        nonlocal execute_calls
        execute_calls += 1
        raise sqlite3.OperationalError("database is locked")

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), tool_executor=execute)
    events = asyncio.run(_collect(build_applications_agent(_function_model()), "查一下投递", deps, "run_retry_fail"))

    assert events[-1].type == "run.failed"
    assert events[-1].error_code == "tool_error"
    assert execute_calls == 4
    assert deps.retry_count == 3
    assert not any(event.type in {"assistant.message", "run.completed"} for event in events)


def test_personal_data_in_tool_result_is_not_forwarded_or_reported_as_success(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)

    def execute(_name: str, _args: dict[str, Any], _context: dict[str, Any]) -> dict[str, Any]:
        return {
            **_safe_result(),
            "records": [{"company": "电话 13800138000"}],
        }

    deps = ApplicationSearchDeps(
        Path("applications.sqlite3"),
        tool_executor=execute,
        privacy_checker=lambda content: assert_model_request_safe(content),
    )
    agent = build_applications_agent(_function_model())

    events = asyncio.run(_collect(agent, "查投递", deps, "run_125"))

    assert events[-1].type == "run.failed"
    assert events[-1].error_code == "privacy_blocked"
    assert not any(event.type in {"tool.completed", "assistant.message", "run.completed"} for event in events)
    assert not any("13800138000" in str(event.as_dict()) for event in events)


def test_nonempty_model_answer_without_business_result_is_not_delivered(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)

    async def answer_without_tool(_messages: list[ModelMessage], _info: Any):
        yield "我认为你有一条记录。"

    deps = ApplicationSearchDeps(
        Path("applications.sqlite3"),
        tool_executor=lambda *_args: _safe_result(),
    )
    agent = build_applications_agent(FunctionModel(stream_function=answer_without_tool))

    events = asyncio.run(_collect(agent, "查一下投递", deps, "run_126"))

    assert events[-1].type == "run.failed"
    assert events[-1].error_code == "result_without_tool_evidence"
    assert not any(event.type == "assistant.message" for event in events)


def test_model_question_without_tool_call_enters_clarification_wait(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)

    async def ask(_messages: list[ModelMessage], _info: Any):
        yield "你想查询哪家公司的投递记录？"

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), tool_executor=lambda *_args: _safe_result())
    events = asyncio.run(_collect(build_applications_agent(FunctionModel(stream_function=ask)), "查询公司投递", deps, "run_question"))

    assert [event.type for event in events] == ["run.started", "question.required", "run.awaiting_input"]
    question = events[-2]
    assert question.text == "你想查询哪家公司的投递记录？"
    assert question.question_id
    assert not deps.successful_results


def _recommend_detail_prompt() -> str:
    return "推荐一个上海的 Java 后端岗位，再读取最匹配岗位的 JD 详情并说明依据。"


def _recommend_detail_result(
    tool_name: str, *, include_invalid_first: bool = False, wrong_detail_result: bool = False,
    empty_recommendation: bool = False,
) -> dict[str, Any]:
    if tool_name == "jobs_recommend":
        if empty_recommendation:
            return {"total": 0, "jobs": []}
        jobs = [{
            "id": "", "company": "无效样例", "job": "无效岗位", "industry": "软件", "location": "上海",
        }] if include_invalid_first else []
        jobs.append({
            "id": "job-first", "company": "示例科技", "job": "Java 后端工程师",
            "industry": "软件", "location": "上海",
        })
        return {"total": len(jobs), "jobs": jobs}
    if tool_name == "jobs_search":
        return {"total": 1, "jobs": [{
            "id": "job-first",
            "company": "示例科技", "job": "Java 后端工程师",
            "industry": "软件", "location": "上海",
        }]}
    if tool_name == "job_detail":
        return {"job": {
            "id": "wrong-detail-result" if wrong_detail_result else "job-first",
            "company": "示例科技", "job": "Java 后端工程师",
            "industry": "软件", "location": "上海", "description": "负责服务端接口开发",
        }}
    raise AssertionError(tool_name)


def _recommend_detail_model(mode: str) -> FunctionModel:
    async def stream(messages: list[ModelMessage], _info: Any):
        returns = [part for message in messages for part in message.parts if isinstance(part, ToolReturnPart)]
        if not returns:
            yield {0: DeltaToolCall(
                name="jobs_recommend",
                json_args=json.dumps({"query": "Java 后端", "industry": "", "location": "上海", "limit": 20}),
                tool_call_id="recommend-first",
            )}
            return
        if len(returns) == 1:
            if mode == "wrong_order":
                name, args = "jobs_search", {"query": "Java 后端", "industry": "", "location": "上海", "limit": 20}
            elif mode == "duplicate_recommendation":
                name, args = "jobs_recommend", {"query": "Java 后端", "industry": "", "location": "上海", "limit": 20}
            elif mode == "wrong_detail_id":
                name, args = "job_detail", {"job_id": "not-the-recommended-id"}
            else:
                recommendation = returns[0].content
                if isinstance(recommendation, str):
                    recommendation = json.loads(recommendation)
                if not recommendation["jobs"]:
                    yield "没有找到符合条件的岗位。"
                    return
                recommended_id = next(job["id"] for job in recommendation["jobs"] if job.get("id", "").strip())
                name, args = "job_detail", {"job_id": recommended_id}
            yield {0: DeltaToolCall(name=name, json_args=json.dumps(args), tool_call_id="planned-next-read")}
            return
        yield "已依据推荐结果读取岗位详情。"

    return FunctionModel(stream_function=stream)


def test_explicit_recommend_then_detail_plan_uses_verified_id_and_visible_order(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    calls: list[tuple[str, dict[str, Any]]] = []

    def execute(name: str, args: dict[str, Any], _context: dict[str, Any]) -> dict[str, Any]:
        calls.append((name, args))
        return _recommend_detail_result(name)

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), tool_executor=execute)
    events = asyncio.run(_collect(
        build_applications_agent(_recommend_detail_model("correct")), _recommend_detail_prompt(), deps, "run_rec_detail",
    ))
    plan = next(event for event in events if event.type == "plan.updated")
    assert [step["step_id"] for step in plan.plan_steps or []] == [
        "recommend_jobs", "read_recommended_job_detail", "summarize_verified_results",
    ]
    assert calls == [
        ("jobs_recommend", {"query": "Java 后端", "industry": "", "location": "上海", "limit": 20}),
        ("job_detail", {"job_id": "job-first"}),
    ]
    actual_steps = [(event.step_id, event.step_state) for event in events if event.type == "task.step"]
    assert actual_steps == [
        ("recommend_jobs", "running"),
        ("recommend_jobs", "completed"),
        ("read_recommended_job_detail", "running"),
        ("read_recommended_job_detail", "completed"),
        ("summarize_verified_results", "running"),
        ("summarize_verified_results", "completed"),
    ], actual_steps
    assert events[-1].type == "run.completed"
    assert "负责服务端接口开发" in events[-2].text


def test_readonly_plan_detection_uses_only_current_request_not_history(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)

    async def answer(_messages: list[ModelMessage], _info: Any):
        yield "好的。"

    deps = ApplicationSearchDeps(
        Path("applications.sqlite3"), current_user_request="好的，谢谢。",
    )
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=answer)),
        "历史用户：推荐岗位并读取匹配岗位 JD。\n当前用户：好的，谢谢。",
        deps, "run_plan_current_only",
    ))
    assert not any(event.type == "plan.updated" for event in events)


def test_recommend_detail_uses_first_nonempty_valid_job_id(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    calls: list[tuple[str, dict[str, Any]]] = []

    def execute(name: str, args: dict[str, Any], _context: dict[str, Any]) -> dict[str, Any]:
        calls.append((name, args))
        return _recommend_detail_result(name, include_invalid_first=True)

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), tool_executor=execute)
    events = asyncio.run(_collect(
        build_applications_agent(_recommend_detail_model("correct")), _recommend_detail_prompt(), deps, "run_valid_recommendation",
    ))
    assert events[-1].type == "run.completed"
    assert calls[1] == ("job_detail", {"job_id": "job-first"})


@pytest.mark.parametrize("mode", ["wrong_order", "duplicate_recommendation", "wrong_detail_id"])
def test_explicit_recommend_detail_plan_fails_closed_on_unplanned_or_wrong_calls(monkeypatch, mode: str) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    calls: list[str] = []

    def execute(name: str, args: dict[str, Any], _context: dict[str, Any]) -> dict[str, Any]:
        calls.append(name)
        return _recommend_detail_result(name)

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), tool_executor=execute)
    events = asyncio.run(_collect(
        build_applications_agent(_recommend_detail_model(mode)), _recommend_detail_prompt(), deps, f"run_bad_plan_{mode}",
    ))
    assert events[-1].type == "run.failed" and events[-1].error_code == "result_validation"
    assert not any(event.type in {"assistant.message", "run.completed"} for event in events)
    assert calls == ["jobs_recommend"]


def test_job_detail_result_must_match_recommended_id(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    calls: list[str] = []

    def execute(name: str, _args: dict[str, Any], _context: dict[str, Any]) -> dict[str, Any]:
        calls.append(name)
        return _recommend_detail_result(name, wrong_detail_result=True)

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), tool_executor=execute)
    events = asyncio.run(_collect(
        build_applications_agent(_recommend_detail_model("correct")), _recommend_detail_prompt(), deps, "run_wrong_detail_result",
    ))
    assert calls == ["jobs_recommend", "job_detail"]
    assert events[-1].type == "run.failed" and events[-1].error_code == "result_invalid"
    assert not any(event.type in {"assistant.message", "run.completed"} for event in events)


def test_empty_recommendation_skips_details_but_delivers_verified_empty_result(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    calls: list[str] = []

    def execute(name: str, _args: dict[str, Any], _context: dict[str, Any]) -> dict[str, Any]:
        calls.append(name)
        return _recommend_detail_result(name, empty_recommendation=True)

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), tool_executor=execute)
    events = asyncio.run(_collect(
        build_applications_agent(_recommend_detail_model("correct")), _recommend_detail_prompt(), deps, "run_empty_plan",
    ))
    assert calls == ["jobs_recommend"]
    assert events[-1].type == "run.completed"
    assert [(event.step_id, event.step_state) for event in events if event.type == "task.step"] == [
        ("recommend_jobs", "running"),
        ("recommend_jobs", "completed"),
        ("read_recommended_job_detail", "skipped"),
        ("summarize_verified_results", "running"),
        ("summarize_verified_results", "completed"),
    ]
    assert "没找到符合条件的岗位" in events[-2].text


@pytest.mark.parametrize(
    ("text", "expected_terminal"),
    [("你希望先查询本地记录还是查看岗位详情", "run.awaiting_input"),
     ("当前没有更多可验证的信息。", "run.failed")],
)
def test_no_tool_output_becomes_clarification_only_when_it_is_a_question(
    monkeypatch, text: str, expected_terminal: str,
) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)

    async def answer(_messages: list[ModelMessage], _info: Any):
        yield text

    deps = ApplicationSearchDeps(Path("applications.sqlite3"))
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=answer)), "继续说明这个选择", deps, "run_question_without_mark",
    ))
    assert events[-1].type == expected_terminal
    if expected_terminal == "run.awaiting_input":
        assert events[-2].type == "question.required" and events[-2].text == text
    else:
        assert events[-1].error_code == "result_without_tool_evidence"
        assert not any(event.type == "question.required" for event in events)


def test_broad_job_request_gets_specific_server_clarification_without_model_call(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    model_calls = 0

    async def should_not_run(_messages: list[ModelMessage], _info: Any):
        nonlocal model_calls
        model_calls += 1
        yield "不应调用模型。"

    deps = ApplicationSearchDeps(
        Path("applications.sqlite3"), current_user_request="帮我处理一下求职记录",
    )
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=should_not_run)),
        "当前用户请求：帮我处理一下求职记录", deps, "run_fixed_clarification",
    ))
    assert model_calls == 0
    assert events[-1].type == "run.awaiting_input"
    assert events[-2].type == "question.required"
    assert events[-2].text == "你希望我查询投递进度、修改投递跟踪状态、归档记录，还是做其他事？"


def test_specific_job_request_is_not_intercepted_by_broad_clarification(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    database = tmp_path / "applications.sqlite3"
    connect_database(database).close()
    deps = ApplicationSearchDeps(database, current_user_request="查一下我的投递进度")
    events = asyncio.run(_collect(
        build_applications_agent(_function_model()), "查一下我的投递进度", deps, "run_specific_request",
    ))
    assert events[-1].type == "run.completed"
    assert not any(event.type == "question.required" for event in events)


@pytest.mark.parametrize("prompt", [
    "不要推荐岗位，也别读取 JD 详情。",
    "请翻译这句话：“推荐上海岗位并读取 JD 详情”。",
])
def test_recommend_detail_plan_does_not_trigger_for_negated_or_quoted_text(prompt: str) -> None:
    assert not _requests_recommendation_then_details(prompt)


def test_recommend_detail_plan_still_triggers_for_explicit_positive_request() -> None:
    assert _requests_recommendation_then_details("推荐一个上海 Java 岗位，再读取最匹配岗位的 JD 详情。")


def test_invalid_business_result_is_not_forwarded_to_model_or_user(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    deps = ApplicationSearchDeps(
        Path("applications.sqlite3"),
        tool_executor=lambda *_args: {"total": "unknown", "records": []},
    )
    agent = build_applications_agent(_function_model())

    events = asyncio.run(_collect(agent, "查一下投递", deps, "run_127"))

    assert events[-1].type == "run.failed"
    assert events[-1].error_code == "result_invalid"
    assert not any(event.type in {"tool.completed", "assistant.message", "run.completed"} for event in events)


async def _collect(agent, prompt: str, deps: ApplicationSearchDeps, run_id: str):
    return [event async for event in stream_applications_run(agent, prompt, deps, run_id=run_id)]


def test_application_update_waits_for_server_approval_and_uses_verified_result(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    tool_calls: list[dict[str, str]] = []
    gate_calls: list[tuple[str, str, dict[str, str]]] = []

    async def approve(tool_name: str, call_id: str, args: dict[str, Any]) -> str:
        gate_calls.append((tool_name, call_id, args))
        return "approved"

    def execute(args: dict[str, str], _context: dict[str, Any]) -> dict[str, str]:
        tool_calls.append(args)
        return _update_result(args)

    deps = ApplicationSearchDeps(
        Path("applications.sqlite3"), approval_gate=approve,
        application_update_executor=execute,
    )
    expected = {"company": "示例公司", "job_title": "数据分析师", "status": "需要处理"}
    agent = build_applications_agent(_update_model(args=expected))
    events = asyncio.run(_collect(agent, "把这条跟踪状态改为需要处理", deps, "run_update"))

    assert gate_calls == [("application_tracking_update", events[2].tool_call_id, expected)]
    assert tool_calls == [expected]
    assert [event.type for event in events if event.type.startswith("tool.")] == ["tool.started", "tool.completed"]
    assert events[-2].type == "assistant.message"
    assert events[-2].text == "已将 示例公司｜数据分析师 的投递跟踪状态从 待确认 更新为 需要处理。"
    assert events[-1].type == "run.completed"


def _job_mark_model():
    async def stream(messages: list[ModelMessage], _info: Any):
        if _messages_have_tool_return(messages):
            yield "岗位标记已更新。"
        else:
            yield {0: DeltaToolCall(
                name="job_mark_update",
                json_args=json.dumps({"job_id": "job-1", "mark": "不投"}),
                tool_call_id="job-mark-call",
            )}
    return FunctionModel(stream_function=stream)


def test_job_mark_update_uses_company_scope_preview_and_requires_approval(monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    gates: list[tuple[str, str, dict[str, Any]]] = []
    executions: list[tuple[dict[str, Any], dict[str, Any]]] = []

    async def approve(tool_name: str, call_id: str, args: dict[str, Any]) -> str:
        gates.append((tool_name, call_id, args))
        return "approved"

    def execute(args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        executions.append((args, context))
        return {"company": "示例公司", "previous_mark": "", "mark": "不投", "affected_job_count": 3}

    deps = ApplicationSearchDeps(
        Path("business.sqlite3"), job_catalog_path=Path("catalog.json"), job_marks_path=Path("marks.json"),
        approval_gate=approve, job_mark_executor=execute, privacy_checker=lambda _text: None,
    )
    events = asyncio.run(_collect(
        build_applications_agent(_job_mark_model()), "把示例公司的岗位设为不投", deps, "run_job_mark",
    ))

    assert len(gates) == 1
    assert gates[0][0] == "job_mark_update"
    assert gates[0][2] == {"job_id": "job-1", "mark": "不投"}
    assert executions[0][0] == {"job_id": "job-1", "mark": "不投"}
    assert executions[0][1]["job_catalog_path"] == "catalog.json"
    assert executions[0][1]["job_marks_path"] == "marks.json"
    assert events[-2].type == "assistant.message"
    assert "影响 3 个当前岗位" in (events[-2].text or "")
    assert events[-1].type == "run.completed"


def test_job_mark_update_rejection_does_not_execute(monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    executions = 0

    async def reject(_tool_name: str, _call_id: str, _args: dict[str, Any]) -> str:
        return "rejected"

    def execute(*_args):
        nonlocal executions
        executions += 1
        return {"company": "示例公司", "previous_mark": "", "mark": "不投", "affected_job_count": 3}

    deps = ApplicationSearchDeps(
        Path("business.sqlite3"), job_catalog_path=Path("catalog.json"), job_marks_path=Path("marks.json"),
        approval_gate=reject, job_mark_executor=execute,
    )
    events = asyncio.run(_collect(
        build_applications_agent(_job_mark_model()), "把示例公司的岗位设为不投", deps, "run_job_mark_reject",
    ))

    assert executions == 0
    assert events[-1].type == "run.failed" and events[-1].error_code == "approval_rejected"
    assert not any(event.type in {"assistant.message", "run.completed"} for event in events)


def test_jd_import_requires_explicit_intent_and_approved_source(monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)

    async def approve(tool_name: str, _call_id: str, _args: dict[str, Any]) -> str:
        assert tool_name == "jd_import"
        return "approved"

    executions = []

    def execute(args, context, source_text):
        executions.append((args, context, source_text))
        return {"company": "示例公司", "job_title": "后端", "saved_fields": ["requirements"], "state": "imported"}

    async def stream(messages: list[ModelMessage], _info: Any):
        has_tool_result = any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts)
        if has_tool_result:
            yield "JD 已导入。"
        else:
            yield {0: DeltaToolCall(
                name="jd_import",
                json_args=json.dumps({"company": "示例公司", "job_title": "后端", "source_message_id": "message-current"}),
                tool_call_id="jd-import-call",
            )}

    deps = ApplicationSearchDeps(
        Path("business.sqlite3"), jd_sources={"message-current": "后端岗位 JD 原文"},
        jd_import_allowed=True, jd_import_executor=execute, approval_gate=approve,
        privacy_checker=lambda _text: None,
    )
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=stream)),
        "请导入本条消息里的 JD", deps, "run_jd_import",
    ))
    assert len(executions) == 1
    assert executions[0][0]["source_message_id"] == "message-current"
    assert executions[0][2] == "后端岗位 JD 原文"
    assert events[-2].type == "assistant.message"
    assert "示例公司｜后端" in (events[-2].text or "")
    assert events[-1].type == "run.completed"


def test_jd_import_without_explicit_intent_never_reaches_approval_gate(monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    gate_calls = 0
    executions = 0

    async def gate(*_args):
        nonlocal gate_calls
        gate_calls += 1
        return "approved"

    def execute(*_args):
        nonlocal executions
        executions += 1
        return {}

    async def stream(messages: list[ModelMessage], _info: Any):
        yield {0: DeltaToolCall(
            name="jd_import",
            json_args=json.dumps({"company": "示例公司", "job_title": "后端", "source_message_id": "message-current"}),
            tool_call_id="jd-import-unauthorized",
        )}

    deps = ApplicationSearchDeps(
        Path("business.sqlite3"), jd_sources={"message-current": "岗位职责"},
        jd_import_allowed=False, jd_import_executor=execute, approval_gate=gate,
        privacy_checker=lambda _text: None,
    )
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=stream)),
        "分析这个岗位", deps, "run_jd_import_no_intent",
    ))
    assert gate_calls == executions == 0
    assert events[-1].type == "run.awaiting_input", [(event.type, event.error_code) for event in events]
    assert any(event.type == "question.required" for event in events)


def test_sync_tools_require_approval_and_status_uses_safe_scoped_result(monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    gates = []
    starts = []

    async def approve(tool_name: str, call_id: str, args: dict[str, Any]) -> str:
        gates.append((tool_name, call_id, args))
        return "approved"

    def start(tool_name, args, _context):
        starts.append((tool_name, args))
        return sync_tools.project_sync_result(
            "sync-job-1", "running",
            {"completed_companies": 1, "total_companies": 3, "total_records": 7, "stage": "official_query"},
            0, 0, None,
        )

    def status(job_id):
        assert job_id == "sync-job-1"
        return sync_tools.project_sync_result(
            job_id, "partial_failure",
            {"completed_companies": 3, "total_companies": 3, "total_records": 7, "stage": "completed"},
            5, 1, "tool",
        )

    async def stream(messages: list[ModelMessage], _info: Any):
        has_tool_result = _messages_have_tool_return(messages)
        if has_tool_result:
            yield "任务状态已更新。"
        else:
            yield {0: DeltaToolCall(
                name="start_batch_sync", json_args="{}", tool_call_id="sync-start-call",
            )}

    deps = ApplicationSearchDeps(
        Path("business.sqlite3"), approval_gate=approve, sync_starter=start,
        sync_status_reader=status, privacy_checker=lambda _text: None,
    )
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=stream)),
        "同步全部投递状态", deps, "run_sync_start",
    ))
    assert len(gates) == len(starts) == 1, [(event.type, event.error_code) for event in events]
    assert gates[0][0] == starts[0][0] == "start_batch_sync"
    assert events[-1].type == "run.completed"
    assert "已启动" in (events[-2].text or "")
    assert "完成" not in (events[-2].text or "")

    async def status_stream(messages: list[ModelMessage], _info: Any):
        if _messages_have_tool_return(messages):
            yield "状态已查到。"
        else:
            yield {0: DeltaToolCall(
                name="sync_status", json_args=json.dumps({"job_id": "sync-job-1"}),
                tool_call_id="sync-status-call",
            )}

    status_deps = ApplicationSearchDeps(
        Path("business.sqlite3"), sync_status_reader=status, privacy_checker=lambda _text: None,
    )
    status_events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=status_stream)),
        "查看这次同步状态", status_deps, "run_sync_status",
    ))
    assert status_events[-1].type == "run.completed"
    assert "部分完成" in (status_events[-2].text or "")
    assert "5 条" in (status_events[-2].text or "")


def test_sync_status_renders_cancel_requested_as_in_progress():
    from jat.agent.pydantic_runtime import _render_read_answer

    result = sync_tools.project_sync_result(
        "sync-job-1", "cancel_requested",
        {"cancel_requested": True, "completed_companies": 1, "total_companies": 3,
         "total_records": 7, "stage": "official_query"},
        0, 0, "cancelled",
    )
    answer = _render_read_answer("sync_status", result)
    assert "正在停止" in answer
    assert "已发出的官网请求会等待结果" in answer
    assert "1/3" in answer


def test_company_archive_is_an_approved_typed_side_effect(monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    gates = []
    executions = []

    async def approve(tool_name: str, call_id: str, args: dict[str, Any]) -> str:
        gates.append((tool_name, call_id, args))
        return "approved"

    def execute(args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        executions.append((args, context))
        return {"company": "Example Co", "archived_count": 2, "state": "archived"}

    async def stream(messages: list[ModelMessage], _info: Any):
        if _messages_have_tool_return(messages):
            yield "归档结果已完成。"
        else:
            yield {0: DeltaToolCall(
                name="archive_company_applications",
                json_args=json.dumps({"company": "Example Co"}),
                tool_call_id="archive-call",
            )}

    deps = ApplicationSearchDeps(
        Path("business.sqlite3"), approval_gate=approve,
        company_archive_executor=execute, privacy_checker=lambda _text: None,
    )
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=stream)),
        "归档 Example Co 的投递记录", deps, "run_company_archive",
    ))
    assert len(gates) == 1
    assert gates[0][0] == "archive_company_applications"
    assert gates[0][2] == {"company": "Example Co"}
    assert executions == [({"company": "Example Co"}, {"database": "business.sqlite3"})]
    assert events[-2].type == "assistant.message"
    assert events[-2].text == "已归档 Example Co 的全部未归档投递记录，共 2 条。"
    assert events[-1].type == "run.completed"


def test_company_archive_rejection_never_calls_executor(monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    executions = []

    async def reject(_tool_name: str, _call_id: str, _args: dict[str, Any]) -> str:
        return "rejected"

    async def stream(messages: list[ModelMessage], _info: Any):
        if _messages_have_tool_return(messages):
            yield "本次归档已取消。"
        else:
            yield {0: DeltaToolCall(
                name="archive_company_applications", json_args='{"company":"Example Co"}',
                tool_call_id="archive-rejected-call",
            )}

    deps = ApplicationSearchDeps(
        Path("business.sqlite3"), approval_gate=reject,
        company_archive_executor=lambda *args: executions.append(args) or {},
    )
    events = asyncio.run(_collect(
        build_applications_agent(FunctionModel(stream_function=stream)),
        "归档 Example Co", deps, "run_company_archive_rejected",
    ))
    assert executions == []
    assert events[-1].type == "run.failed"
    assert events[-1].error_code == "approval_rejected"
    assert not any(event.type in {"assistant.message", "run.completed"} for event in events)


def test_application_update_rejection_never_executes_or_reports_success(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    executed = 0

    async def reject(_tool_name: str, _call_id: str, _args: dict[str, Any]) -> str:
        return "rejected"

    def execute(*_args):
        nonlocal executed
        executed += 1
        return _update_result({"intent_id": "intent-1", "status": "需要处理"})

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), approval_gate=reject,
                                 application_update_executor=execute)
    agent = build_applications_agent(_update_model(args={"company": "示例公司", "job_title": "数据分析师", "status": "需要处理"}))
    events = asyncio.run(_collect(agent, "更新状态", deps, "run_reject"))

    assert executed == 0
    assert events[-1].type == "run.failed" and events[-1].error_code == "approval_rejected"
    assert not any(event.type in {"assistant.message", "run.completed"} for event in events)


def test_application_update_expiry_and_missing_approval_fail_closed(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    executed = 0

    async def expire(_tool_name: str, _call_id: str, _args: dict[str, Any]) -> str:
        return "expired"

    def execute(*_args):
        nonlocal executed
        executed += 1
        return _update_result({"intent_id": "intent-1", "status": "需要处理"})

    for gate, expected in ((expire, "approval_expired"), (None, "approval_unavailable")):
        deps = ApplicationSearchDeps(
            Path("applications.sqlite3"), approval_gate=gate,
            application_update_executor=execute, privacy_checker=lambda _text: None,
        )
        agent = build_applications_agent(_update_model(args={"company": "示例公司", "job_title": "数据分析师", "status": "需要处理"}))
        events = asyncio.run(_collect(agent, "更新状态", deps, f"run_{expected}"))
        assert events[-1].type == "run.failed" and events[-1].error_code == expected
        assert not any(event.type in {"assistant.message", "run.completed"} for event in events)
    assert executed == 0


def test_ambiguous_or_unmatched_update_requires_clarification_without_approval(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    gate_calls = 0
    executed = 0

    async def clarify(_tool_name: str, _call_id: str, _args: dict[str, Any]) -> str:
        nonlocal gate_calls
        gate_calls += 1
        return "clarification_required"

    def execute(*_args):
        nonlocal executed
        executed += 1
        return {}

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), approval_gate=clarify,
                                 application_update_executor=execute)
    agent = build_applications_agent(_update_model(args={"company": "示例公司", "job_title": "分析师", "status": "需要处理"}))
    events = asyncio.run(_collect(agent, "更新状态", deps, "run_clarify"))

    assert gate_calls == 1 and executed == 0
    assert events[-1].type == "run.failed" and events[-1].error_code == "clarification_required"
    assert not any(event.type in {"assistant.message", "run.completed"} for event in events)


def test_application_update_invalid_args_are_denied_before_gate(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    gate_calls = 0
    executed = 0

    async def approve(*_args):
        nonlocal gate_calls
        gate_calls += 1
        return "approved"

    def execute(*_args):
        nonlocal executed
        executed += 1
        return {}

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), approval_gate=approve,
                                 application_update_executor=execute)
    agent = build_applications_agent(_update_model(args={"company": "示例公司", "job_title": "数据分析师", "status": "已记录"}))
    events = asyncio.run(_collect(agent, "更新状态", deps, "run_bad_args"))

    assert gate_calls == executed == 0
    assert events[-1].type == "run.failed" and events[-1].error_code == "parameter_invalid"
    assert not any(event.type in {"assistant.message", "run.completed"} for event in events)


def test_multiple_calls_never_execute_the_approved_write(monkeypatch) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)
    gate_calls = 0
    writes = 0

    async def approve(*_args):
        nonlocal gate_calls
        gate_calls += 1
        return "approved"

    def search(*_args):
        return _safe_result()

    def update(*_args):
        nonlocal writes
        writes += 1
        return _update_result({"intent_id": "intent-1", "status": "需要处理"})

    async def two_calls(messages: list[ModelMessage], _info: Any):
        if _messages_have_tool_return(messages):
            yield "完成"
        else:
            yield {
                0: DeltaToolCall(name="applications_search", json_args=json.dumps({"query": "", "status": "", "limit": 20}), tool_call_id="search-1"),
                1: DeltaToolCall(name="application_tracking_update", json_args=json.dumps({"company": "示例公司", "job_title": "数据分析师", "status": "需要处理"}), tool_call_id="update-1"),
            }

    deps = ApplicationSearchDeps(Path("applications.sqlite3"), tool_executor=search,
        approval_gate=approve, application_update_executor=update)
    agent = build_applications_agent(FunctionModel(stream_function=two_calls))
    events = asyncio.run(_collect(agent, "查询并更新", deps, "run_multiple"))

    assert writes == gate_calls == 0
    assert events[-1].type == "run.failed" and events[-1].error_code == "multiple_tool_calls_not_supported"
    assert not any(event.type in {"assistant.message", "run.completed"} for event in events)
