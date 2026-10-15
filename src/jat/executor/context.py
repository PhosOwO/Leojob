from __future__ import annotations

import traceback
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from functools import wraps
from inspect import signature
from pathlib import Path

from jat.executor.diagnostics.classify import UNEXPECTED, exception_evidence
from jat.executor.diagnostics.collector import Collector
from jat.executor.diagnostics.models import DiagnosticError, DiagnosticEvent, IssueSpec
from jat.executor.diagnostics.sanitize import safe_text, sanitize_evidence
from jat.executor.diagnostics.store import default_directory


@dataclass(frozen=True)
class ExecutionContext:
    collector: Collector
    stage: str = "operation"
    company: str = ""
    record_uuid: str = ""


_current: ContextVar[ExecutionContext | None] = ContextVar("jat_execution", default=None)


def current_operation() -> Collector | None:
    context = _current.get()
    return context.collector if context else None


def record_issue(issue: IssueSpec, *, evidence: dict[str, object] | None = None,
                 action: str = "", company: str | None = None, record_uuid: str | None = None,
                 location: str = "", resolved: bool = False) -> DiagnosticEvent | None:
    context = _current.get()
    if context is None:
        return None
    event = DiagnosticEvent(stage=context.stage, code=safe_text(issue.code), message=safe_text(issue.message),
                            suggestion=safe_text(issue.suggestion), severity=issue.severity, certainty=issue.certainty,
                            company=safe_text(company if company is not None else context.company),
                            record_uuid=safe_text(record_uuid if record_uuid is not None else context.record_uuid),
                            evidence=sanitize_evidence(evidence or {}), action=safe_text(action),
                            location=location, resolved=resolved)
    context.collector.add(event)
    return event


def record_exception(exc: Exception, *, issue: IssueSpec | None = None, evidence: dict[str, object] | None = None,
                     **kwargs) -> DiagnosticEvent | None:
    collector = current_operation()
    if collector is not None:
        if any(previous is exc for previous in collector.reported_exceptions):
            return None
        collector.reported_exceptions.append(exc)
    frames = traceback.extract_tb(exc.__traceback__)
    location = ""
    if frames:
        frame = frames[-1]
        # No local paths or source text (which can contain credentials).
        filename = frame.filename.replace("\\", "/")
        module_path = filename.split("/src/", 1)[1] if "/src/" in filename else Path(filename).name
        location = f"{module_path}:{frame.lineno} ({frame.name})"
    return record_issue(exc.issue if isinstance(exc, DiagnosticError) else (issue or UNEXPECTED),
                        evidence={**(evidence or {}), **exception_evidence(exc)}, location=location, **kwargs)


def record_step(message: str, *, evidence: dict[str, object] | None = None) -> None:
    record_issue(IssueSpec("executor.STEP", message, "", severity="info"), evidence=evidence)


def record_stage(name: str, outcome: str, *, evidence: dict[str, object] | None = None,
                company: str | None = None) -> None:
    """Record a normalized lifecycle event for a named stage."""
    context = _current.get()
    if context is None:
        return
    token = _current.set(replace(context, stage=name))
    try:
        record_issue(IssueSpec(f"executor.STAGE_{outcome.upper()}", f"阶段{ {'started': '开始', 'succeeded': '成功', 'skipped': '跳过', 'recovered': '恢复', 'failed': '失败'}.get(outcome, '更新') }",
                               "", severity="error" if outcome == "failed" else "info"), evidence={"stage_name": name, **(evidence or {})}, company=company)
    finally:
        _current.reset(token)


def recover_issues(codes: set[str], *, stage_name: str, evidence: dict[str, object] | None = None,
                   company: str | None = None) -> int:
    collector = current_operation()
    if collector is None:
        return 0
    recovered = 0
    for event in collector.events:
        failed_stage = event.code == "executor.STAGE_FAILED" and event.evidence.get("stage_name") == stage_name
        if ((event.code in codes or failed_stage) and not event.resolved
                and (company is None or event.company == company)):
            event.resolved = True
            recovered += 1
    if recovered:
        record_stage(stage_name, "recovered", evidence={"recovered_count": recovered, **(evidence or {})}, company=company)
    return recovered


