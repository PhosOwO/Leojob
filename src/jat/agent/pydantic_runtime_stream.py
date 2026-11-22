"""Internal pydantic runtime stream module."""

from __future__ import annotations

import hashlib

import json

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping

from typing import Any, AsyncGenerator, Literal

from uuid import uuid4

from pydantic_ai import (
    Agent,
    AgentRunResultEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    RunContext,
)

from pydantic_ai.usage import UsageLimits

from jat.agent.retry_policy import RetryBudget, classify_exception

from jat.privacy import PrivacyError, assert_agent_request_safe

from jat.agent.pydantic_runtime_models import AgentEvent, ApplicationSearchDeps, EventType, RuntimeFault, _APPLICATION_INTENT_STATUSES, _MAX_COMPANY_CHARS, _MAX_JOB_TITLE_CHARS, _READ_TOOL_NAMES, _RUN_ID

from jat.agent.pydantic_runtime_rendering import _ambiguous_job_action_question, _is_capabilities_question, _is_clear_clarification, _render_capabilities_answer, _render_intent_update_answer, _render_read_answer, _requests_recommendation_then_details, _text_chunks

def _validate_intent_update_args(args: object) -> dict[str, str]:
    if (not isinstance(args, dict) or set(args) != {"company", "job_title", "status"}
            or not isinstance(args.get("company"), str)
            or not args["company"].strip() or len(args["company"]) > _MAX_COMPANY_CHARS
            or not isinstance(args.get("job_title"), str)
            or not args["job_title"].strip() or len(args["job_title"]) > _MAX_JOB_TITLE_CHARS
            or not isinstance(args.get("status"), str)
            or args["status"] not in _APPLICATION_INTENT_STATUSES):
        raise RuntimeFault("parameter_invalid")
    return {"company": args["company"].strip(), "job_title": args["job_title"].strip(), "status": args["status"]}

def _validate_intent_update_result(result: object, args: dict[str, str]) -> None:
    required = {"company", "job_title", "previous_status", "status"}
    if (not isinstance(result, dict) or set(result) != required
            or result.get("company") != args["company"]
            or result.get("job_title") != args["job_title"]
            or result.get("status") != args["status"]
            or result.get("previous_status") not in {"待确认", "已记录", "需要处理"}
            or any(not isinstance(result.get(key), str) or not result[key].strip() or len(result[key]) > 500
                   for key in ("company", "job_title", "previous_status", "status"))):
        raise RuntimeFault("result_validation")

def _public_call_id(call_id: str) -> str:
    """Avoid reflecting model-produced identifiers into the public event stream."""
    return hashlib.sha256(call_id.encode("utf-8", errors="replace")).hexdigest()[:16]

