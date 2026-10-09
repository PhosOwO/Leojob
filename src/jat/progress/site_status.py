from __future__ import annotations

import json
from pathlib import Path


UI_STATUS = {
    "not_integrated": "未接入",
    "queryable": "可查询",
    "reauth_required": "需重新登录",
    "query_failed": "查询失败",
}


def read_site_statuses(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    statuses: dict[str, dict[str, str]] = {}
    for company, values in payload.items():
        if not isinstance(company, str) or not isinstance(values, dict):
            continue
        status = values.get("status")
        if status not in UI_STATUS:
            continue
        statuses[company] = {
            "status": str(status),
            "queried_at": str(values.get("queried_at") or ""),
            "diagnostics_id": str(values.get("diagnostics_id") or ""),
        }
    return statuses


def write_site_statuses(path: Path, updates: dict[str, dict[str, str]], diagnostics_id: str) -> None:
    statuses = read_site_statuses(path)
    for company, values in updates.items():
        statuses[company] = {
            **values,
            "queried_at": values.get("queried_at") or statuses.get(company, {}).get("queried_at", ""),
            "diagnostics_id": diagnostics_id,
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(statuses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
