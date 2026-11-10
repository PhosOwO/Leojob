"""Bounded, local JSON storage for Agent-started sync jobs."""
from __future__ import annotations

import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from jat.sync.locking import sync_execution_lock


MAX_JOB_FILES = 2048
MAX_JOB_BYTES = 64 * 1024
_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_DIGEST = re.compile(r"^[a-f0-9]{64}$")
_STATES = {"queued", "running", "cancel_requested", "succeeded", "partial_failure", "failed", "outcome_unknown", "cancelled"}
_OPERATIONS = {"batch_sync", "company_status_query"}
_ERRORS = {"model", "network", "parameter", "tool", "privacy", "approval", "result_validation",
           "approval_rejected", "approval_expired", "approval_unavailable", "clarification_required",
           "cancelled", "outcome_unknown", "connection_lost", "agent_run_failed"}
_STAGES = {"queued", "query_configuration", "official_query", "database_write", "completed", "failed"}
_SCHEMA_VERSION = 1


class SyncJobStoreError(RuntimeError):
    pass


class SyncJobActiveError(SyncJobStoreError):
    """Another sync job is already queued or running."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class SyncJobStore:
    """Stores only safe task metadata; job output never includes business row data."""

    def __init__(self, root: Path) -> None:
        requested = Path(os.path.abspath(Path(root).expanduser()))
        if requested.is_symlink():
            raise SyncJobStoreError("同步任务存储目录不可用。")
        requested.mkdir(parents=True, exist_ok=True)
        self.root = requested.resolve()
        if self.root.is_symlink() or not self.root.is_dir():
            raise SyncJobStoreError("同步任务存储目录不可用。")
        if os.name != "nt":
            self.root.chmod(stat.S_IRWXU)
        self._lock_path = self.root / ".sync-jobs.lock"
        try:
            lock_info = self._lock_path.lstat()
        except FileNotFoundError:
            lock_info = None
        if lock_info is not None and (
            self._lock_path.is_symlink() or not stat.S_ISREG(lock_info.st_mode) or lock_info.st_nlink != 1
        ):
            raise SyncJobStoreError("同步任务锁文件不安全。")
        self._lock_path.touch(exist_ok=True)
        if os.name != "nt":
            self._lock_path.chmod(stat.S_IRUSR | stat.S_IWUSR)

    @contextmanager
    def _locked(self):
        with sync_execution_lock(self._lock_path):
            yield

    def _path(self, job_id: str) -> Path:
        if not isinstance(job_id, str) or not _ID.fullmatch(job_id):
            raise ValueError("同步任务标识无效。")
        return self.root / f"{job_id}.json"

    def _read(self, job_id: str) -> dict[str, Any] | None:
        path = self._path(job_id)
        try:
            info = path.lstat()
        except FileNotFoundError:
            return None
        if (path.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400
                or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_JOB_BYTES):
            raise SyncJobStoreError("同步任务文件不安全。")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise SyncJobStoreError("同步任务文件损坏。") from None
        if isinstance(data, dict) and "cancel_requested" not in data:
            data["cancel_requested"] = False
        if not self._valid_job(data, job_id):
            raise SyncJobStoreError("同步任务文件损坏。")
        return data

    @staticmethod
    def _valid_job(job: object, job_id: str) -> bool:
        if not isinstance(job, dict) or job.get("schema_version") != _SCHEMA_VERSION or job.get("job_id") != job_id:
            return False
        required = {
            "schema_version", "job_id", "conversation_id", "task_id", "run_id", "tool_call_id",
            "operation", "target_digest", "state", "cancel_requested", "total_records", "rows_updated",
            "completed_companies", "total_companies", "failure_count", "stage", "error_code", "created_at", "updated_at",
        }
        if set(job) != required:
            return False
        if any(not isinstance(job.get(k), str) or not _ID.fullmatch(job[k]) for k in (
            "job_id", "conversation_id", "task_id", "run_id", "tool_call_id",
        )):
            return False
        if job["operation"] not in _OPERATIONS or job["state"] not in _STATES or job["stage"] not in _STAGES:
            return False
        if not isinstance(job["target_digest"], str) or not _DIGEST.fullmatch(job["target_digest"]):
            return False
        if job["error_code"] is not None and job["error_code"] not in _ERRORS:
            return False
        if type(job["cancel_requested"]) is not bool:
            return False
        for name in ("total_records", "completed_companies", "total_companies", "rows_updated", "failure_count"):
            if type(job[name]) is not int or job[name] < 0 or job[name] > 1_000_000:
                return False
        return all(isinstance(job[k], str) and len(job[k]) <= 40 for k in ("created_at", "updated_at"))

    def _write(self, job: dict[str, Any]) -> None:
        if len(list(self.root.glob("*.json"))) >= MAX_JOB_FILES and not self._path(job["job_id"]).exists():
            terminal = [self._read(path.stem) for path in sorted(self.root.glob("*.json"))]
            for item in terminal:
                if item and item["state"] not in {"queued", "running", "cancel_requested"}:
                    self._path(item["job_id"]).unlink(missing_ok=True)
                    if len(list(self.root.glob("*.json"))) < MAX_JOB_FILES:
                        break
            if len(list(self.root.glob("*.json"))) >= MAX_JOB_FILES:
                raise SyncJobStoreError("同步任务数量达到安全上限。")
        encoded = json.dumps(job, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > MAX_JOB_BYTES:
            raise SyncJobStoreError("同步任务状态超过安全长度。")
        fd, temp_name = tempfile.mkstemp(prefix=f".{job['job_id']}.", suffix=".tmp", dir=self.root)
        try:
            if os.name != "nt":
                os.chmod(temp_name, stat.S_IRUSR | stat.S_IWUSR)
            with os.fdopen(fd, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self._path(job["job_id"]))
        finally:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass

    def _all(self) -> list[dict[str, Any]]:
        paths = sorted(self.root.glob("*.json"))
        if len(paths) > MAX_JOB_FILES:
            raise SyncJobStoreError("同步任务文件数量超过安全上限。")
        return [item for path in paths if (item := self._read(path.stem)) is not None]

    def recover_after_restart(self) -> int:
        changed = 0
        with self._locked():
            for job in self._all():
                if job["state"] in {"queued", "running", "cancel_requested"}:
                    job.update(state="outcome_unknown", stage="failed", error_code="outcome_unknown", updated_at=_now())
                    self._write(job)
                    changed += 1
        return changed

    def create_job(
        self,
        conversation_id: str,
        task_id: str,
        run_id: str,
        tool_call_id: str,
        operation: str,
        target_digest: str,
        total_records: int,
        total_companies: int,
    ) -> dict[str, Any]:
        # total_companies is used by previews/progress UI but intentionally not persisted;
        # company identifiers and labels are not task metadata.
        values = (conversation_id, task_id, run_id, tool_call_id)
        if any(not isinstance(value, str) or not _ID.fullmatch(value) for value in values):
            raise ValueError("同步任务关联标识无效。")
        if operation not in _OPERATIONS or not isinstance(target_digest, str) or not _DIGEST.fullmatch(target_digest):
            raise ValueError("同步任务目标无效。")
        if (type(total_records) is not int or not 0 <= total_records <= 1_000_000
                or type(total_companies) is not int or not 0 <= total_companies <= 1_000_000):
            raise ValueError("同步任务范围无效。")
        with self._locked():
            jobs = self._all()
            duplicate = next((job for job in jobs if job["run_id"] == run_id and job["tool_call_id"] == tool_call_id), None)
            if duplicate:
                if (duplicate["conversation_id"] != conversation_id or duplicate["task_id"] != task_id
                        or duplicate["operation"] != operation or duplicate["target_digest"] != target_digest
                        or duplicate["total_records"] != total_records
                        or duplicate["total_companies"] != total_companies):
                    raise SyncJobStoreError("同步调用关联冲突。")
                return dict(duplicate)
            if any(job["state"] in {"queued", "running", "cancel_requested"} for job in jobs):
                raise SyncJobActiveError("已有同步任务正在运行，请先查看其状态。")
            job_id = uuid4().hex
            now = _now()
            job = {
                "schema_version": _SCHEMA_VERSION,
                "job_id": job_id,
                "conversation_id": conversation_id,
                "task_id": task_id,
                "run_id": run_id,
                "tool_call_id": tool_call_id,
                "operation": operation,
                "target_digest": target_digest,
                "state": "queued",
                "cancel_requested": False,
                "total_records": total_records,
                "completed_companies": 0,
                "total_companies": total_companies,
                "rows_updated": 0,
                "failure_count": 0,
                "stage": "queued",
                "error_code": None,
                "created_at": now,
                "updated_at": now,
            }
            self._write(job)
            return dict(job)

    def get_job(self, job_id: str, conversation_id: str) -> dict[str, Any] | None:
        with self._locked():
            job = self._read(job_id)
            if job is None or job["conversation_id"] != conversation_id:
                return None
            return dict(job)

    def list_jobs(self, conversation_id: str) -> list[dict[str, Any]]:
        with self._locked():
            return [dict(job) for job in self._all() if job["conversation_id"] == conversation_id]

    def active_job(self) -> dict[str, Any] | None:
        with self._locked():
            return next((dict(job) for job in self._all() if job["state"] in {"queued", "running", "cancel_requested"}), None)

    def request_cancel(self, job_id: str, conversation_id: str) -> dict[str, Any] | None:
        """Request cooperative cancellation; only the worker ends a running job."""
        with self._locked():
            job = self._read(job_id)
            if job is None or job["conversation_id"] != conversation_id:
                return None
            if job["state"] == "queued":
                job.update(
                    state="cancelled", cancel_requested=True, stage="failed",
                    error_code="cancelled", updated_at=_now(),
                )
                self._write(job)
            elif job["state"] == "running":
                job.update(
                    state="cancel_requested", cancel_requested=True,
                    error_code="cancelled", updated_at=_now(),
                )
                self._write(job)
            return dict(job)

    def update_progress(
        self,
        job_id: str,
        completed_companies: int,
        total_companies: int,
        rows_updated: int,
        failure_count: int,
        stage: str,
    ) -> dict[str, Any]:
        if stage not in _STAGES:
            raise ValueError("同步阶段无效。")
        counts = (completed_companies, total_companies, rows_updated, failure_count)
        if any(type(value) is not int or not 0 <= value <= 1_000_000 for value in counts):
            raise ValueError("同步进度无效。")
        with self._locked():
            job = self._read(job_id)
            if job is None or job["state"] not in {"queued", "running", "cancel_requested"}:
                raise SyncJobStoreError("同步任务已结束或不存在。")
            job.update(
                state="cancel_requested" if job["cancel_requested"] else "running", completed_companies=completed_companies, total_companies=total_companies,
                rows_updated=rows_updated, failure_count=failure_count, stage=stage, updated_at=_now(),
            )
            self._write(job)
            return dict(job)

    def finish_job(
        self,
        job_id: str,
        state: Literal["succeeded", "partial_failure", "failed", "outcome_unknown", "cancelled"],
        rows_updated: int,
        failure_count: int,
        error_code: str | None,
    ) -> dict[str, Any]:
        if state not in _STATES - {"queued", "running", "cancel_requested"}:
            raise ValueError("同步终态无效。")
        if any(type(value) is not int or not 0 <= value <= 1_000_000 for value in (rows_updated, failure_count)):
            raise ValueError("同步结果计数无效。")
        if error_code is not None and error_code not in _ERRORS:
            error_code = "tool"
        with self._locked():
            job = self._read(job_id)
            if job is None:
                raise SyncJobStoreError("同步任务不存在。")
            if job["state"] not in {"queued", "running", "cancel_requested"}:
                return dict(job)
            job.update(
                state=state, rows_updated=rows_updated, failure_count=failure_count,
                stage="completed" if state in {"succeeded", "partial_failure"} else "failed",
                error_code=error_code, updated_at=_now(),
            )
            self._write(job)
            return dict(job)
