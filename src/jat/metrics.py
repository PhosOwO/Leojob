from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from jat.executor.diagnostics.store import default_directory


def collect_metrics(
    *, diagnostics_dir: Path | None = None, since: str = "7d", feature: str = "all",
) -> dict[str, Any]:
    """Aggregate local diagnostic JSONL without returning evidence or personal data."""
    root = diagnostics_dir or default_directory()
    cutoff = _parse_since(since)
    batches: dict[str, list[dict[str, Any]]] = defaultdict(list)
    resume_calls: dict[str, list[dict[str, Any]]] = defaultdict(list)
    malformed = 0
    files_read = 0

    if root.exists():
        for path in root.rglob("*.log"):
            files_read += 1
            try:
                with path.open(encoding="utf-8") as stream:
                    for line in stream:
                        try:
                            row = json.loads(line)
                        except (json.JSONDecodeError, UnicodeDecodeError):
                            malformed += 1
                            continue
                        event_time = _event_time(row.get("time"))
                        if event_time is None or event_time < cutoff:
                            continue
                        if row.get("batch_uuid"):
                            if feature in ("all", row.get("feature")):
                                batches[str(row["batch_uuid"])].append(row)
                        elif row.get("feature") == "resume_analysis" and feature in ("all", "resume_analysis"):
                            resume_calls[str(row.get("operation_id") or path.name)].append(row)
            except (OSError, UnicodeError):
                continue

    report: dict[str, Any] = {
        "since": since,
        "files_read": files_read,
        "malformed_lines": malformed,
        "features": {},
    }

    by_feature: dict[str, list[list[dict[str, Any]]]] = defaultdict(list)
    for events in batches.values():
        if events:
            by_feature[str(events[0].get("feature") or "unknown")].append(events)

    for name, operations in sorted(by_feature.items()):
        stage_counts: dict[str, Counter[str]] = defaultdict(Counter)
        stage_durations: dict[str, list[float]] = defaultdict(list)
        issues: dict[str, set[str]] = defaultdict(set)
        statuses: Counter[str] = Counter()
        normal_end = failed_end = 0
        for events in operations:
            batch_id = str(events[0].get("batch_uuid"))
            final_event: dict[str, Any] | None = None
            operation_name = str(events[0].get("operation") or "")
            for event in events:
                code = str(event.get("error_code") or "")
                evidence = event.get("evidence") if isinstance(event.get("evidence"), dict) else {}
                stage_name = str(evidence.get("stage_name") or event.get("stage") or "unknown")
                if code.startswith("executor.STAGE_"):
                    state = code.removeprefix("executor.STAGE_").lower()
                    stage_counts[stage_name][state] += 1
                    duration = evidence.get("duration_ms")
                    if state in {"succeeded", "failed"} and isinstance(duration, (int, float)):
                        stage_durations[stage_name].append(float(duration))
                    if stage_name == operation_name and state in {"succeeded", "failed"}:
                        final_event = event
                elif code == "executor.OPERATION_RESULT":
                    status = evidence.get("operation_status")
                    if isinstance(status, str):
                        statuses[status] += 1
                elif code and event.get("severity") in {"warning", "error"}:
                    issues[code].add(batch_id)
            if final_event:
                if final_event.get("error_code") == "executor.STAGE_SUCCEEDED":
                    normal_end += 1
                else:
                    failed_end += 1

        report["features"][name] = {
            "operations": len(operations),
            "normal_return": normal_end,
            "exception_end": failed_end,
            "business_outcomes": dict(statuses),
            "stages": {
                stage: {
                    **dict(counts),
                    "duration_ms": _distribution(stage_durations.get(stage, [])),
                }
                for stage, counts in sorted(stage_counts.items())
            },
            "issue_batches": [
                {"code": code, "batches": len(batch_ids)}
                for code, batch_ids in sorted(issues.items(), key=lambda item: (-len(item[1]), item[0]))[:15]
            ],
        }

    if feature in ("all", "resume_analysis"):
        calls = list(resume_calls.values())
        outcomes: Counter[str] = Counter()
        elapsed: list[float] = []
        retries = 0
        for events in calls:
            attempt_numbers = [row.get("attempt") for row in events if isinstance(row.get("attempt"), int)]
            if any(attempt > 1 for attempt in attempt_numbers):
                retries += 1
            result_rows = [row for row in events if row.get("outcome")]
            if result_rows:
                final = max(result_rows, key=lambda row: int(row.get("attempt") or 0))
                outcomes[str(final["outcome"])] += 1
            for row in events:
                value = row.get("elapsed_ms")
                if isinstance(value, (int, float)):
                    elapsed.append(float(value))
        completed = sum(outcomes.values())
        report["features"]["resume_analysis"] = {
            "model_calls": len(calls),
            "calls_with_result": completed,
            "json_ok": outcomes.get("json_ok", 0),
            "json_parse_rate": _rate(outcomes.get("json_ok", 0), completed),
            "retried_calls": retries,
            "retry_rate": _rate(retries, len(calls)),
            "final_outcomes": dict(outcomes),
            "request_elapsed_ms": _distribution(elapsed),
        }

    if feature == "resume_analysis":
        report["features"] = {"resume_analysis": report["features"].get("resume_analysis", {})}
    return report


