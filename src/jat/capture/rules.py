from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from jat.core.models import RawApplication


@dataclass(frozen=True)
class CaptureRule:
    company: str
    method: str
    url_contains: str
    items_path: str
    job_title_path: str
    status_path: str
    id_path: str | None = None
    applied_at_path: str | None = None
    status_map: dict[str, str] | None = None
    kind: str = "list"
    source: str = "builtin"


def default_builtin_rules_path() -> Path:
    return Path(__file__).with_name("rules.builtin.json")


def load_builtin_rules(path: Path | None = None) -> list[CaptureRule]:
    if path is not None:
        if not path.exists():
            return []
        return _rules_from_json_text(path.read_text(encoding="utf-8"))

    try:
        text = resources.files("jat.capture").joinpath("rules.builtin.json").read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError):
        return []
    return _rules_from_json_text(text)


def load_all_rules(*, builtin_path: Path | None = None) -> list[CaptureRule]:
    return load_builtin_rules(builtin_path)


def _rules_from_json_text(text: str) -> list[CaptureRule]:
    raw = json.loads(text)
    items = raw.get("rules") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return []

    rules: list[CaptureRule] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            rules.append(
                CaptureRule(
                    company=str(item["company"]).strip().lower(),
                    method=str(item.get("method") or "GET").upper(),
                    url_contains=str(item["url_contains"]).strip(),
                    items_path=str(item["items_path"]).strip(),
                    job_title_path=str(item["job_title_path"]).strip(),
                    status_path=str(item["status_path"]).strip(),
                    id_path=_optional_string(item.get("id_path")),
                    applied_at_path=_optional_string(item.get("applied_at_path")),
                    status_map=_string_map(item.get("status_map")),
                    kind=_optional_string(item.get("kind")) or "list",
                    source=_optional_string(item.get("source")) or "builtin",
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return rules


def save_builtin_rule(rule: CaptureRule, path: Path | None = None) -> CaptureRule:
    rules_path = path or default_builtin_rules_path()
    builtin_rule = replace(rule, source="builtin")
    rules = [existing for existing in load_builtin_rules(rules_path) if not _same_rule(existing, builtin_rule)]
    _write_rules(rules_path, [*rules, builtin_rule])
    return builtin_rule


def _write_rules(path: Path, rules: list[CaptureRule]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"rules": [asdict(item) for item in rules]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def applications_from_rules(
    capture: dict[str, object],
    *,
    company: str,
    rules: list[CaptureRule],
) -> tuple[list[RawApplication], CaptureRule | None]:
    for rule in rules:
        if rule.company != company:
            continue
        applications = applications_from_rule(capture, rule)
        if applications:
            return applications, rule
    return [], None


def applications_from_rule(capture: dict[str, object], rule: CaptureRule) -> list[RawApplication]:
    request = _find_request(capture, rule)
    if request is None:
        return []

    if rule.kind == "tencent_apply_process":
        return _tencent_applications_from_rule(capture, request, rule)

    items = _get_path(request.get("responseJson"), rule.items_path)
    if not isinstance(items, list):
        return []

    applications: list[RawApplication] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = _optional_string(_get_path(item, rule.job_title_path))
        status = _mapped_status(_get_path(item, rule.status_path), rule.status_map)
        if not title or not status:
            continue
        extra = dict(item)
        applied_at = _optional_string(_get_path(item, rule.applied_at_path))
        if applied_at:
            extra["applied_at"] = applied_at
        applications.append(
            RawApplication(
                company=rule.company,
                job_title=title,
                raw_status=status,
                source_id=_optional_string(_get_path(item, rule.id_path)),
                source_url=str(capture.get("pageUrl") or request.get("url") or ""),
                extra=extra,
            )
        )
    return applications


def _tencent_applications_from_rule(
    capture: dict[str, object],
    request: dict[str, object],
    rule: CaptureRule,
) -> list[RawApplication]:
    process = _get_path(request.get("responseJson"), rule.items_path)
    if not isinstance(process, dict):
        return []

    title = _optional_string(_get_path(process, rule.job_title_path))
    if not title:
        return []

    return [
        RawApplication(
            company=rule.company,
            job_title=title,
            raw_status=_tencent_raw_status(process),
            source_id=_optional_string(_get_path(process, rule.id_path)),
            source_url=str(capture.get("pageUrl") or request.get("url") or ""),
            extra=process,
        )
    ]


def validate_rule(capture: dict[str, object], rule: CaptureRule) -> list[RawApplication]:
    applications = applications_from_rule(capture, rule)
    if not applications:
        raise ValueError("rule did not extract applications")
    return applications


def _find_request(capture: dict[str, object], rule: CaptureRule) -> dict[str, object] | None:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return None
    for request in requests:
        if not isinstance(request, dict):
            continue
        method = str(request.get("method") or "GET").upper()
        url = str(request.get("url") or "")
        if method == rule.method and rule.url_contains in url and request.get("responseJson") is not None:
            return request
    return None


def _same_rule(left: CaptureRule, right: CaptureRule) -> bool:
    return (
        left.company == right.company
        and left.method == right.method
        and left.url_contains == right.url_contains
        and left.items_path == right.items_path
    )


def _get_path(value: object, path: str | None) -> object:
    if not path:
        return value
    current = value
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            current = current[int(part)]
        else:
            return None
    return current


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _string_map(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(item) for key, item in value.items()}


def _mapped_status(value: object, status_map: dict[str, str] | None) -> str | None:
    status = _optional_string(value)
    if not status:
        return None
    return (status_map or {}).get(status, status)


def _tencent_raw_status(process: dict[str, object]) -> str:
    assessment = _get_path(process, "assessmentInfo")
    if isinstance(assessment, dict) and _optional_string(assessment.get("testAddress")):
        return "测评"

    assessment_status = _optional_string(_get_path(process, "assessmentInfo.status"))
    if assessment_status and assessment_status != "0":
        return "测评"

    current_written_test = _get_path(process, "currentWrittenTest")
    if isinstance(current_written_test, dict) and any(_optional_string(value) for value in current_written_test.values()):
        return "笔试"

    written_test_status = _optional_string(_get_path(process, "writtenTestInfo.status"))
    if written_test_status and written_test_status != "0":
        return "笔试"

    current_status = _optional_string(_get_path(process, "currentStatus.status"))
    apply_process_type = _optional_string(_get_path(process, "currentStatus.applyProcessType"))
    if current_status or apply_process_type:
        parts = []
        if current_status:
            parts.append(f"currentStatus={current_status}")
        if apply_process_type:
            parts.append(f"applyProcessType={apply_process_type}")
        return " / ".join(parts)

    return "UNKNOWN"


def url_path_contains(url: str) -> str:
    parsed = urlparse(url)
    return parsed.path or url