async def stream_applications_run(
    agent: Agent[ApplicationSearchDeps, str],
    prompt: str,
    deps: ApplicationSearchDeps,
    *,
    run_id: str,
    conversation_id: str | None = None,
    task_id: str | None = None,
    usage_limits: UsageLimits | None = None,
) -> AsyncIterator[AgentEvent]:
    """Run a read-only query and adapt PydanticAI events to safe app events."""
    if not _RUN_ID.fullmatch(run_id):
        raise ValueError("运行标识无效")
    conversation_id = conversation_id or run_id
    if not _RUN_ID.fullmatch(conversation_id) or (task_id is not None and not _RUN_ID.fullmatch(task_id)):
        raise ValueError("会话或任务标识无效")
    event_seq = 0

    def make_event(event_type: EventType, **fields: Any) -> AgentEvent:
        nonlocal event_seq
        event_seq += 1
        return AgentEvent(
            event_type,
            conversation_id=conversation_id,
            run_id=run_id,
            seq=event_seq,
            task_id=task_id,
            **fields,
        )

    yield make_event("run.started")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 24_000:
        yield make_event("run.failed", error_code="input_invalid")
        return

    try:
        # This is a last-mile check on the exact user text supplied to the model.
        deps.privacy_checker(prompt)
    except PrivacyError:
        yield make_event("run.failed", error_code="privacy_blocked")
        return
    except Exception:
        yield make_event("run.failed", error_code="privacy_check_failed")
        return

    current_request = deps.current_user_request if isinstance(deps.current_user_request, str) else prompt
    if not isinstance(deps.current_user_request, str):
        deps.current_user_request = prompt
    fixed_question = _ambiguous_job_action_question(current_request)
    if fixed_question is not None:
        deps.privacy_checker(fixed_question)
        yield make_event("question.required", text=fixed_question, question_id=str(uuid4()))
        yield make_event("run.awaiting_input")
        return
    if _is_capabilities_question(current_request):
        answer = _render_capabilities_answer()
        try:
            deps.privacy_checker(answer)
        except PrivacyError:
            yield make_event("run.failed", error_code="privacy_blocked")
            return
        except Exception:
            yield make_event("run.failed", error_code="privacy_check_failed")
            return
        for fragment in _text_chunks(answer):
            yield make_event("assistant.delta", text=fragment)
        yield make_event("assistant.message", text=answer)
        yield make_event("run.completed")
        return

    plan_steps = None
    summary_requested = any(marker in prompt for marker in ("并总结", "并汇总", "再总结", "再汇总", "整理进度", "总结进度", "汇总进度"))
    write_requested = any(marker in prompt for marker in ("更新", "修改", "改成", "改为", "设为", "删除", "归档", "同步", "标记为"))
    plan_request = deps.current_user_request if isinstance(deps.current_user_request, str) else prompt
    if _requests_recommendation_then_details(plan_request):
        deps.recommendation_detail_plan = True
        deps.planned_read_only = True
        plan_steps = [
            {"step_id": "recommend_jobs", "label": "推荐符合条件的岗位"},
            {"step_id": "read_recommended_job_detail", "label": "读取最匹配岗位的职位详情"},
            {"step_id": "summarize_verified_results", "label": "依据已验证结果整理答复"},
        ]
    elif summary_requested and not write_requested:
        deps.planned_read_only = True
        plan_steps = [
            {"step_id": "search_applications", "label": "查询投递记录"},
            {"step_id": "summarize_verified_records", "label": "依据验证结果汇总进度"},
        ]
    plan_progress = {step["step_id"]: "pending" for step in plan_steps or []}

    def plan_step_event(step_id: str, state: str) -> AgentEvent | None:
        if step_id not in plan_progress:
            return None
        current = plan_progress[step_id]
        transitions = {
            "pending": {"running", "skipped"},
            "running": {"completed", "failed"},
            "completed": set(), "failed": set(), "skipped": set(),
        }
        if state not in transitions[current]:
            return None
        plan_progress[step_id] = state
        return make_event("task.step", step_id=step_id, step_state=state)

    def failure_plan_events() -> list[AgentEvent]:
        events: list[AgentEvent] = []
        for step_id, state in plan_progress.items():
            if state == "running":
                event = plan_step_event(step_id, "failed")
                if event:
                    events.append(event)
        for step_id, state in plan_progress.items():
            if state == "pending":
                event = plan_step_event(step_id, "skipped")
                if event:
                    events.append(event)
        return events

    if plan_steps:
        yield make_event("plan.updated", plan_steps=plan_steps)

    pending_tools: dict[str, str] = {}
    initial_result_count = len(deps.successful_results)
    initial_update_count = len(deps.successful_updates)
    initial_job_mark_count = len(deps.successful_job_marks)
    initial_jd_import_count = len(deps.successful_jd_imports)
    initial_sync_job_count = len(deps.successful_sync_jobs)
    initial_archive_count = len(deps.successful_archives)
    call_count = 0
    run_finished = False
    clarification_question: str | None = None
    try:
        async with agent.run_stream_events(prompt, deps=deps, usage_limits=usage_limits) as events:
            async for event in events:
                if isinstance(event, FunctionToolCallEvent):
                    tool_name = event.part.tool_name
                    call_id = event.part.tool_call_id
                    if tool_name in _READ_TOOL_NAMES | {
                        "application_tracking_update", "job_mark_update", "jd_import",
                        "start_batch_sync", "company_status_query", "archive_company_applications",
                    }:
                        with deps.call_lock:
                            if call_id not in deps.counted_tool_call_ids:
                                deps.counted_tool_call_ids.add(call_id)
                                deps.tool_call_count += 1
                            call_count += 1
                        pending_tools[call_id] = tool_name
                        yield make_event(
                            "tool.started", tool_name=tool_name,
                            tool_call_id=_public_call_id(call_id),
                        )
                        if deps.recommendation_detail_plan:
                            step_id = (
                                "recommend_jobs"
                                if tool_name == "jobs_recommend" and not deps.recommendation_done
                                else "read_recommended_job_detail"
                                if tool_name == "job_detail" and deps.recommended_job_id is not None and not deps.job_detail_done
                                else ""
                            )
                            if step_id:
                                step_event = plan_step_event(step_id, "running")
                                if step_event:
                                    yield step_event
                        elif plan_steps and tool_name == "applications_search":
                            step_event = plan_step_event("search_applications", "running")
                            if step_event:
                                yield step_event
                elif isinstance(event, FunctionToolResultEvent):
                    tool_name = pending_tools.pop(event.tool_call_id, None)
                    if tool_name:
                        if tool_name in _READ_TOOL_NAMES:
                            completed = event.tool_call_id in deps.successful_tool_call_ids
                        elif tool_name == "application_tracking_update":
                            completed = len(deps.successful_updates) > initial_update_count
                            if not completed and deps.failure_code is None:
                                deps.failure_code = "tool_failed"
                        elif tool_name == "jd_import":
                            completed = len(deps.successful_jd_imports) > initial_jd_import_count
                            if not completed and deps.failure_code is None:
                                deps.failure_code = "tool_failed"
                        elif tool_name == "archive_company_applications":
                            completed = len(deps.successful_archives) > initial_archive_count
                            if not completed and deps.failure_code is None:
                                deps.failure_code = "tool_failed"
                        elif tool_name in {"start_batch_sync", "company_status_query"}:
                            completed = event.tool_call_id in deps.successful_tool_call_ids
                            if not completed and deps.failure_code is None:
                                deps.failure_code = "tool_failed"
                        else:
                            completed = len(deps.successful_job_marks) > initial_job_mark_count
                            if not completed and deps.failure_code is None:
                                deps.failure_code = "tool_failed"
                        yield make_event(
                            "tool.completed" if completed else "tool.failed",
                            tool_name=tool_name,
                            tool_call_id=_public_call_id(event.tool_call_id),
                            error_code=None if completed else (deps.failure_code or "tool_failed"),
                            background_job_id=(
                                str(deps.successful_sync_jobs[-1]["job_id"])
                                if completed and tool_name in {"start_batch_sync", "company_status_query"}
                                and len(deps.successful_sync_jobs) > initial_sync_job_count else None
                            ),
                        )
                        if not completed:
                            deps.failure_code = deps.failure_code or "tool_failed"
                        elif deps.recommendation_detail_plan and tool_name == "jobs_recommend":
                            step_event = plan_step_event("recommend_jobs", "completed")
                            if step_event:
                                yield step_event
                            if deps.recommended_job_id:
                                step_event = plan_step_event("read_recommended_job_detail", "running")
                            else:
                                step_event = plan_step_event("read_recommended_job_detail", "skipped")
                            if step_event:
                                yield step_event
                            if not deps.recommended_job_id:
                                step_event = plan_step_event("summarize_verified_results", "running")
                                if step_event:
                                    yield step_event
                        elif deps.recommendation_detail_plan and tool_name == "job_detail":
                            step_event = plan_step_event("read_recommended_job_detail", "completed")
                            if step_event:
                                yield step_event
                            step_event = plan_step_event("summarize_verified_results", "running")
                            if step_event:
                                yield step_event
                        elif plan_steps and tool_name == "applications_search":
                            step_event = plan_step_event("search_applications", "completed")
                            if step_event:
                                yield step_event
                            step_event = plan_step_event("summarize_verified_records", "running")
                            if step_event:
                                yield step_event
                elif isinstance(event, AgentRunResultEvent):
                    run_finished = True
                    if call_count == 0 and isinstance(event.result.output, str):
                        candidate = event.result.output.strip()
                        if _is_clear_clarification(candidate):
                            deps.privacy_checker(candidate)
                            clarification_question = candidate
        if clarification_question is not None:
            yield make_event(
                "question.required", text=clarification_question, question_id=str(uuid4())
            )
            yield make_event("run.awaiting_input")
            return
        if deps.pending_question is not None:
            yield make_event(
                "question.required", text=deps.pending_question, question_id=str(uuid4())
            )
            yield make_event("run.awaiting_input")
            return
        if (deps.recommendation_detail_plan and
                (not deps.recommendation_done
                 or deps.recommended_job_id is not None and not deps.job_detail_done)):
            raise RuntimeFault("result_validation")
        if deps.failure_code:
            raise RuntimeFault(deps.failure_code)
        if not run_finished or call_count < 1:
            raise RuntimeFault("result_without_tool_evidence")
        new_results = deps.successful_results[initial_result_count:]
        new_result_names = deps.successful_result_names[initial_result_count:]
        new_updates = deps.successful_updates[initial_update_count:]
        new_job_marks = deps.successful_job_marks[initial_job_mark_count:]
        new_jd_imports = deps.successful_jd_imports[initial_jd_import_count:]
        new_archives = deps.successful_archives[initial_archive_count:]
        if len(new_results) + len(new_updates) + len(new_job_marks) + len(new_jd_imports) + len(new_archives) == call_count:
            read_results = list(zip(new_result_names, new_results, strict=True))
            nonempty_searches = {
                name for name, result in read_results
                if name in {"applications_search", "jobs_search", "jobs_recommend"}
                and result.get("total", 0) > 0
            }
            rendered_read_results: list[tuple[str, dict[str, Any]]] = []
            seen_read_results: set[tuple[str, str]] = set()
            for tool_name, result in read_results:
                if tool_name in nonempty_searches and result.get("total", 0) == 0:
                    continue
                fingerprint = (tool_name, json.dumps(result, ensure_ascii=False, sort_keys=True))
                if fingerprint in seen_read_results:
                    continue
                seen_read_results.add(fingerprint)
                rendered_read_results.append((tool_name, result))
            answer = "\n\n".join(
                _render_read_answer(tool_name, result, current_request=current_request)
                for tool_name, result in rendered_read_results
            )
            if new_updates:
                answer = f"{answer}\n\n{_render_intent_update_answer(new_updates[0])}" if answer else _render_intent_update_answer(new_updates[0])
            if new_job_marks:
                mark_answer = _render_read_answer("job_mark_update", new_job_marks[0])
                answer = f"{answer}\n\n{mark_answer}" if answer else mark_answer
            if new_jd_imports:
                jd_answer = _render_read_answer("jd_import", new_jd_imports[0])
                answer = f"{answer}\n\n{jd_answer}" if answer else jd_answer
            if new_archives:
                archive_answer = _render_read_answer("archive_company_applications", new_archives[0])
                answer = f"{answer}\n\n{archive_answer}" if answer else archive_answer
        else:
            raise RuntimeFault("result_without_tool_evidence")
        deps.privacy_checker(answer)
        if plan_steps:
            summary_step = "summarize_verified_results" if deps.recommendation_detail_plan else "summarize_verified_records"
            step_event = plan_step_event(summary_step, "completed")
            if step_event:
                yield step_event
        for fragment in _text_chunks(answer):
            yield make_event("assistant.delta", text=fragment)
        yield make_event("assistant.message", text=answer)
        yield make_event("run.completed")
    except PrivacyError:
        for call_id, tool_name in pending_tools.items():
            yield make_event("tool.failed", tool_name=tool_name, tool_call_id=_public_call_id(call_id), error_code="privacy_blocked")
        for step_event in failure_plan_events():
            yield step_event
        yield make_event("run.failed", error_code="privacy_blocked")
    except RuntimeFault as exc:
        for call_id, tool_name in pending_tools.items():
            yield make_event("tool.failed", tool_name=tool_name, tool_call_id=_public_call_id(call_id), error_code=exc.error_code)
        if deps.pending_question is not None:
            yield make_event(
                "question.required", text=deps.pending_question, question_id=str(uuid4())
            )
            yield make_event("run.awaiting_input")
            return
        for step_event in failure_plan_events():
            yield step_event
        yield make_event("run.failed", error_code=exc.error_code)
    except Exception as exc:
        # Provider/tool exception details can contain user data; expose only a category.
        error_code = deps.failure_code or classify_exception(exc)
        for call_id, tool_name in pending_tools.items():
            yield make_event("tool.failed", tool_name=tool_name, tool_call_id=_public_call_id(call_id), error_code=error_code)
        if deps.pending_question is not None:
            yield make_event(
                "question.required", text=deps.pending_question, question_id=str(uuid4())
            )
            yield make_event("run.awaiting_input")
            return
        for step_event in failure_plan_events():
            yield step_event
        yield make_event("run.failed", error_code=error_code)
