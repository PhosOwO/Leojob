"""Chat lifecycle handler for Agent POST routes."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4, uuid5
from jat.agent.file_store import ConversationNotFound, ConversationStoreError
from jat.agent.retry_policy import classify_error
from jat.agent.state_store import StateStoreError
from jat.dashboard.data import read_categories
from jat.privacy import anonymize_text, anonymize_user_input, assert_model_request_safe
from jat.resume.llm import ResumeLlmError, load_llm_config
from ..context import DashboardRequestContext
from .sync import start_agent_sync as start_sync_job
from .sync import read_agent_sync_status as read_sync_job_status


def handle_chat(self, context: DashboardRequestContext) -> bool:
    build_query_agent = context.build_query_agent
    _audit_length_bucket = context._audit_length_bucket
    _audit_model_label = context._audit_model_label
    _intent_update_digest = context._intent_update_digest
    _task_effect_flags = context._task_effect_flags
    active_v2_approvals = context.active_v2_approvals
    active_v2_conversations = context.active_v2_conversations
    active_v2_lock = context.active_v2_lock
    active_v2_tasks = context.active_v2_tasks
    agent_state_store = context.agent_state_store
    audit_agent_event = context.audit_agent_event
    conversation_store = context.conversation_store
    database_path = context.database_path
    jd_categories_path = context.jd_categories_path
    job_catalog_path = context.job_catalog_path
    job_marks_path = context.job_marks_path
    llm_config_path = context.llm_config_path
    sessions_path = context.sessions_path
    sync_job_store = context.sync_job_store

    run_id = str(uuid4())
    run_started = time.monotonic()
    conversation_id = ""
    task_id: str | None = None
    cancellation = threading.Event()
    last_event_seq = 0
    task_record: dict[str, object] | None = None
    payload: dict[str, object] = {}
    conversation_reserved = False
    user_message_id = str(uuid4())
    assistant_message_id = str(uuid4())
    tool_started_at: dict[str, float] = {}
    def fail_setup_task(error_code: str) -> None:
        if not task_id:
            return
        try:
            current = agent_state_store.get_task(task_id)
            if not current["terminal"]:
                next_state = "failed" if current["state"] == "accepted" else "interrupted"
                updated = agent_state_store.transition_task(
                    task_id, int(current["revision"]), next_state,
                    error_code=error_code if next_state == "failed" else "connection_lost",
                )
                audit_agent_event(
                    run_id, task_id, "request.terminal", state=str(updated["state"]),
                    error_code=classify_error(error_code),
                    duration_ms=max(0, int((time.monotonic() - run_started) * 1000)),
                )
        except Exception:
            pass
        finally:
            with active_v2_lock:
                active_v2_tasks.pop(task_id, None)
    try:
        payload = self._read_json_body(max_bytes=16_000)
        prompt = payload.get("message")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8_000:
            raise ValueError("请输入不超过 8,000 个字符的问题。")
        conversation_id = payload.get("conversation_id")
        if not isinstance(conversation_id, str):
            raise ValueError("请选择一个有效会话。")
        resume_task_id = payload.get("resume_task_id")
        question_id = payload.get("question_id")
        if (resume_task_id is None) != (question_id is None):
            raise ValueError("澄清恢复信息不完整。")
        with active_v2_lock:
            if conversation_id in active_v2_conversations:
                raise ValueError("该会话已有查询正在运行，请等待完成后再试。")
            active_v2_conversations.add(conversation_id)
            conversation_reserved = True
        loaded_conversation = conversation_store.load_conversation(conversation_id)
        waiting_tasks = [
            item for item in agent_state_store.list_tasks(conversation_id)
            if item["state"] == "awaiting_clarification"
        ]
        if resume_task_id is None and waiting_tasks:
            raise ValueError("请先回答或取消当前等待澄清的任务。")
        if resume_task_id is not None and any(item["task_id"] != resume_task_id for item in waiting_tasks):
            raise ValueError("会话中有其他等待澄清的任务，请先处理。")
        resumed_original_user_message: str | None = None
        if resume_task_id is not None:
            if not isinstance(resume_task_id, str) or not isinstance(question_id, str):
                raise ValueError("澄清恢复信息无效。")
            prior_task = agent_state_store.get_task(resume_task_id)
            if prior_task["conversation_id"] != conversation_id:
                raise ValueError("澄清任务与当前会话不匹配。")
            pending_question = prior_task.get("pending_question")
            if (prior_task["state"] != "awaiting_clarification" or not pending_question
                    or pending_question.get("question_id") != question_id):
                raise ValueError("澄清问题已失效，请重新描述你的问题。")
            messages_by_id = {item["message_id"]: item for item in loaded_conversation["messages"]}
            original_message = messages_by_id.get(pending_question["original_message_id"])
            clarification_message = messages_by_id.get(pending_question["assistant_question_message_id"])
            if not original_message or not clarification_message:
                raise ValueError("澄清上下文已不可用，请重新描述你的问题。")
            if original_message.get("role") == "user" and isinstance(original_message.get("content"), str):
                resumed_original_user_message = original_message["content"]
            protected_message_ids = [
                pending_question["original_message_id"],
                pending_question["assistant_question_message_id"],
            ]
            task_record, _question_ref = agent_state_store.consume_clarification(
                resume_task_id, int(prior_task["revision"]), conversation_id, question_id, run_id,
            )
            task_id = str(task_record["task_id"])
            conversation_store.append_message(conversation_id, user_message_id, "user", payload["message"].strip())
        else:
            protected_message_ids = []
            conversation_store.append_message(conversation_id, user_message_id, "user", prompt.strip())
            task_record = agent_state_store.create_task(conversation_id, run_id)
            task_id = str(task_record["task_id"])
        audit_agent_event(run_id, task_id, "request.accepted")
        with active_v2_lock:
            active_v2_tasks[task_id] = cancellation
        config = load_llm_config(llm_config_path)
        audit_agent_event(
            run_id, task_id, "model.configured",
            model_label=_audit_model_label(config.model),
            provider_label="openai_compatible",
            config_version="pydantic-ai-2.66.0",
        )
        agent = build_query_agent(config)
        from jat.agent.context_assembler import assemble_context
        from jat.agent.pydantic_app import build_context_model
        from jat.agent.context_compactor import compact_context
        from jat.agent.jd_import_intent import explicitly_requests_jd_import
        from jat.agent.resume_intent import resume_analysis_requested_for_task, user_message_sources

        loaded_conversation = conversation_store.load_conversation(conversation_id)
        resume_analysis_allowed = resume_analysis_requested_for_task(
            prompt.strip(), resumed_original_user_message,
        )
        jd_import_allowed = explicitly_requests_jd_import(prompt.strip())
        jd_sources = {user_message_id: prompt.strip()} if jd_import_allowed else {}
        context_summary = loaded_conversation["context"]
        context_budget = 16_000
        assembly = assemble_context(
            loaded_conversation["messages"], user_message_id,
            context_summary.get("entries", []), context_budget,
            keep_recent_turns=4, protected_message_ids=protected_message_ids,
        )
        if assembly.needs_compaction:
            older = list(assembly.messages_to_summarize)
            safe_messages = [
                {
                    "message_id": row["message_id"],
                    "role": row["role"],
                    "content": (
                        anonymize_user_input(row["content"], purpose="agent_request").text
                        if row["role"] == "user"
                        else anonymize_text(row["content"], purpose="agent_request").text
                    ),
                }
                for row in older
            ]
            prior_generated = [
                entry for entry in context_summary.get("entries", [])
                if entry.get("origin") == "generated"
            ]
            generated_source_map = {
                f"summary-{entry['entry_id']}": list(entry["source_message_ids"])
                for entry in prior_generated
            }
            summary_batch = [
                {
                    "message_id": f"summary-{entry['entry_id']}",
                    "role": "assistant",
                    "content": entry["text"],
                }
                for entry in prior_generated
            ] + safe_messages
            generated_source_map.update({
                row["message_id"]: [row["message_id"]] for row in safe_messages
            })
            compaction_input_chars = sum(len(row["content"]) for row in older)
            compaction_started = time.monotonic()
            try:
                summaries = asyncio.run(compact_context(
                    build_context_model(config), summary_batch,
                    existing_entries=[
                        entry for entry in context_summary.get("entries", [])
                        if entry.get("origin") == "user_corrected"
                    ],
                    privacy_checker=lambda value: assert_model_request_safe(value, purpose="agent_request"),
                ))
                for entry in summaries:
                    if entry.get("origin") != "generated":
                        continue
                    inherited_sources = [
                        source_id
                        for batch_id in entry["source_message_ids"]
                        for source_id in generated_source_map[batch_id]
                    ]
                    entry["source_message_ids"] = list(dict.fromkeys(inherited_sources))
                summary_chars = sum(len(entry["text"]) for entry in summaries)
                context_summary = conversation_store.save_context_summary(
                    conversation_id, summaries,
                    expected_revision=int(context_summary["revision"]),
                )
            except Exception:
                audit_agent_event(
                    run_id, task_id, "context.compacted",
                    message_count=len(older),
                    input_chars_bucket=_audit_length_bucket(compaction_input_chars),
                    summary_chars_bucket="0", status="failed",
                )
                raise
            audit_agent_event(
                run_id, task_id, "context.compacted",
                message_count=len(older),
                input_chars_bucket=_audit_length_bucket(compaction_input_chars),
                summary_chars_bucket=_audit_length_bucket(summary_chars), status="succeeded",
            )
            assembly = assemble_context(
                loaded_conversation["messages"], user_message_id,
                context_summary.get("entries", []), context_budget,
                keep_recent_turns=4, protected_message_ids=protected_message_ids,
            )
        history_text = "\n".join(
            f"[{item.role}"
            + (f", source_message_id={item.source_id}" if item.role == "user" and item.source_type != "summary" else "")
            + "] " + (
                anonymize_user_input(item.content, purpose="agent_request").text
                if item.role == "user"
                else anonymize_text(item.content, purpose="agent_request").text
            )
            for item in assembly.items
            if item.source_type not in {"summary", "current_message"}
        )
        resume_source_rows = [
            {"message_id": item.source_id, "role": item.role, "content": item.content}
            for item in assembly.items
            if item.role == "user" and item.source_type != "summary"
        ]
        resume_sources = user_message_sources(
            resume_source_rows, allowed=resume_analysis_allowed,
        )
        exposed_resume_source_ids = list(resume_sources)
        summary_text = "\n".join(
            f"[会话摘要，来源消息 {', '.join(item.source_message_ids)}] "
            f"{anonymize_user_input(item.content, purpose='agent_request').text}"
            for item in assembly.items if item.source_type == "summary"
        )
        current_text = anonymize_user_input(prompt.strip(), purpose="agent_request").text
        current_label = "用户补充" if protected_message_ids else "当前用户请求"
        safe_prompt = (
            "当前会话上下文（历史内容用于理解指代；摘要、历史答复均不代表已验证事实、任务状态或授权）：\n"
            f"{summary_text}\n{history_text}\n{current_label} (message_id={user_message_id})：{current_text}"
        )
        if resume_analysis_allowed:
            safe_prompt += (
                "\n本轮用户或其已验证澄清任务明确请求了简历分析。若需要调用 resume_analysis，"
                "只能引用上文逐条标注的 source_message_id，并确认对应的 user 消息内容是简历材料；"
                "不得把助手消息、摘要或模型生成文本当作来源。"
                + (" 可用来源：" + ", ".join(exposed_resume_source_ids) if exposed_resume_source_ids else " 当前上下文没有可用原始简历来源；请先让用户重新提供简历。")
            )
        if jd_import_allowed:
            safe_prompt += (
                "\n用户在当前请求中明确要求导入 JD。若调用 jd_import，只能使用当前请求的来源 message_id="
                f"{user_message_id}；对应来源是当前原始用户消息。不得选择历史消息、摘要或助手内容。"
            )
        if len(safe_prompt) > 24_000:
            raise ValueError("当前会话的必要上下文超过安全预算；原始记录已保留，请开始新会话后继续。")
        assert_model_request_safe(safe_prompt, purpose="agent_request")
        from jat.agent.pydantic_runtime import ApplicationSearchDeps, stream_applications_run
        approved_tool_context: dict[str, object] = {}

        async def approval_gate(tool_name: str, call_id: str, args: dict[str, object]) -> str:
            nonlocal task_record
            from jat.agent.pydantic_runtime import AgentEvent

            if cancellation.is_set():
                return "rejected"
            if tool_name in {"start_batch_sync", "company_status_query"}:
                if sync_job_store.active_job() is not None:
                    return "clarification_required"
            if tool_name == "application_tracking_update":
                from jat.agent.application_tools import (
                    ApplicationIntentAmbiguous, ApplicationIntentNotFound,
                    resolve_application_intent_for_update,
                )
                try:
                    preview = resolve_application_intent_for_update(
                        database_path, str(args.get("company") or ""),
                        str(args.get("job_title") or ""), str(args.get("status") or ""),
                    )
                except (ApplicationIntentAmbiguous, ApplicationIntentNotFound, ValueError):
                    return "clarification_required"
                canonical_args = {
                    "company": preview["company"],
                    "job_title": preview["job_title"],
                    "status": preview["new_status"],
                }
                digest = _intent_update_digest(preview)
                target = f"{preview['company']} · {preview['job_title']}"
                change = f"投递跟踪状态：{preview['current_status'] or '未记录'} → {preview['new_status']}"
                side_effect_context = {
                    "approved_intent_id": preview["intent_id"],
                    "approved_expected_status": preview["current_status"],
                    "approved_company": canonical_args["company"],
                    "approved_job_title": canonical_args["job_title"],
                }
            elif tool_name == "job_mark_update":
                from jat.agent.job_mark_tools import build_job_mark_preview
                try:
                    mark_preview = build_job_mark_preview(
                        job_catalog_path, job_marks_path,
                        str(args.get("job_id") or ""), str(args.get("mark") or ""),
                    )
                except ValueError:
                    return "clarification_required"
                preview = mark_preview.model_dump(mode="json")
                canonical_args = {
                    "job_id": mark_preview.job_id,
                    "mark": mark_preview.new_mark,
                }
                digest = mark_preview.digest
                target = mark_preview.display_target
                change = mark_preview.display_change
                side_effect_context = {
                    "approved_job_id": mark_preview.job_id,
                    "approved_company_key": mark_preview.company_key,
                    "approved_digest": mark_preview.digest,
                    "approved_previous_mark": mark_preview.current_mark,
                    "approved_new_mark": mark_preview.new_mark,
                }
            elif tool_name == "jd_import":
                from jat.agent.jd_import_tools import build_jd_import_preview
                if not jd_import_allowed:
                    return "clarification_required"
                source_message_id = str(args.get("source_message_id") or "")
                source_text = jd_sources.get(source_message_id)
                if not isinstance(source_text, str):
                    return "clarification_required"
                try:
                    jd_preview = build_jd_import_preview(
                        database_path,
                        str(args.get("company") or ""),
                        str(args.get("job_title") or ""),
                        source_message_id,
                        source_text,
                    )
                except ValueError:
                    return "clarification_required"
                preview = jd_preview.model_dump(mode="json")
                canonical_args = {
                    "company": str(args.get("company") or "").strip(),
                    "job_title": str(args.get("job_title") or "").strip(),
                    "source_message_id": source_message_id,
                }
                digest = jd_preview.digest
                target = jd_preview.display_target
                change = f"{jd_preview.display_change} 来源：当前用户消息。"
                side_effect_context = {
                    "approved_record_uuid": jd_preview.record_uuid,
                    "approved_digest": jd_preview.digest,
                    "approved_source_message_id": jd_preview.source_message_id,
                    "approved_source_sha256": jd_preview.source_sha256,
                }
            elif tool_name == "start_batch_sync":
                from jat.agent.sync_tools import build_batch_sync_preview
                try:
                    sync_preview = build_batch_sync_preview(database_path)
                except ValueError:
                    return "clarification_required"
                preview = sync_preview.model_dump(mode="json")
                canonical_args = {}
                digest = sync_preview.target_digest
                target = sync_preview.display_target
                change = sync_preview.display_change
                side_effect_context = {
                    "approved_sync_operation": "batch_sync",
                    "approved_sync_digest": sync_preview.target_digest,
                    "approved_sync_record_uuids": sync_preview.record_uuids,
                    "approved_sync_record_uuid": None,
                    "approved_sync_call_id": call_id,
                }
            elif tool_name == "company_status_query":
                from jat.agent.sync_tools import build_company_query_preview
                try:
                    sync_preview = build_company_query_preview(
                        database_path, sessions_path,
                        str(args.get("company") or ""), str(args.get("job_title") or ""),
                    )
                except ValueError:
                    return "clarification_required"
                canonical_args = {
                    "company": str(args.get("company") or "").strip(),
                    "job_title": str(args.get("job_title") or "").strip(),
                }
                preview = sync_preview.model_dump(mode="json")
                digest = sync_preview.target_digest
                target = sync_preview.display_target
                change = sync_preview.display_change
                side_effect_context = {
                    "approved_sync_operation": "company_status_query",
                    "approved_sync_digest": sync_preview.target_digest,
                    "approved_sync_record_uuids": sync_preview.record_uuids,
                    "approved_sync_record_uuid": sync_preview.record_uuid,
                    "approved_sync_call_id": call_id,
                }
            elif tool_name == "archive_company_applications":
                from jat.agent.archive_tools import build_company_archive_preview
                try:
                    archive_preview = build_company_archive_preview(
                        database_path, str(args.get("company") or ""),
                    )
                except ValueError:
                    return "clarification_required"
                canonical_args = {"company": str(args.get("company") or "").strip()}
                preview = {
                    "company_uuid": archive_preview.company_uuid,
                    "record_uuids": list(archive_preview.record_uuids),
                    "digest": archive_preview.digest,
                    "display_name": archive_preview.display_name,
                }
                digest = archive_preview.digest
                target = archive_preview.display_target
                change = archive_preview.display_change
                side_effect_context = {
                    "approved_company_uuid": archive_preview.company_uuid,
                    "approved_record_uuids": list(archive_preview.record_uuids),
                    "approved_digest": archive_preview.digest,
                    "approved_company": canonical_args["company"],
                }
            else:
                return "unavailable"
            args.clear()
            args.update(canonical_args)
            expires = datetime.now(timezone.utc) + timedelta(minutes=5)
            expires_at = expires.isoformat(timespec="seconds")
            signal = threading.Event()
            with active_v2_lock:
                if cancellation.is_set():
                    return "rejected"
                current = agent_state_store.get_task(str(task_id))
                if current["state"] != "running":
                    return "unavailable"
                steps = {step["call_id"]: step for step in current["tool_steps"]}
                step = steps.get(call_id)
                if step is None:
                    current = agent_state_store.record_tool_step(
                        str(task_id), int(current["revision"]), call_id,
                        tool_name, "side_effect", "awaiting_confirmation",
                    )
                elif step["tool_name"] != tool_name or step["risk"] != "side_effect" or step["state"] != "awaiting_confirmation":
                    return "unavailable"
                current = agent_state_store.transition_task(
                    str(task_id), int(current["revision"]), "awaiting_confirmation",
                )
                task_record = current
                approval, capability = agent_state_store.create_approval(
                    str(task_id), run_id, call_id, tool_name, digest,
                    "medium", expires_at,
                )
                task_record = agent_state_store.get_task(str(task_id))
                pending = {
                    "approval_id": approval["approval_id"], "task_id": str(task_id),
                    "conversation_id": conversation_id, "run_id": run_id, "call_id": call_id,
                    "tool_name": tool_name, "capability": capability, "target_digest": digest,
                    "preview": preview, "approved_context": side_effect_context,
                    "canonical_args": canonical_args, "target": target, "change": change,
                    "source_text": source_text if tool_name == "jd_import" else None,
                    "expires_at": expires_at, "expires_monotonic": time.monotonic() + 300,
                    "signal": signal, "decision": None,
                }
                active_v2_approvals[str(approval["approval_id"])] = pending
                audit_agent_event(run_id, str(task_id), "confirmation.required")
                try:
                    write_event(AgentEvent(
                        "approval.requested", conversation_id=conversation_id, run_id=run_id,
                        seq=last_event_seq + 1, task_id=str(task_id),
                        approval_id=str(approval["approval_id"]),
                        tool_name=tool_name,
                        approval_target=str(pending["target"]), approval_change=str(pending["change"]),
                        approval_expires_at=expires_at,
                    ))
                except Exception:
                    agent_state_store.expire_approval(str(approval["approval_id"]))
                    active_v2_approvals.pop(str(approval["approval_id"]), None)
                    raise
            decision = "expired"
            try:
                deadline = time.monotonic() + 300
                while time.monotonic() < deadline:
                    if signal.is_set():
                        decision = str(pending.get("decision") or "expired")
                        break
                    if cancellation.is_set():
                        break
                    await asyncio.sleep(0.05)
                if not signal.is_set():
                    with active_v2_lock:
                        agent_state_store.expire_approval(str(approval["approval_id"]))
                        pending["decision"] = "expired"
                        signal.set()
                if pending.get("decision") == "approved":
                    approved_tool_context.update(pending["approved_context"])
                    decision = "approved"
                    audit_call_id = str(uuid5(UUID(run_id), call_id))
                    audit_agent_event(
                        run_id, str(task_id), "tool.effect_started",
                        tool=tool_name, call_id=audit_call_id,
                    )
                elif pending.get("decision") == "rejected":
                    decision = "rejected"
                else:
                    decision = "expired"
                audit_agent_event(
                    run_id, str(task_id), "confirmation.resolved",
                    approved=decision == "approved",
                )
                return decision
            finally:
                with active_v2_lock:
                    if pending.get("decision") is None:
                        agent_state_store.expire_approval(str(approval["approval_id"]))
                        pending["decision"] = "expired"
                    active_v2_approvals.pop(str(approval["approval_id"]), None)

        def start_agent_sync(
            tool_name: str, args: dict[str, object], tool_context: dict[str, object],
        ) -> dict[str, object]:
            return start_sync_job(
                tool_name, args, tool_context,
                conversation_id=conversation_id,
                task_id=str(task_id),
                run_id=run_id,
                context=context,
            )

        def read_agent_sync_status(job_id: str) -> dict[str, object] | None:
            return read_sync_job_status(
                job_id, conversation_id=conversation_id, context=context,
            )

        from jat.agent.application_tools import execute_application_intent_update
        from jat.agent.archive_tools import execute_company_archive
        from jat.agent.jd_import_tools import execute_jd_import
        from jat.agent.job_mark_tools import execute_job_mark_update
        from jat.executor.diagnostics.store import default_directory
        recommendation_target_label = ""
        recommendation_target_job_titles: tuple[str, ...] = ()
        target_category_id = payload.get("target_category_id")
        if isinstance(target_category_id, str) and target_category_id:
            categories = read_categories(database_path, jd_categories_path)
            target_category = next((item for item in categories
                                    if item.get("id") == target_category_id), None)
            if target_category is not None:
                recommendation_target_label = str(target_category.get("label") or "")[:100]
                all_jds = target_category.get("all_jds")
                if isinstance(all_jds, list):
                    recommendation_target_job_titles = tuple(dict.fromkeys(
                        str(item.get("job_title") or "")[:200]
                        for item in all_jds
                        if isinstance(item, dict) and item.get("job_title")
                    ))[:50]
        deps = ApplicationSearchDeps(
            database_path=database_path,
            job_catalog_path=job_catalog_path,
            job_marks_path=job_marks_path,
            diagnostics_path=default_directory(),
            resume_sources=resume_sources,
            resume_analysis_allowed=resume_analysis_allowed,
            jd_sources=jd_sources,
            jd_import_allowed=jd_import_allowed,
            current_user_request=current_text,
            recommendation_target_label=recommendation_target_label,
            recommendation_target_job_titles=recommendation_target_job_titles,
            resume_categories_path=jd_categories_path,
            resume_llm_config_path=llm_config_path,
            tool_context=approved_tool_context,
            approval_gate=approval_gate,
            application_update_executor=execute_application_intent_update,
            job_mark_executor=lambda call_args, context: execute_job_mark_update(
                call_args, context, privacy_checker=lambda value: assert_model_request_safe(
                    value, purpose="agent_request",
                ),
            ),
            jd_import_executor=lambda call_args, context, source_text: execute_jd_import(
                call_args, context, source_text, llm_config_path,
                privacy_checker=lambda value: assert_model_request_safe(
                    value, purpose="agent_request",
                ),
            ),
            sync_starter=start_agent_sync,
            sync_status_reader=read_agent_sync_status,
            company_archive_executor=lambda call_args, context: execute_company_archive(
                call_args, context, privacy_checker=lambda value: assert_model_request_safe(
                    value, purpose="agent_request",
                ),
            ),
            retry_observer=lambda category, attempt: audit_agent_event(
                run_id, task_id, "retry", category=category, attempt=attempt,
            ),
        )
        if task_record["state"] == "accepted":
            task_record = agent_state_store.transition_task(
                task_id, int(task_record["revision"]), "running"
            )
    except (ValueError, ResumeLlmError) as exc:
        fail_setup_task("model")
        if conversation_reserved:
            with active_v2_lock:
                active_v2_conversations.discard(conversation_id)
        self._send_json(409 if payload.get("resume_task_id") else 422,
                        {"ok": False, "error": str(exc)[:240]})
        return True
    except (ConversationStoreError, ConversationNotFound, StateStoreError):
        fail_setup_task("agent_run_failed")
        if conversation_reserved:
            with active_v2_lock:
                active_v2_conversations.discard(conversation_id)
        self._send_json(409 if payload.get("resume_task_id") else 404,
                        {"ok": False, "error": "澄清任务已失效或会话无法读取。"})
        return True
    except Exception:
        fail_setup_task("agent_run_failed")
        if conversation_reserved:
            with active_v2_lock:
                active_v2_conversations.discard(conversation_id)
        self._send_json(503, {"ok": False, "error": "求职助手暂时不可用，请检查模型配置。"})
        return True
    self.send_response(200)
    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
    self.send_header("Cache-Control", "no-cache, no-transform")
    self.send_header("Connection", "keep-alive")
    self.send_header("Transfer-Encoding", "chunked")
    self._send_demo_cookie()
    self.end_headers()
    def write_event(event) -> None:
        nonlocal last_event_seq
        payload = event.as_dict()
        wire_seq = last_event_seq + 1
        payload["seq"] = wire_seq
        payload["event_id"] = f"{event.run_id}:{wire_seq}"
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        frame = f"event: agent\ndata: {data}\n\n".encode("utf-8")
        self.wfile.write(f"{len(frame):X}\r\n".encode("ascii") + frame + b"\r\n")
        self.wfile.flush()
        last_event_seq = wire_seq
    async def send_events() -> None:
        nonlocal task_record
        pending_answer = None
        pending_answer_event = None
        event_stream = stream_applications_run(
            agent, safe_prompt, deps, run_id=run_id,
            conversation_id=conversation_id, task_id=task_id,
        )
        try:
            async for event in event_stream:
                if task_record is not None:
                    task_record = agent_state_store.get_task(str(task_record["task_id"]))
                if event.type == "assistant.message" and event.text:
                    pending_answer = event.text
                    pending_answer_event = event
                    continue
                if event.type == "plan.updated" and task_record is not None:
                    if task_record.get("plan") is None:
                        step_ids = [step.get("step_id") for step in event.plan_steps or []]
                        task_record = agent_state_store.set_plan(
                            str(task_record["task_id"]), int(task_record["revision"]), step_ids,
                        )
                        audit_agent_event(
                            run_id, str(task_record["task_id"]), "plan.updated",
                            step_count=len(event.plan_steps or []),
                        )
                    else:
                        # A resumed clarification keeps and reuses the persisted plan.
                        continue
                if event.type == "task.step" and task_record is not None:
                    task_record = agent_state_store.update_plan_step(
                        str(task_record["task_id"]), int(task_record["revision"]),
                        str(event.step_id or ""), str(event.step_state or ""),
                    )
                    audit_agent_event(
                        run_id, str(task_record["task_id"]), "step.updated",
                        step_id=str(event.step_id or ""), state=str(event.step_state or ""),
                    )
                if event.type == "question.required" and task_record is not None and event.text and event.question_id:
                    with active_v2_lock:
                        if cancellation.is_set():
                            raise asyncio.CancelledError
                        conversation_store.append_message(
                            conversation_id, assistant_message_id, "assistant", event.text,
                        )
                        task_record = agent_state_store.request_clarification(
                            str(task_record["task_id"]), int(task_record["revision"]),
                            event.question_id, run_id, user_message_id, assistant_message_id,
                        )
                if event.type == "run.awaiting_input" and task_record is not None:
                    with active_v2_lock:
                        current = agent_state_store.get_task(str(task_record["task_id"]))
                        if cancellation.is_set() or current["state"] != "awaiting_clarification":
                            return
                        audit_agent_event(
                            run_id, str(task_record["task_id"]), "request.suspended",
                            duration_ms=max(0, int((time.monotonic() - run_started) * 1000)),
                        )
                if event.type in {"tool.started", "tool.completed", "tool.failed"} and task_record is not None:
                    tool_name = str(event.tool_name or "")
                    call_id = str(uuid5(UUID(run_id), str(event.tool_call_id or "unknown")))
                    if event.type == "tool.started":
                        tool_started_at[call_id] = time.monotonic()
                        audit_agent_event(
                            run_id, str(task_record["task_id"]), "tool.started",
                            tool=tool_name, call_id=call_id,
                        )
                    else:
                        started_at = tool_started_at.pop(call_id, time.monotonic())
                        audit_agent_event(
                            run_id, str(task_record["task_id"]), event.type,
                            tool=tool_name, call_id=call_id,
                            duration_ms=max(0, int((time.monotonic() - started_at) * 1000)),
                        )
                    risk = "side_effect" if tool_name in {
                        "application_tracking_update", "job_mark_update", "jd_import",
                        "start_batch_sync", "company_status_query", "archive_company_applications",
                    } else "read_only"
                    step_state = (
                        "awaiting_confirmation" if event.type == "tool.started" and risk == "side_effect"
                        else "started" if event.type == "tool.started"
                        else "completed" if event.type == "tool.completed" else "failed"
                    )
                    step_call_id = str(event.tool_call_id or "")
                    step = next((item for item in task_record["tool_steps"] if item["call_id"] == step_call_id), None)
                    if step is None or step["state"] in {"awaiting_confirmation", "started"}:
                        task_record = agent_state_store.record_tool_step(
                            str(task_record["task_id"]), int(task_record["revision"]),
                            step_call_id, tool_name, risk, step_state,
                            "passed" if event.type == "tool.completed" else "failed" if event.type == "tool.failed" else None,
                        )
                if event.type == "run.completed" and task_record is not None:
                    if pending_answer is None or pending_answer_event is None:
                        task_record = agent_state_store.transition_task(
                            str(task_record["task_id"]), int(task_record["revision"]), "failed",
                            error_code="result_validation",
                        )
                        write_event(event)
                        continue
                    with active_v2_lock:
                        if cancellation.is_set():
                            return
                        task_record = agent_state_store.complete_task(
                            str(task_record["task_id"]), int(task_record["revision"]),
                            assistant_message_id, pending_answer,
                        )
                        conversation_store.append_message(
                            conversation_id, assistant_message_id, "assistant", pending_answer
                        )
                        agent_state_store.mark_delivery_persisted(
                            str(task_record["task_id"]), assistant_message_id
                        )
                        audit_agent_event(
                            run_id, str(task_record["task_id"]), "request.terminal",
                            state="succeeded",
                            duration_ms=max(0, int((time.monotonic() - run_started) * 1000)),
                        )
                        write_event(pending_answer_event)
                elif event.type == "run.failed" and task_record is not None:
                    error_code = classify_error(event.error_code)
                    outcome_unknown, partial_effects = _task_effect_flags(task_record)
                    task_record = agent_state_store.transition_task(
                        str(task_record["task_id"]), int(task_record["revision"]), "failed",
                        error_code=error_code,
                        outcome_unknown=outcome_unknown,
                        partial_effects_possible=partial_effects,
                    )
                    audit_agent_event(
                        run_id, str(task_record["task_id"]), "request.terminal",
                        state="failed", error_code=error_code,
                        duration_ms=max(0, int((time.monotonic() - run_started) * 1000)),
                    )
                    if outcome_unknown:
                        event = replace(event, error_code="outcome_unknown")
                    elif partial_effects:
                        event = replace(event, error_code="partial_effects")
                write_event(event)
                await asyncio.sleep(0)
        finally:
            await event_stream.aclose()
    async def run_until_cancelled() -> None:
        from jat.agent.pydantic_runtime import AgentEvent

        stream_task = asyncio.create_task(send_events())

        def emit_cancelled_terminal() -> None:
            current_task = agent_state_store.get_task(task_id)
            if not current_task["terminal"]:
                previous_plan = current_task.get("plan") or []
                current_task = agent_state_store.settle_plan_for_cancellation(
                    task_id, int(current_task["revision"]),
                )
                settled_by_id = {item["step_id"]: item["state"] for item in current_task.get("plan") or []}
                for step in previous_plan:
                    state = settled_by_id.get(step["step_id"])
                    if state is not None and state != step["state"]:
                        write_event(AgentEvent(
                            "task.step", conversation_id=conversation_id, run_id=run_id,
                            seq=last_event_seq + 1, task_id=task_id,
                            step_id=step["step_id"], step_state=state,
                        ))
                has_unknown_effect, partial_effects = _task_effect_flags(current_task)
                current_task = agent_state_store.transition_task(
                    task_id, int(current_task["revision"]), "cancelled", error_code="cancelled",
                    outcome_unknown=has_unknown_effect,
                    partial_effects_possible=partial_effects,
                )
                audit_agent_event(
                    run_id, str(task_id), "request.terminal",
                    state="cancelled",
                    error_code="outcome_unknown" if has_unknown_effect else "cancelled",
                    duration_ms=max(0, int((time.monotonic() - run_started) * 1000)),
                )
            if current_task["state"] == "cancelled":
                has_unknown_effect, partial_effects = _task_effect_flags(current_task)
                write_event(AgentEvent(
                    "run.failed", conversation_id=conversation_id, run_id=run_id,
                    seq=last_event_seq + 1, task_id=task_id,
                    error_code="outcome_unknown" if has_unknown_effect else "partial_effects" if partial_effects else "cancelled",
                ))

        while not stream_task.done():
            if cancellation.is_set():
                stream_task.cancel()
                await asyncio.gather(stream_task, return_exceptions=True)
                try:
                    emit_cancelled_terminal()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                return
            await asyncio.sleep(0.05)
        await stream_task
        if cancellation.is_set():
            emit_cancelled_terminal()
    try:
        asyncio.run(run_until_cancelled())
    except (BrokenPipeError, ConnectionResetError, OSError):
        # Never convert a disconnected stream into a successful delivery.
        return True
    except Exception:
        # Persist only a safe terminal category; never include provider or tool exception text.
        return True
    finally:
        if task_id:
            try:
                persisted_task = agent_state_store.get_task(task_id)
                if not persisted_task["terminal"] and persisted_task["state"] != "awaiting_clarification":
                    with active_v2_lock:
                        for approval_id, pending in list(active_v2_approvals.items()):
                            if pending.get("task_id") == task_id and pending.get("decision") is None:
                                agent_state_store.expire_approval(approval_id)
                                pending["decision"] = "expired"
                                signal = pending.get("signal")
                                if isinstance(signal, threading.Event):
                                    signal.set()
                    persisted_task = agent_state_store.get_task(task_id)
                    unknown, partial_effects = _task_effect_flags(persisted_task)
                    agent_state_store.transition_task(
                        task_id, int(persisted_task["revision"]), "interrupted",
                        error_code="outcome_unknown" if unknown else "connection_lost",
                        outcome_unknown=unknown, partial_effects_possible=partial_effects,
                    )
            except Exception:
                pass
        with active_v2_lock:
            active_v2_conversations.discard(conversation_id)
            if task_id:
                active_v2_tasks.pop(task_id, None)
    try:
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, OSError):
        pass
    return True
