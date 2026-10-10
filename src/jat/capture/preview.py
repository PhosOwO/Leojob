from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

from jat.capture.importer import normalize_capture_payload
from jat.capture.rules import (
    CaptureRule,
    _candidate_paths,
    _first_status_at_path,
    _first_string_at_path,
    _get_path,
    applications_from_rule,
    load_all_rules,
)
from jat.company import default_catalog


_PERSONAL_TERMS = ("apply", "application", "deliver", "record", "my-apply", "myapply")
_EXCLUDED_TERMS = (
    "recommend", "position/list", "job/list", "search/position", "search/job", "hotjob",
    "announcement", "validate", "checkisauth", "authphone",
)


def preview_capture_directory(captures_dir: Path) -> list[dict[str, object]]:
    """Read captures and return structure-only rule diagnostics; never persist results."""
    rules = load_all_rules()
    catalog = default_catalog()
    previews: list[dict[str, object]] = []
    for path in sorted(captures_dir.glob("*-latest.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError
            payload = normalize_capture_payload(payload)
        except (OSError, ValueError, json.JSONDecodeError):
            previews.append({"capture": path.name, "readable": False, "candidates": []})
            continue

        raw_company = str(payload.get("company") or "")
        company = catalog.resolve_company_key(raw_company) or raw_company
        requests = payload.get("requests")
        candidates: list[dict[str, object]] = []
        if isinstance(requests, list):
            for request in requests:
                if not isinstance(request, dict):
                    continue
                url = str(request.get("url") or "")
                raw_route = urlparse(url).path
                lowered = raw_route.lower()
                if len(raw_route) > 240 or ";base64," in lowered or lowered.startswith("application/wasm"):
                    continue
                if not any(term in lowered for term in _PERSONAL_TERMS):
                    continue
                if any(term in lowered for term in _EXCLUDED_TERMS):
                    continue
                route = _safe_route(raw_route)

                response = request.get("responseJson")
                method = str(request.get("method") or "GET").upper()
                matching = next((rule for rule in rules if rule.company == company
                                 and rule.method == method and rule.url_contains in url), None)
                summary: dict[str, object] = {
                    "method": method,
                    "path": route,
                    "http_status": request.get("responseStatus"),
                    "response_present": response is not None,
                    "response_top_level": sorted(response.keys()) if isinstance(response, dict) else [],
                    "arrays": _array_summaries(response),
                    "rule_matched": matching is not None,
                }
                if matching is not None and response is not None:
                    summary["rule"] = _rule_summary(matching)
                    items = _get_path(response, matching.items_path)
                    summary["records"] = len(items) if isinstance(items, list) else 0
                    apps = applications_from_rule(payload, matching, diagnostics=False)
                    summary["parsed"] = len(apps)
                    summary["skipped"] = max(0, summary["records"] - len(apps))
                    if isinstance(items, list):
                        summary["field_coverage"] = _field_coverage(items, matching)
                    else:
                        summary["field_coverage"] = {"岗位": 0, "状态": 0, "申请ID": 0, "投递时间": 0}
                candidates.append(summary)

        previews.append({
            "capture": path.name,
            "readable": True,
            "company": company,
            "requests": len(requests) if isinstance(requests, list) else 0,
            "candidates": candidates,
        })
    return previews


def _rule_summary(rule: CaptureRule) -> dict[str, object]:
    return {
        "method": rule.method,
        "url_contains": rule.url_contains,
        "items_path": rule.items_path,
        "job_title_paths": list(rule.job_title_paths or (rule.job_title_path,)),
        "status_paths": list(rule.status_paths or (rule.status_path,)),
        "id_paths": list(rule.id_paths or ((rule.id_path,) if rule.id_path else ())),
        "applied_at_paths": list(rule.applied_at_paths or ((rule.applied_at_path,) if rule.applied_at_path else ())),
    }


def _field_coverage(items: list[object], rule: CaptureRule) -> dict[str, int]:
    paths = {
        "岗位": _candidate_paths(rule.job_title_path, rule.job_title_paths),
        "状态": _candidate_paths(rule.status_path, rule.status_paths),
        "申请ID": _candidate_paths(rule.id_path, rule.id_paths),
        "投递时间": _candidate_paths(rule.applied_at_path, rule.applied_at_paths),
    }
    counts = {name: 0 for name in paths}
    for item in items:
        if not isinstance(item, dict):
            continue
        if _first_string_at_path(item, paths["岗位"]):
            counts["岗位"] += 1
        if _first_status_at_path(item, paths["状态"], rule.status_map):
            counts["状态"] += 1
        if _first_string_at_path(item, paths["申请ID"]):
            counts["申请ID"] += 1
        if _first_string_at_path(item, paths["投递时间"]):
            counts["投递时间"] += 1
    return counts


def _array_summaries(value: object, prefix: str = "") -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(child, list):
                sample = next((item for item in child if isinstance(item, dict)), None)
                found.append({
                    "path": child_path,
                    "count": len(child),
                    "sample_fields": sorted(sample.keys()) if isinstance(sample, dict) else [],
                })
            found.extend(_array_summaries(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value[:5]):
            found.extend(_array_summaries(child, f"{prefix}[{index}]"))
    return found[:30]


def _safe_route(route: str) -> str:
    parts = []
    for part in route.split("/"):
        if re.fullmatch(r"\d{5,}|[0-9a-fA-F]{16,}|[0-9a-fA-F-]{36}", part):
            parts.append("<id>")
        else:
            parts.append(part)
    return "/".join(parts)