def format_metrics(report: dict[str, Any]) -> str:
    lines = [f"本机指标汇总（{report['since']}）", f"读取日志文件：{report['files_read']}；格式错误行：{report['malformed_lines']}"]
    features = report.get("features", {})
    for feature, data in features.items():
        lines.append("")
        if feature == "resume_analysis":
            lines.append(f"简历模型：调用 {data['model_calls']} 次；JSON 可解析 {data['json_ok']}/{data['calls_with_result']}（{_percent(data['json_parse_rate'])}）；重试 {data['retried_calls']} 次（{_percent(data['retry_rate'])}）")
            latency = data["request_elapsed_ms"]
            lines.append(f"  模型请求耗时：n={latency['n']}，P50={_ms(latency['p50'])}，P95={_ms(latency['p95'])}")
            lines.append(f"  最终结果：{_counter_text(data['final_outcomes'])}")
            continue
        lines.append(f"{feature}：{data['operations']} 批；正常返回 {data['normal_return']}；异常结束 {data['exception_end']}；业务结果 {_counter_text(data['business_outcomes'])}")
        for stage, values in data["stages"].items():
            states = ", ".join(f"{key}={values[key]}" for key in ("started", "succeeded", "failed", "skipped") if values.get(key))
            dist = values["duration_ms"]
            duration = f"；耗时 n={dist['n']} P50={_ms(dist['p50'])} P95={_ms(dist['p95'])}" if dist["n"] else ""
            lines.append(f"  {stage}: {states or '无生命周期事件'}{duration}")
        if data["issue_batches"]:
            lines.append("  涉及批次较多的问题：" + ", ".join(f"{item['code']} {item['batches']}批" for item in data["issue_batches"]))
    return "\n".join(lines)


def _parse_since(value: str) -> datetime:
    now = datetime.now().astimezone()
    match = re.fullmatch(r"(\d+)([dh])", value.strip().lower())
    if match:
        amount = int(match.group(1))
        return now - (timedelta(days=amount) if match.group(2) == "d" else timedelta(hours=amount))
    try:
        parsed_date = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("--since 请使用 7d、24h 或 YYYY-MM-DD 格式") from exc
    return datetime.combine(parsed_date, time.min, tzinfo=now.tzinfo)


def _event_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.astimezone() if parsed.tzinfo else parsed.astimezone()
    except ValueError:
        return None


def _distribution(values: list[float]) -> dict[str, float | int | None]:
    ordered = sorted(values)

    def percentile(fraction: float) -> float | None:
        if not ordered:
            return None
        index = max(0, math.ceil(fraction * len(ordered)) - 1)
        return round(ordered[index], 1)

    return {"n": len(ordered), "p50": percentile(0.5), "p95": percentile(0.95)}


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def _percent(value: float | None) -> str:
    return "无样本" if value is None else f"{value:.1%}"


def _ms(value: float | None) -> str:
    return "无样本" if value is None else f"{value:.0f}ms"


def _counter_text(value: dict[str, int]) -> str:
    return "、".join(f"{key} {count}" for key, count in value.items()) or "无"
