from __future__ import annotations

import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from functools import wraps
from inspect import signature
from pathlib import Path

from jat.executor.diagnostics.classify import STORAGE_FAILED, UNEXPECTED, exception_evidence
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


@contextmanager
def stage(name: str, *, company: str | None = None, record_uuid: str | None = None):
    context = _current.get()
    if context is None:
        yield
        return
    token = _current.set(ExecutionContext(context.collector, name,
                                        context.company if company is None else company,
                                        context.record_uuid if record_uuid is None else record_uuid))
    try:
        record_step("开始处理")
        yield
    except Exception as exc:
        record_exception(exc)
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
                run.completed = getattr(summary, "excel_rows_updated", getattr(summary, "rows_updated", 0))
                if getattr(summary, "status", "synced") not in {"synced", "empty"}:
                    run.failed += 1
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
    failure = None
    try:
        yield collector
    except Exception as exc:
        failure = exc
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
            record_issue(STORAGE_FAILED, action="业务结果不受影响，诊断未保存")
        if failure is not None:
            failure.diagnostics_saved = collector.saved
        _current.reset(token)
