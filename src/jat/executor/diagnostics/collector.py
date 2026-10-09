from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from jat.executor.diagnostics.models import DiagnosticEvent, timestamp
from jat.executor.diagnostics.store import save_report


MAX_EVENTS = 10000


@dataclass
class Collector:
    feature: str
    operation: str
    directory: Path
    id: str = field(default_factory=lambda: str(uuid4()))
    started_at: str = field(default_factory=timestamp)
    events: list[DiagnosticEvent] = field(default_factory=list)
    completed: int = 0
    failed: int = 0
    dropped_events: int = 0
    saved: bool = False
    reported_exceptions: list[Exception] = field(default_factory=list, repr=False)

    def add(self, event: DiagnosticEvent) -> None:
        if len(self.events) < MAX_EVENTS:
            self.events.append(event)
        else:
            self.dropped_events += 1
            if event.severity != "info":
                index = next((index for index, previous in enumerate(self.events) if previous.severity == "info"), None)
                if index is not None:
                    self.events.pop(index)
                    self.events.append(event)

    @property
    def status(self) -> str:
        if self.failed or any(event.severity == "error" and not event.resolved for event in self.events):
            return "partial" if self.completed else "failed"
        if self.dropped_events or any(event.severity == "warning" and not event.resolved for event in self.events):
            return "warning"
        return "success"

    def payload(self) -> dict[str, object]:
        return {"id": self.id, "feature": self.feature, "operation": self.operation,
                "started_at": self.started_at, "finished_at": timestamp(), "status": self.status,
                "completed": self.completed, "failed": self.failed, "dropped_events": self.dropped_events,
                "events": [event.to_payload() for event in self.events]}

    def save(self) -> None:
        save_report(self.directory, self.payload())
        self.saved = True
