from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from jat.executor.diagnostics.store import default_directory


class LlmInteractionLog:
    """Write metadata about model calls without persisting prompts or responses."""

    def __init__(self, operation: str) -> None:
        self.operation_id = uuid.uuid4().hex
        self.operation = operation
        self.path: Path | None = None
        try:
            now = datetime.now().astimezone()
            directory = default_directory() / now.strftime("%Y") / now.strftime("%m") / now.strftime("%d")
            directory.mkdir(parents=True, exist_ok=True)
            self.path = directory / f"resume-{operation}-{self.operation_id}.log"
        except OSError:
            # Diagnostics must never prevent a resume analysis from running.
            self.path = None

    def record(self, stage: str, **fields: object) -> None:
        if self.path is None:
            return
        row: dict[str, object] = {
            "operation_id": self.operation_id,
            "feature": "resume_analysis",
            "operation": self.operation,
            "time": datetime.now().astimezone().isoformat(timespec="seconds"),
            "stage": stage,
        }
        for key in (
            "attempt", "model", "endpoint_host", "endpoint_path", "request_bytes",
            "response_bytes", "http_status", "finish_reason", "elapsed_ms",
            "outcome", "error_type", "response_key_count",
            "first_comment_ms", "full_request_ms", "streamed_comment_count",
        ):
            value = fields.get(key)
            if isinstance(value, (str, int, float, bool)) or value is None:
                row[key] = value
        try:
            with self.path.open("a", encoding="utf-8", newline="\n") as output:
                output.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            self.path = None


def endpoint_metadata(base_url: str) -> tuple[str, str]:
    try:
        parsed = urlsplit(base_url)
        return parsed.hostname or "", parsed.path.rstrip("/")
    except ValueError:
        return "", ""
