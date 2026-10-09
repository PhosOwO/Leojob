from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Literal


def timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


@dataclass(frozen=True)
class IssueSpec:
    code: str
    message: str
    suggestion: str
    severity: Literal["info", "warning", "error"] = "error"
    certainty: Literal["confirmed", "unknown"] = "confirmed"


class DiagnosticError(RuntimeError):
    def __init__(self, issue: IssueSpec, evidence: dict[str, object] | None = None):
        super().__init__(issue.message)
        self.issue = issue
        self.evidence = evidence or {}


@dataclass
class DiagnosticEvent:
    stage: str
    code: str
    message: str
    severity: str
    certainty: str = "confirmed"
    suggestion: str = ""
    action: str = ""
    company: str = ""
    record_uuid: str = ""
    evidence: dict[str, object] = field(default_factory=dict)
    location: str = ""
    resolved: bool = False
    at: str = field(default_factory=timestamp)

    def to_payload(self) -> dict[str, object]:
        return asdict(self)