@contextmanager
def stage(name: str, *, company: str | None = None, record_uuid: str | None = None):
    context = _current.get()
    if context is None:
        yield
        return
    token = _current.set(ExecutionContext(context.collector, name,
                                        context.company if company is None else company,
                                        context.record_uuid if record_uuid is None else record_uuid))
    started_ns = time.monotonic_ns()
    try:
        record_stage(name, "started")
        yield
        record_stage(name, "succeeded", evidence={"duration_ms": _elapsed_ms(started_ns)})
    except Exception as exc:
        record_stage(name, "failed", evidence={"exception_type": type(exc).__name__,
                                                "duration_ms": _elapsed_ms(started_ns)})
        raise
    finally:
        _current.reset(token)


def diagnosed(feature: str, name: str):
    """Instrument dataclass-returning entry points without changing their callers."""
    def decorate(function):
        sig = signature(function)

        @wraps(function)
        def wrapped(*args, **kwargs):
            if current_operation() is not None:
                return function(*args, **kwargs)
            arguments = sig.bind(*args, **kwargs)
            arguments.apply_defaults()
            values = arguments.arguments
            directory = default_directory(Path(values.get("captures_dir") or Path("config") / "captures").parent)
            with operation(feature=feature, name=name, directory=directory) as run:
                result = function(*args, **kwargs)
                summary = result[1] if isinstance(result, tuple) else result
                run.completed = getattr(summary, "database_rows_written", getattr(summary, "rows_updated", 0))
                if getattr(summary, "status", "synced") not in {"synced", "empty"}:
                    run.failed += 1
                metrics = _summary_metrics(feature, summary)
                if metrics:
                    record_issue(IssueSpec("executor.OPERATION_RESULT", "操作结果", "", severity="info"),
                                 evidence=metrics)
            summary = replace(summary, diagnostics_id=run.id, diagnostics_status=run.status, diagnostics_saved=run.saved)
            return (result[0], summary) if isinstance(result, tuple) else summary
        return wrapped
    return decorate


@contextmanager
def operation(*, feature: str, name: str, directory: Path):
    """Nested business calls join the current batch; concurrent calls are isolated."""
    context = _current.get()
    if context is not None:
        yield context.collector
        return
    collector = Collector(feature, name, directory)
    token = _current.set(ExecutionContext(collector))
    started_ns = time.monotonic_ns()
    failure = None
    try:
        record_stage(name, "started")
        yield collector
        record_stage(name, "succeeded", evidence={"duration_ms": _elapsed_ms(started_ns)})
    except Exception as exc:
        failure = exc
        record_stage(name, "failed", evidence={"exception_type": type(exc).__name__,
                                                "duration_ms": _elapsed_ms(started_ns)})
        # Stage handlers may already have captured the same escaping exception.
        record_exception(exc)
        collector.failed += 1
        exc.diagnostics_id = collector.id
        raise
    finally:
        try:
            collector.save()
        except Exception:
            collector.saved = False
            # The caller receives diagnostics_saved=False; the failed sink cannot
            # record its own write failure.
        if failure is not None:
            failure.diagnostics_saved = collector.saved
        _current.reset(token)


def _elapsed_ms(started_ns: int) -> int:
    return round((time.monotonic_ns() - started_ns) / 1_000_000)


def _summary_metrics(feature: str, summary: object) -> dict[str, object]:
    """Select numeric/status-only result fields for local metric aggregation."""
    if feature == "capture":
        names = ("status", "parse_status", "database_status", "sync_state_status",
                 "requests_seen", "json_responses", "applications_found", "database_rows_written")
        values = {name: getattr(summary, name) for name in names if hasattr(summary, name)}
        if "status" in values:
            values["operation_status"] = values.pop("status")
        if "database_rows_written" in values:
            values["written_count"] = values.pop("database_rows_written")
        return values
    if feature == "sync":
        failure_details = getattr(summary, "failure_details", None) or []
        return {
            "operation_status": "dry_run" if getattr(summary, "dry_run", False) else
                                "partial" if failure_details else "success",
            "rows_seen": int(getattr(summary, "rows_seen", 0)),
            "rows_updated": int(getattr(summary, "rows_updated", 0)),
            "failed_count": len(failure_details),
            "dry_run": bool(getattr(summary, "dry_run", False)),
        }
    return {}
