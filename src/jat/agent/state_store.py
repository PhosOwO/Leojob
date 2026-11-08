"""Versioned, local file storage for Agent tasks and one-shot approvals."""
from __future__ import annotations

import json
import os
import re
import tempfile
import stat
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from jat.agent.file_store import (
    MAX_MESSAGE_CHARS, ConversationFileStore, ConversationNotFound, _atomic_replace, _valid_conversation_id,
)

TASK_SCHEMA = 4
MAX_TASK_FILE_BYTES = 1_000_000
MAX_TOOL_STEPS = 500
MAX_APPROVALS = 100
STATES = {"accepted", "running", "awaiting_confirmation", "awaiting_clarification", "succeeded", "failed", "cancelled", "interrupted"}
TRANSITIONS = {
    "accepted": {"running", "failed", "cancelled", "interrupted"},
    "running": {"awaiting_confirmation", "awaiting_clarification", "succeeded", "failed", "cancelled", "interrupted"},
    "awaiting_confirmation": {"running", "failed", "cancelled", "interrupted"},
    "awaiting_clarification": {"cancelled", "failed", "interrupted"},
}
_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_ERROR_CODES = {"model", "network", "parameter", "tool", "privacy", "approval", "result_validation",
                "approval_rejected", "approval_expired", "approval_unavailable", "clarification_required",
                "cancelled", "outcome_unknown", "connection_lost", "agent_run_failed"}
_VALIDATIONS = {"passed", "failed", "not_required", "unknown"}


class StateStoreError(RuntimeError): pass
class StateNotFound(StateStoreError): pass
class RevisionConflict(StateStoreError): pass
class InvalidTransition(StateStoreError): pass
class ApprovalRejected(StateStoreError): pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _keys_are(item: object, required: set[str], allowed: set[str]) -> bool:
    return isinstance(item, dict) and required.issubset(item) and set(item).issubset(allowed)


def _plan_is_successfully_settled(plan: list[dict[str, Any]] | None) -> bool:
    if plan is None:
        return True
    ids = [item.get("step_id") for item in plan]
    states = [item.get("state") for item in plan]
    if ids == ["search_applications", "summarize_verified_records"]:
        return states == ["completed", "completed"]
    if ids == ["recommend_jobs", "read_recommended_job_detail", "summarize_verified_results"]:
        return states in (["completed", "completed", "completed"], ["completed", "skipped", "completed"])
    return False


class ActiveApproval:
    """Process-local capability; never serialize or reconstruct from task JSON."""
    __slots__ = ("approval_id", "task_id", "run_id", "call_id", "target_digest", "_nonce")
    def __init__(self, approval_id: str, task_id: str, run_id: str, call_id: str, target_digest: str, key: object) -> None:
        self.approval_id, self.task_id, self.run_id = approval_id, task_id, run_id
        self.call_id, self.target_digest, self._nonce = call_id, target_digest, key


