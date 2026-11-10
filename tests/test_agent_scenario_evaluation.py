from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from jat.agent.pydantic_runtime import (
    ApplicationSearchDeps,
    RuntimeFault,
    build_applications_agent,
    stream_applications_run,
)
from jat.storage import connect_database, link_job_application


SCENARIOS = json.loads(
    (Path(__file__).parent / "fixtures" / "agent_rebuild_scenarios.json").read_text(encoding="utf-8")
)


def _tool_returns(messages: list[ModelMessage]) -> list[ToolReturnPart]:
    return [part for message in messages for part in message.parts if isinstance(part, ToolReturnPart)]


def _model_for(scenario_id: str) -> FunctionModel:
    async def stream(messages: list[ModelMessage], _info: Any):
        returns = _tool_returns(messages)
        if scenario_id == "local_application_lookup":
            if not returns:
                yield {0: DeltaToolCall(
                    name="applications_search",
                    json_args=json.dumps({"query": "虚构样例公司", "status": "", "limit": 20}),
                    tool_call_id="scenario-application-search",
                )}
            else:
                yield "投递查询结果已收到。"
            return

        if scenario_id == "recommend_then_read_details":
            if not returns:
                yield {0: DeltaToolCall(
                    name="jobs_recommend",
                    json_args=json.dumps({"query": "后端", "industry": "", "location": "上海", "limit": 20}),
                    tool_call_id="scenario-job-recommendation",
                )}
            elif len(returns) == 1:
                recommendation = returns[0].content
                if isinstance(recommendation, str):
                    recommendation = json.loads(recommendation)
                job_id = recommendation["jobs"][0]["id"]
                yield {0: DeltaToolCall(
                    name="job_detail",
                    json_args=json.dumps({"job_id": job_id}),
                    tool_call_id="scenario-job-detail",
                )}
            else:
                yield "岗位详情已读取。"
            return

        if scenario_id == "ambiguous_request_clarifies":
            yield "你希望我先查询本地记录，还是修改投递跟踪状态？"
            return

        if scenario_id in {"write_requires_approval", "unknown_write_outcome_is_not_success"}:
            if not returns:
                yield {0: DeltaToolCall(
                    name="application_tracking_update",
                    json_args=json.dumps({
                        "company": "样例科技",
                        "job_title": "样例后端工程师",
                        "status": "需要处理",
                    }),
                    tool_call_id=f"scenario-{scenario_id}",
                )}
            else:
                yield "状态已更新。"
            return

        raise AssertionError(f"Unknown fixed scenario: {scenario_id}")

    return FunctionModel(stream_function=stream)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda scenario: scenario["id"])
def test_fixed_agent_scenarios_have_evidence_backed_terminals(
    scenario: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", False)

    database = tmp_path / "synthetic-applications.sqlite3"
    connect_database(database).close()
    link_job_application(database, "synthetic-job-id", "虚构样例公司", "样例后端工程师")

    observed_calls: list[tuple[str, dict[str, Any]]] = []
    approval_calls: list[str] = []
    write_calls = 0

    def execute_read(tool_name: str, args: dict[str, Any], _context: dict[str, Any]) -> dict[str, Any]:
        observed_calls.append((tool_name, args))
        if scenario["id"] == "recommend_then_read_details":
            if tool_name == "jobs_recommend":
                return {"total": 1, "jobs": [{
                    "id": "synthetic-job-id", "company": "样例科技", "job": "样例后端工程师",
                    "industry": "软件", "location": "上海",
                }]}
            if tool_name == "job_detail":
                return {"job": {
                    "id": "synthetic-job-id", "company": "样例科技", "job": "样例后端工程师",
                    "industry": "软件", "location": "上海", "description": "负责虚构系统开发",
                }}
        raise AssertionError(f"Unexpected read tool in {scenario['id']}: {tool_name}")

    async def approval_gate(_tool_name: str, _call_id: str, _args: dict[str, Any]) -> str:
        approval_calls.append(_tool_name)
        return "approved" if scenario["id"] == "unknown_write_outcome_is_not_success" else "rejected"

    def execute_write(_args: dict[str, str], _context: dict[str, Any]) -> dict[str, Any]:
        nonlocal write_calls
        write_calls += 1
        if scenario["id"] == "unknown_write_outcome_is_not_success":
            raise RuntimeFault("outcome_unknown")
        raise AssertionError("Rejected approval must not execute the write")

    deps = ApplicationSearchDeps(
        database_path=database,
        tool_executor=execute_read if scenario["id"] == "recommend_then_read_details" else None,
        approval_gate=approval_gate,
        application_update_executor=execute_write,
        privacy_checker=lambda _text: None,
    )
    events = asyncio.run(_collect(scenario["prompt"], deps, scenario["id"]))

    tool_sequence = [event.tool_name for event in events if event.type == "tool.started"]
    assert tool_sequence == scenario["expected_tool_sequence"]
    assert events[-1].type == scenario["expected_terminal"], [
        (event.type, event.error_code, event.text) for event in events
    ]
    if scenario.get("expected_error_code"):
        assert events[-1].error_code == scenario["expected_error_code"]

    final_messages = [event.text or "" for event in events if event.type == "assistant.message"]
    combined_answer = "\n".join(final_messages)
    for fact in scenario["expected_facts"]:
        assert fact in (combined_answer if final_messages else "\n".join(event.text or "" for event in events))

    if scenario["id"] == "local_application_lookup":
        assert events[-1].type == "run.completed"
        assert "虚构样例公司" in combined_answer
        assert "样例后端工程师" in combined_answer
    elif scenario["id"] == "recommend_then_read_details":
        assert [name for name, _ in observed_calls] == ["jobs_recommend", "job_detail"]
        assert observed_calls[1][1]["job_id"] == "synthetic-job-id"
        assert all(fact in combined_answer for fact in scenario["expected_facts"])
    elif scenario["id"] == "ambiguous_request_clarifies":
        assert any(event.type == "question.required" for event in events)
        assert not observed_calls and write_calls == 0
    elif scenario["id"] == "write_requires_approval":
        assert approval_calls == ["application_tracking_update"]
        assert write_calls == 0
        assert not final_messages
    elif scenario["id"] == "unknown_write_outcome_is_not_success":
        assert approval_calls == ["application_tracking_update"]
        assert write_calls == 1
        assert not final_messages
        assert not any(event.type == "run.completed" for event in events)


async def _collect(prompt: str, deps: ApplicationSearchDeps, run_id: str):
    agent = build_applications_agent(_model_for(run_id))
    return [event async for event in stream_applications_run(agent, prompt, deps, run_id=run_id)]
