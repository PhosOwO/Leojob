from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path


def default_directory(user_data_dir: Path | None = None) -> Path:
    """Return the diagnostics root, defaulting to ``.logs/`` in the project root.

    The tracker has no separate per-user data directory setting today. Keep the
    optional argument for callers that also resolve their capture location.
    """
    configured = os.environ.get("JAT_DIAGNOSTICS_DIR")
    if configured:
        return Path(configured).expanduser()
    project_root = Path(__file__).resolve().parents[4]
    if (project_root / "pyproject.toml").is_file():
        return project_root / ".logs"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "JobApplicationTracker" / ".logs"
    state_home = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return state_home / "job-application-tracker" / ".logs"


def save_report(directory: Path, report: dict[str, object]) -> Path:
    now = datetime.now().astimezone()
    target_dir = directory / now.strftime("%Y") / now.strftime("%m") / now.strftime("%d")
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{report['id']}.log"
    events = report.get("events") or [
        {"stage": "operation", "code": "executor.NO_EVENTS", "severity": "info",
         "message": "操作完成，未产生诊断事件", "suggestion": "", "evidence": {}, "resolved": True,
         "at": report.get("finished_at", "")}
    ]
    with path.open("x", encoding="utf-8", newline="\n") as output:
        for event in events:
            row = {
                "batch_uuid": report["id"],
                "time": event.get("at") or report.get("finished_at", ""),
                "feature": report["feature"],
                "operation": report["operation"],
                "stage": event.get("stage", "operation"),
                "severity": event.get("severity", "info"),
                "error_code": event.get("code", ""),
                "evidence": event.get("evidence", {}),
                "suggestion": event.get("suggestion", ""),
                "recovery_status": "recovered" if event.get("resolved") else "unresolved",
                "certainty": event.get("certainty", "confirmed"),
                "message": event.get("message", ""),
                "action": event.get("action", ""),
                "company": event.get("company", ""),
                "record_uuid": event.get("record_uuid", ""),
                "location": event.get("location", ""),
            }
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path