class AgentStateStore:
    """Task files share the conversation store's root lease and synchronization lock."""
    def __init__(self, conversations: ConversationFileStore) -> None:
        self.conversations = conversations
        self.root = conversations.root / "tasks"
        self._capability_key = object()
        self._capabilities: dict[str, ActiveApproval] = {}
        self._lock = threading.RLock()
        with conversations._thread_lock:
            self.root.mkdir(exist_ok=True)
            info = self.root.lstat()
            if (self.root.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400
                    or not stat.S_ISDIR(info.st_mode)):
                raise StateStoreError("任务存储目录不安全。")
            if os.name != "nt": self.root.chmod(0o700)

    def _path(self, task_id: str) -> Path:
        if not isinstance(task_id, str) or not _ID.fullmatch(task_id): raise ValueError("任务标识无效。")
        return self.root / f"{task_id}.json"

    def _read(self, task_id: str) -> dict[str, Any]:
        path = self._path(task_id)
        try:
            info = path.lstat()
            if (path.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400
                    or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_TASK_FILE_BYTES):
                raise StateStoreError("任务文件不安全。")
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("schema_version") in {1, 2, 3}:
                old_version = data["schema_version"]
                legacy_keys = {"schema_version", "task_id", "conversation_id", "run_id", "revision", "state",
                               "started_at", "updated_at", "error_code", "outcome_unknown",
                               "partial_effects_possible", "terminal", "tool_steps", "approvals"}
                if old_version == 1:
                    if set(data) != legacy_keys:
                        raise ValueError
                    data = {**data, "schema_version": TASK_SCHEMA, "delivery_message_id": None, "delivery_text": None,
                            "pending_question": None, "plan": None}
                else:
                    version_two_keys = legacy_keys | {"delivery_message_id", "delivery_text"}
                    version_three_keys = version_two_keys | {"pending_question"}
                    expected_keys = version_two_keys if old_version == 2 else version_three_keys
                    if set(data) != expected_keys:
                        raise ValueError
                    data = {**data, "schema_version": TASK_SCHEMA,
                            "pending_question": None if old_version == 2 else data["pending_question"],
                            "plan": None}
                if not self._valid_task(data, task_id):
                    raise ValueError
                # Pending approvals are never capabilities after restart; recovery expires them.
                self._write(data)
            if not self._valid_task(data, task_id):
                raise ValueError
            return data
        except FileNotFoundError: raise StateNotFound("任务不存在。") from None
        except (OSError, ValueError, json.JSONDecodeError): raise StateStoreError("任务记录损坏。") from None

    @staticmethod
    def _valid_task(data: object, task_id: str) -> bool:
        task_keys = {"schema_version", "task_id", "conversation_id", "run_id", "revision", "state", "started_at",
                     "updated_at", "error_code", "outcome_unknown", "partial_effects_possible", "terminal", "tool_steps",
                     "approvals", "delivery_message_id", "delivery_text", "pending_question", "plan"}
        if (not _keys_are(data, task_keys, task_keys) or type(data.get("schema_version")) is not int
                or data.get("schema_version") != TASK_SCHEMA
                or data.get("task_id") != task_id):
            return False
        if (not _valid_conversation_id(data.get("conversation_id")) or not isinstance(data.get("run_id"), str)
                or not _ID.fullmatch(data["run_id"]) or type(data.get("revision")) is not int or data["revision"] < 1
                or not isinstance(data.get("state"), str) or data["state"] not in STATES or type(data.get("terminal")) is not bool
                or data["terminal"] != (data["state"] in {"succeeded", "failed", "cancelled", "interrupted"})
                or type(data.get("outcome_unknown")) is not bool or type(data.get("partial_effects_possible")) is not bool
                or not isinstance(data.get("started_at"), str) or not isinstance(data.get("updated_at"), str)
                or data.get("error_code") is not None
                and (not isinstance(data.get("error_code"), str) or data["error_code"] not in _ERROR_CODES)
                or not isinstance(data.get("tool_steps"), list) or not isinstance(data.get("approvals"), list)):
            return False
        if (data.get("delivery_message_id") is None and data.get("delivery_text") is not None
                or data.get("delivery_message_id") is not None
                and (not isinstance(data.get("delivery_message_id"), str)
                     or not _ID.fullmatch(data["delivery_message_id"])
                     or data.get("delivery_text") is not None
                     and (not isinstance(data.get("delivery_text"), str)
                          or len(data["delivery_text"]) > MAX_MESSAGE_CHARS))):
            return False
        question = data.get("pending_question")
        if data["state"] == "awaiting_clarification":
            if (not _keys_are(question, {"question_id", "run_id", "created_at", "original_message_id",
                                         "assistant_question_message_id"},
                              {"question_id", "run_id", "created_at", "original_message_id",
                               "assistant_question_message_id"})
                    or not isinstance(question.get("question_id"), str)
                    or not _ID.fullmatch(question["question_id"])
                    or question.get("run_id") != data["run_id"]
                    or not isinstance(question.get("original_message_id"), str)
                    or not _ID.fullmatch(question["original_message_id"])
                    or not isinstance(question.get("assistant_question_message_id"), str)
                    or not _ID.fullmatch(question["assistant_question_message_id"])
                    or not isinstance(question.get("created_at"), str)):
                return False
            try:
                if datetime.fromisoformat(question["created_at"]).tzinfo is None:
                    return False
            except ValueError:
                return False
        elif question is not None:
            return False
        plan = data.get("plan")
        if plan is not None:
            expected_plans = (
                ["search_applications", "summarize_verified_records"],
                ["recommend_jobs", "read_recommended_job_detail", "summarize_verified_results"],
            )
            plan_ids = [step.get("step_id") if isinstance(step, dict) else None for step in plan] if isinstance(plan, list) else []
            if (not isinstance(plan, list) or plan_ids not in expected_plans
                    or any(not _keys_are(step, {"step_id", "state"}, {"step_id", "state"})
                           or step.get("state") not in {"pending", "running", "completed", "failed", "skipped", "cancelled"}
                           for step in plan)
                    or data["state"] == "succeeded" and not _plan_is_successfully_settled(plan)):
                return False
        try:
            if datetime.fromisoformat(data["started_at"]).tzinfo is None or datetime.fromisoformat(data["updated_at"]).tzinfo is None:
                return False
        except ValueError:
            return False
        for step in data["tool_steps"]:
            step_keys = {"call_id", "tool_name", "risk", "state", "validation"}
            if (not _keys_are(step, {"call_id", "tool_name", "risk", "state"}, step_keys)
                    or not isinstance(step.get("call_id"), str) or not _ID.fullmatch(step["call_id"])
                    or not isinstance(step.get("tool_name"), str) or not _ID.fullmatch(step["tool_name"])
                    or not isinstance(step.get("risk"), str) or step["risk"] not in {"read_only", "side_effect"}
                    or not isinstance(step.get("state"), str) or step["state"] not in {"awaiting_confirmation", "started", "completed", "failed"}
                    or step.get("validation") is not None
                    and (not isinstance(step.get("validation"), str) or step["validation"] not in _VALIDATIONS)):
                return False
        if (data["state"] == "awaiting_clarification"
                and (data["outcome_unknown"] or data["partial_effects_possible"]
                     or any(step["risk"] != "read_only" or step["state"] in {"started", "awaiting_confirmation"}
                            for step in data["tool_steps"]))):
            return False
        if len(data["tool_steps"]) > MAX_TOOL_STEPS or len(data["approvals"]) > MAX_APPROVALS:
            return False
        for approval in data["approvals"]:
            approval_keys = {"approval_id", "task_id", "run_id", "call_id", "tool_name", "target_digest", "risk",
                             "expires_at", "created_at", "status", "resolved_at"}
            approval_required = approval_keys - {"resolved_at"}
            if (not _keys_are(approval, approval_required, approval_keys)
                    or not _ID.fullmatch(str(approval.get("approval_id", "")))
                    or approval.get("task_id") != task_id or approval.get("run_id") != data["run_id"]
                    or not isinstance(approval.get("approval_id"), str)
                    or not isinstance(approval.get("call_id"), str) or not _ID.fullmatch(approval["call_id"])
                    or not isinstance(approval.get("tool_name"), str) or not _ID.fullmatch(approval["tool_name"])
                    or not re.fullmatch(r"[a-f0-9]{64}", str(approval.get("target_digest", "")))
                    or not isinstance(approval.get("risk"), str) or approval["risk"] not in {"low", "medium", "high", "critical"}
                    or not isinstance(approval.get("status"), str) or approval["status"] not in {"pending", "approved", "rejected", "expired"}
                    or (approval.get("status") == "pending") != (approval.get("resolved_at") is None)
                    or not isinstance(approval.get("created_at"), str)):
                return False
            try:
                if (datetime.fromisoformat(approval["expires_at"]).tzinfo is None
                        or datetime.fromisoformat(approval["created_at"]).tzinfo is None
                        or approval.get("resolved_at") is not None
                        and datetime.fromisoformat(approval["resolved_at"]).tzinfo is None):
                    return False
            except (KeyError, TypeError, ValueError): return False
        return True

    def _write(self, task: dict[str, Any]) -> None:
        target = self._path(task["task_id"])
        fd, name = tempfile.mkstemp(prefix=".task-", suffix=".tmp", dir=self.root)
        temp = Path(name)
        try:
            if os.name != "nt": os.chmod(temp, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(task, stream, ensure_ascii=False, separators=(",", ":"))
                stream.flush(); os.fsync(stream.fileno())
            _atomic_replace(temp, target)
            if os.name != "nt":
                dfd = os.open(self.root, os.O_RDONLY)
                try: os.fsync(dfd)
                finally: os.close(dfd)
        except OSError: raise StateStoreError("任务记录未能安全保存。") from None
        finally:
            temp.unlink(missing_ok=True)

    def create_task(self, conversation_id: str, run_id: str) -> dict[str, Any]:
        if not _valid_conversation_id(conversation_id) or not isinstance(run_id, str) or not _ID.fullmatch(run_id): raise ValueError("运行标识无效。")
        with self._lock, self.conversations._thread_lock:
            self.conversations.load_conversation(conversation_id)
            task = {"schema_version": TASK_SCHEMA, "task_id": str(uuid4()), "conversation_id": conversation_id,
                    "run_id": run_id, "revision": 1, "state": "accepted", "started_at": _now(), "updated_at": _now(),
                    "error_code": None, "outcome_unknown": False, "partial_effects_possible": False,
                    "terminal": False, "tool_steps": [], "approvals": [],
                    "delivery_message_id": None, "delivery_text": None, "pending_question": None, "plan": None}
            self._write(task); return task.copy()

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self._lock, self.conversations._thread_lock: return self._read(task_id).copy()

    def list_tasks(self, conversation_id: str) -> list[dict[str, Any]]:
        with self._lock, self.conversations._thread_lock:
            rows = [self._read(p.stem) for p in self.root.glob("*.json") if not p.is_symlink()]
            return [x for x in rows if x["conversation_id"] == conversation_id]

    def set_plan(self, task_id: str, expected_revision: int, step_ids: list[str]) -> dict[str, Any]:
        """Attach one of the fixed read-only plans to a running task."""
        fixed_plans = (
            ["search_applications", "summarize_verified_records"],
            ["recommend_jobs", "read_recommended_job_detail", "summarize_verified_results"],
        )
        if type(expected_revision) is not int or not isinstance(step_ids, list) or step_ids not in fixed_plans:
            raise ValueError("任务计划只支持固定的只读查询与汇总步骤。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            if task["revision"] != expected_revision:
                raise RevisionConflict("任务版本已变化。")
            if task["state"] != "running" or task["plan"] is not None or task["tool_steps"]:
                raise InvalidTransition("只能在工具执行前为运行中的任务设置一次计划。")
            task["plan"] = [{"step_id": step_id, "state": "pending"} for step_id in step_ids]
            task["revision"] = expected_revision + 1
            task["updated_at"] = _now()
            self._write(task)
            return task.copy()

    def update_plan_step(
        self, task_id: str, expected_revision: int, step_id: str, state: str,
    ) -> dict[str, Any]:
        """Advance a fixed plan step without accepting model-generated descriptions."""
        allowed_states = {"pending", "running", "completed", "failed", "skipped", "cancelled"}
        plan_templates = (
            ["search_applications", "summarize_verified_records"],
            ["recommend_jobs", "read_recommended_job_detail", "summarize_verified_results"],
        )
        if (type(expected_revision) is not int or not isinstance(step_id, str)
                or step_id not in {item for template in plan_templates for item in template}
                or not isinstance(state, str) or state not in allowed_states):
            raise ValueError("计划步骤无效。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            if task["revision"] != expected_revision:
                raise RevisionConflict("任务版本已变化。")
            if task["state"] != "running" or task["plan"] is None:
                raise InvalidTransition("任务没有可推进的运行中计划。")
            index = next((i for i, item in enumerate(task["plan"]) if item["step_id"] == step_id), None)
            if index is None:
                raise ValueError("计划步骤未注册。")
            current = task["plan"][index]["state"]
            transitions = {
                "pending": {"running", "skipped"},
                "running": {"completed", "failed", "cancelled"},
                "completed": set(), "failed": set(), "skipped": set(), "cancelled": set(),
            }
            if state not in transitions[current]:
                raise InvalidTransition("计划步骤状态转换无效。")
            template = next(ids for ids in plan_templates if [item["step_id"] for item in task["plan"]] == ids)
            index = template.index(step_id)
            previous_states = [item["state"] for item in task["plan"][:index]]
            if state == "running" and previous_states and any(value not in {"completed", "skipped"} for value in previous_states):
                raise InvalidTransition("只有前序计划步骤完成或安全跳过后才能开始当前步骤。")
            if state == "completed" and current != "running":
                raise InvalidTransition("计划步骤没有处于运行状态。")
            if state == "skipped" and current != "pending":
                raise InvalidTransition("只有待执行步骤可以安全跳过。")
            if state == "skipped" and index > 0 and any(
                    value not in {"completed", "skipped", "failed", "cancelled"}
                    for value in previous_states):
                raise InvalidTransition("前序计划步骤未收敛，不能跳过当前步骤。")
            task["plan"][index]["state"] = state
            task["revision"] = expected_revision + 1
            task["updated_at"] = _now()
            self._write(task)
            return task.copy()

    def settle_plan_for_cancellation(self, task_id: str, expected_revision: int) -> dict[str, Any]:
        """Close running plan steps as cancelled and leave pending work skipped."""
        if type(expected_revision) is not int:
            raise ValueError("任务版本无效。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            if task["revision"] != expected_revision:
                raise RevisionConflict("任务版本已变化。")
            if task["terminal"]:
                raise InvalidTransition("终态任务不能更改计划。")
            plan = task["plan"]
            if plan is None:
                return task.copy()
            changed = False
            for step in plan:
                if step["state"] == "running":
                    step["state"] = "cancelled"
                    changed = True
                elif step["state"] == "pending":
                    step["state"] = "skipped"
                    changed = True
            if changed:
                task["revision"] = expected_revision + 1
                task["updated_at"] = _now()
                self._write(task)
            return task.copy()

    def transition_task(self, task_id: str, expected_revision: int, next_state: str, *, error_code: str | None = None,
                        outcome_unknown: bool | None = None, partial_effects_possible: bool | None = None) -> dict[str, Any]:
        if type(expected_revision) is not int or not isinstance(next_state, str):
            raise ValueError("任务版本或状态无效。")
        if error_code is not None and (not isinstance(error_code, str) or error_code not in _ERROR_CODES):
            raise ValueError("任务错误类别无效。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            if task["revision"] != expected_revision: raise RevisionConflict("任务版本已变化。")
            if next_state == "awaiting_clarification" or task["state"] == "awaiting_clarification":
                raise InvalidTransition("澄清状态只能通过绑定问题的专用接口创建或恢复。")
            if next_state not in TRANSITIONS.get(task["state"], set()): raise InvalidTransition("任务状态转换无效。")
            if next_state == "succeeded" and not _plan_is_successfully_settled(task["plan"]):
                raise InvalidTransition("计划步骤未全部完成，不能将任务标记成功。")
            task.update(state=next_state, revision=expected_revision + 1, updated_at=_now(), error_code=error_code,
                        terminal=next_state in {"succeeded", "failed", "cancelled", "interrupted"})
            if outcome_unknown is not None: task["outcome_unknown"] = outcome_unknown
            if partial_effects_possible is not None: task["partial_effects_possible"] = partial_effects_possible
            self._write(task); return task.copy()

    def request_clarification(
        self, task_id: str, expected_revision: int, question_id: str, question_run_id: str,
        original_message_id: str, assistant_question_message_id: str,
    ) -> dict[str, Any]:
        """Persist a one-shot question reference without storing its text or answer."""
        if (not isinstance(question_id, str) or not _ID.fullmatch(question_id)
                or not isinstance(question_run_id, str) or not _ID.fullmatch(question_run_id)
                or not isinstance(original_message_id, str) or not _ID.fullmatch(original_message_id)
                or not isinstance(assistant_question_message_id, str)
                or not _ID.fullmatch(assistant_question_message_id)):
            raise ValueError("澄清消息关联标识无效。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            if task["revision"] != expected_revision:
                raise RevisionConflict("任务版本已变化。")
            if task["state"] != "running" or task["run_id"] != question_run_id:
                raise InvalidTransition("只有运行中的任务可以等待澄清。")
            self._validate_clarification_messages(
                task["conversation_id"], original_message_id, assistant_question_message_id,
            )
            if (task["outcome_unknown"] or task["partial_effects_possible"]
                    or task["approvals"]
                    or any(step["risk"] == "side_effect" or step["state"] in {"started", "awaiting_confirmation"}
                           for step in task["tool_steps"])):
                raise InvalidTransition("存在未完成的工具调用，不能进入澄清等待。")
            task["state"] = "awaiting_clarification"
            task["pending_question"] = {
                "question_id": question_id, "run_id": question_run_id, "created_at": _now(),
                "original_message_id": original_message_id,
                "assistant_question_message_id": assistant_question_message_id,
            }
            task["revision"] = expected_revision + 1
            task["updated_at"] = _now()
            task["error_code"] = None
            self._write(task)
            return task.copy()

    def cancel_clarification(self, task_id: str, expected_revision: int) -> dict[str, Any]:
        """Safely terminate a task waiting only for user clarification."""
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            if task["revision"] != expected_revision:
                raise RevisionConflict("任务版本已变化。")
            if (task["state"] != "awaiting_clarification" or task["outcome_unknown"]
                    or task["partial_effects_possible"]
                    or any(step["risk"] == "side_effect" for step in task["tool_steps"])):
                raise InvalidTransition("只有安全等待澄清的任务可以取消。")
            task.update(state="cancelled", terminal=True, pending_question=None, error_code="cancelled",
                        revision=expected_revision + 1, updated_at=_now())
            self._write(task)
            return task.copy()

    def consume_clarification(
        self,
        task_id: str,
        expected_revision: int,
        conversation_id: str,
        question_id: str,
        new_run_id: str,
    ) -> tuple[dict[str, Any], dict[str, str]]:
        """Atomically consume the bound pending question and resume its task."""
        if (not _valid_conversation_id(conversation_id) or not isinstance(question_id, str)
                or not _ID.fullmatch(question_id) or not isinstance(new_run_id, str)
                or not _ID.fullmatch(new_run_id)):
            raise ValueError("澄清恢复参数无效。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            question = task.get("pending_question")
            if task["revision"] != expected_revision:
                raise RevisionConflict("任务版本已变化。")
            if (task["conversation_id"] != conversation_id or task["state"] != "awaiting_clarification"
                    or not question or question["question_id"] != question_id
                    or question["run_id"] != task["run_id"] or new_run_id == task["run_id"]):
                raise InvalidTransition("澄清问题已失效或与任务不匹配。")
            self._validate_clarification_messages(
                conversation_id, question["original_message_id"], question["assistant_question_message_id"],
            )
            consumed_question = {
                "question_id": question["question_id"],
                "original_message_id": question["original_message_id"],
                "assistant_question_message_id": question["assistant_question_message_id"],
            }
            task.update(
                state="running", run_id=new_run_id, pending_question=None, revision=expected_revision + 1,
                updated_at=_now(), error_code=None, terminal=False,
            )
            self._write(task)
            return task.copy(), consumed_question

    def _validate_clarification_messages(
        self, conversation_id: str, original_message_id: str, assistant_question_message_id: str,
    ) -> None:
        messages = self.conversations.load_conversation(conversation_id)["messages"]
        by_id = {message["message_id"]: message for message in messages}
        original = by_id.get(original_message_id)
        question = by_id.get(assistant_question_message_id)
        if (not original or original["role"] != "user" or not question or question["role"] != "assistant"):
            raise InvalidTransition("澄清消息与会话不匹配。")

    def complete_task(self, task_id: str, expected_revision: int, message_id: str, answer: str) -> dict[str, Any]:
        """Commit a verified delivery with its task terminal state for crash repair."""
        if (type(expected_revision) is not int or not isinstance(message_id, str) or not _ID.fullmatch(message_id)
                or not isinstance(answer, str) or not answer.strip() or len(answer) > MAX_MESSAGE_CHARS):
            raise ValueError("任务交付内容无效。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            if task["revision"] != expected_revision: raise RevisionConflict("任务版本已变化。")
            if task["state"] != "running": raise InvalidTransition("只有运行中的任务可以交付结果。")
            if not _plan_is_successfully_settled(task["plan"]):
                raise InvalidTransition("计划步骤未全部完成，不能交付成功结果。")
            task.update(state="succeeded", terminal=True, revision=expected_revision + 1, updated_at=_now(),
                        delivery_message_id=message_id, delivery_text=answer)
            self._write(task)
            return task.copy()

    def mark_delivery_persisted(self, task_id: str, message_id: str) -> dict[str, Any]:
        """Drop the recoverable answer copy after the conversation log has it."""
        if not isinstance(message_id, str) or not _ID.fullmatch(message_id):
            raise ValueError("交付消息标识无效。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            if task["state"] != "succeeded" or task.get("delivery_message_id") != message_id:
                raise InvalidTransition("交付标记与任务不匹配。")
            if task.get("delivery_text") is not None:
                task["delivery_text"] = None
                task["revision"] += 1
                task["updated_at"] = _now()
                self._write(task)
            return task.copy()

    def record_tool_step(self, task_id: str, expected_revision: int, call_id: str, tool_name: str, risk: str, state: str,
                         validation: str | None = None) -> dict[str, Any]:
        if (type(expected_revision) is not int or not isinstance(call_id, str) or not _ID.fullmatch(call_id)
                or not isinstance(tool_name, str) or not _ID.fullmatch(tool_name) or not isinstance(risk, str)
                or risk not in {"read_only", "side_effect"} or not isinstance(state, str)
                or state not in {"awaiting_confirmation", "started", "completed", "failed"}
                or validation is not None and (not isinstance(validation, str) or validation not in _VALIDATIONS)):
            raise ValueError("工具步骤无效。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            if task["revision"] != expected_revision: raise RevisionConflict("任务版本已变化。")
            found = next((x for x in task["tool_steps"] if x["call_id"] == call_id), None)
            if found and (found["tool_name"] != tool_name or found["risk"] != risk): raise StateStoreError("工具调用绑定冲突。")
            if found and not (
                found["state"] == "started" and state in {"completed", "failed"}
                or found["state"] == "awaiting_confirmation" and state in {"started", "failed"}
            ):
                raise InvalidTransition("工具步骤状态转换无效。")
            if not found and state not in {"started", "awaiting_confirmation"}:
                raise InvalidTransition("工具步骤必须先开始或等待确认。")
            if state == "awaiting_confirmation" and risk != "side_effect":
                raise InvalidTransition("只允许副作用工具等待确认。")
            if not found:
                if len(task["tool_steps"]) >= MAX_TOOL_STEPS:
                    raise StateStoreError("任务步骤超过安全上限。")
                found = {"call_id": call_id, "tool_name": tool_name, "risk": risk}; task["tool_steps"].append(found)
            found.update(state=state, validation=validation)
            task.update(revision=expected_revision + 1, updated_at=_now())
            self._write(task); return task.copy()

    def create_approval(self, task_id: str, run_id: str, call_id: str, tool_name: str, target_digest: str,
                        risk: str, expires_at: str) -> tuple[dict[str, Any], ActiveApproval]:
        """Create an approval for a policy-normalized target digest.

        The caller must derive ``target_digest`` from the canonical target and
        parameters after server-side policy validation; client-supplied digests
        are never an authorization input.
        """
        if not isinstance(target_digest, str) or not re.fullmatch(r"[a-f0-9]{64}", target_digest): raise ValueError("审批目标摘要无效。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            if task["run_id"] != run_id or task["state"] != "awaiting_confirmation": raise ApprovalRejected("运行不处于待审批状态。")
            try: expiry = datetime.fromisoformat(expires_at)
            except (TypeError, ValueError): raise ValueError("审批有效期无效。") from None
            if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc): raise ValueError("审批有效期无效。")
            if (not isinstance(call_id, str) or not _ID.fullmatch(call_id) or not isinstance(tool_name, str)
                    or not _ID.fullmatch(tool_name) or not isinstance(risk, str)
                    or risk not in {"low", "medium", "high", "critical"}): raise ValueError("审批目标无效。")
            tool_step = next((step for step in task["tool_steps"] if step["call_id"] == call_id), None)
            if not tool_step or tool_step["tool_name"] != tool_name or tool_step["risk"] != "side_effect" or tool_step["state"] != "awaiting_confirmation":
                raise ApprovalRejected("审批未绑定等待确认的副作用调用。")
            if any(x["status"] == "pending" for x in task["approvals"]): raise ApprovalRejected("已有审批等待处理。")
            if any(x["call_id"] == call_id for x in task["approvals"]): raise ApprovalRejected("该调用已完成审批，不可重复审批。")
            if len(task["approvals"]) >= MAX_APPROVALS: raise StateStoreError("任务审批记录超过安全上限。")
            item = {"approval_id": str(uuid4()), "task_id": task_id, "run_id": run_id, "call_id": call_id,
                    "tool_name": tool_name, "target_digest": target_digest, "risk": risk,
                    "expires_at": expiry.astimezone(timezone.utc).isoformat(timespec="milliseconds"),
                    "created_at": _now(), "status": "pending"}
            task["approvals"].append(item); task["revision"] += 1; task["updated_at"] = _now(); self._write(task)
            cap = ActiveApproval(item["approval_id"], task_id, run_id, call_id, target_digest, self._capability_key)
            self._capabilities[item["approval_id"]] = cap
            return item.copy(), cap

    def consume_approval(self, approval_id: str, task_id: str, run_id: str, call_id: str, target_digest: str,
                         capability: ActiveApproval, decision: str = "approved") -> dict[str, Any]:
        if not isinstance(decision, str) or decision not in {"approved", "rejected", "expired"}: raise ValueError("审批决定无效。")
        with self._lock, self.conversations._thread_lock:
            task = self._read(task_id)
            item = next((x for x in task["approvals"] if x["approval_id"] == approval_id), None)
            if (not isinstance(capability, ActiveApproval) or capability is not self._capabilities.get(approval_id)
                or capability._nonce is not self._capability_key or capability.approval_id != approval_id or capability.task_id != task_id
                or capability.run_id != run_id or capability.call_id != call_id or capability.target_digest != target_digest
                or not item or item["status"] != "pending"
                or item["run_id"] != run_id or item["call_id"] != call_id or item["target_digest"] != target_digest
                or task["state"] != "awaiting_confirmation"):
                if item and item["status"] == "pending" and self._is_expired(item["expires_at"]):
                    item.update(status="expired", resolved_at=_now())
                    self._finish_tool_step(task, item["call_id"], "failed")
                    task["revision"] += 1
                    self._write(task)
                    self._capabilities.pop(approval_id, None)
                raise ApprovalRejected("审批无效、已过期或不匹配。")
            if self._is_expired(item["expires_at"]):
                item.update(status="expired", resolved_at=_now())
                self._finish_tool_step(task, call_id, "failed")
                task["revision"] += 1
                self._write(task)
                self._capabilities.pop(approval_id, None)
                raise ApprovalRejected("审批已过期。")
            item.update(status=decision, resolved_at=_now())
            if decision == "approved":
                self._finish_tool_step(task, call_id, "started")
            else:
                self._finish_tool_step(task, call_id, "failed")
            task["revision"] += 1; task["updated_at"] = _now(); self._write(task)
            self._capabilities.pop(approval_id, None)
            return item.copy()

    @staticmethod
    def _is_expired(expires_at: str) -> bool:
        expiry = datetime.fromisoformat(expires_at)
        return expiry.astimezone(timezone.utc) <= datetime.now(timezone.utc)

    @staticmethod
    def _finish_tool_step(task: dict[str, Any], call_id: str, state: str) -> None:
        step = next((item for item in task["tool_steps"] if item["call_id"] == call_id), None)
        if not step:
            return
        if state == "started" and step["state"] == "awaiting_confirmation":
            step.update(state="started", validation=None)
        elif state == "failed" and step["state"] in {"awaiting_confirmation", "started"}:
            step.update(state="failed", validation="failed")

    def expire_approval(self, approval_id: str) -> bool:
        with self._lock, self.conversations._thread_lock:
            for p in self.root.glob("*.json"):
                task = self._read(p.stem)
                item = next((x for x in task["approvals"] if x["approval_id"] == approval_id), None)
                if item and item["status"] == "pending":
                    item.update(status="expired", resolved_at=_now())
                    self._finish_tool_step(task, item["call_id"], "failed")
                    task["revision"] += 1; self._write(task)
                    self._capabilities.pop(approval_id, None)
                    return True
        return False

    def recover_after_restart(self) -> int:
        recovered = 0
        with self._lock, self.conversations._thread_lock:
            self._capabilities.clear()
            for p in self.root.glob("*.json"):
                task = self._read(p.stem); changed = False
                for approval in task["approvals"]:
                    if approval["status"] == "pending":
                        approval.update(status="expired", resolved_at=_now())
                        self._finish_tool_step(task, approval["call_id"], "failed")
                        changed = True
                if not task["terminal"]:
                    if task["state"] == "awaiting_clarification":
                        continue
                    unknown = any(x["risk"] == "side_effect" and x["state"] == "started" for x in task["tool_steps"])
                    task.update(state="interrupted", terminal=True, outcome_unknown=unknown, error_code="outcome_unknown" if unknown else "connection_lost")
                    task["partial_effects_possible"] = any(x["risk"] == "side_effect" and x["state"] in {"started", "completed"} for x in task["tool_steps"])
                    changed = True; recovered += 1
                if changed: task["revision"] += 1; task["updated_at"] = _now(); self._write(task)
        return recovered

    def delete_conversation_state(self, conversation_id: str) -> int:
        with self._lock, self.conversations._thread_lock:
            tasks = self.list_tasks(conversation_id)
            if any(not task["terminal"] and not (
                    task["state"] == "awaiting_clarification" and not task["outcome_unknown"]
                    and not task["partial_effects_possible"]
                    and not any(step["risk"] == "side_effect" for step in task["tool_steps"])
            ) for task in tasks):
                raise StateStoreError("会话仍有活动或结果未知任务，无法删除。")
            for task in tasks:
                self._path(task["task_id"]).unlink()
                for approval in task["approvals"]:
                    self._capabilities.pop(approval["approval_id"], None)
            return len(tasks)
