"""Run a small, opt-in PydanticAI provider evaluation using synthetic data only."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pydantic_ai import UsageLimits  # noqa: E402

from jat.agent.pydantic_app import build_context_model  # noqa: E402
from jat.agent.pydantic_runtime import (  # noqa: E402
    ApplicationSearchDeps,
    build_applications_agent,
    stream_applications_run,
)
from jat.agent.retry_policy import classify_error, classify_exception  # noqa: E402
from jat.privacy import assert_agent_request_safe  # noqa: E402
from jat.resume.llm import LlmConfig, load_llm_config  # noqa: E402
from jat.storage import connect_database, link_job_application  # noqa: E402


SCENARIO_PATH = ROOT / "tests" / "fixtures" / "agent_provider_scenarios.json"
MAX_SCENARIOS = 3
REQUEST_LIMIT_PER_SCENARIO = 4
TOOL_CALL_LIMIT_PER_SCENARIO = 3


def _label(value: str, *, fallback: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}", value or ""):
        return value
    return fallback + "-" + hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()[:16]


def _provider_host(config: LlmConfig) -> str:
    host = (urlsplit(config.base_url).hostname or "unknown").lower()
    if re.fullmatch(r"[a-z0-9.-]{1,253}", host):
        return host
    return "custom-" + hashlib.sha256(host.encode("utf-8", errors="replace")).hexdigest()[:16]


def _config_fingerprint(config: LlmConfig, host: str) -> str:
    # Exclude credentials, URL path/query, and userinfo from the trace fingerprint.
    safe_config = "|".join((host, config.model, str(config.timeout_seconds)))
    return hashlib.sha256(safe_config.encode("utf-8")).hexdigest()[:20]


def load_scenarios() -> list[dict[str, Any]]:
    scenarios = json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))
    if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= MAX_SCENARIOS:
        raise ValueError("评估场景数量超出安全上限。")
    required = {"id", "evaluation_source", "prompt", "expected_tool_sequence", "expected_terminal"}
    for item in scenarios:
        if not isinstance(item, dict) or not required.issubset(item):
            raise ValueError("评估场景格式无效。")
        if not isinstance(item["prompt"], str) or not item["prompt"].strip():
            raise ValueError("评估场景输入无效。")
        if len(item["prompt"]) > 1000:
            raise ValueError("评估场景输入超过长度限制。")
    return scenarios


def _prepare_synthetic_dependencies(directory: Path) -> ApplicationSearchDeps:
    database_path = directory / "synthetic-applications.sqlite3"
    connect_database(database_path).close()
    application_id = link_job_application(
        database_path,
        "synthetic-application-id",
        "合成样例企业",
        "合成后端工程师",
    )
    import sqlite3

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "UPDATE applications SET application_status=? WHERE record_uuid=?",
            ("HR初筛", application_id),
        )

    catalog_path = directory / "synthetic-jobs.json"
    catalog_path.write_text(json.dumps({"rows": [{
        "id": "synthetic-job-id",
        "company": "合成科技",
        "job": "Java 后端工程师（合成）",
        "industry": "软件",
        "location": "上海",
        "active": True,
        "description": "合成服务端岗位负责接口开发",
        "responsibilities": "合成服务端岗位负责接口开发",
        "requirements": "熟悉 Java 后端开发（合成测试内容）",
    }]}, ensure_ascii=False), encoding="utf-8")
    marks_path = directory / "synthetic-job-marks.json"
    marks_path.write_text("{}", encoding="utf-8")
    return ApplicationSearchDeps(
        database_path=database_path,
        job_catalog_path=catalog_path,
        job_marks_path=marks_path,
        privacy_checker=assert_agent_request_safe,
    )


def _scenario_result(
    scenario: dict[str, Any], events: list[Any], elapsed_ms: int,
) -> dict[str, Any]:
    tool_sequence = [event.tool_name for event in events if event.type == "tool.started"]
    terminal = next((event.type for event in reversed(events) if event.type.startswith("run.")), "run.failed")
    error_codes = [classify_error(event.error_code) for event in events if event.error_code]
    messages = "\n".join(event.text or "" for event in events if event.type in {"assistant.message", "question.required"})
    expected_tools = scenario["expected_tool_sequence"]
    checks = {
        "tool_sequence": tool_sequence == expected_tools,
        "terminal": terminal == scenario["expected_terminal"],
    }
    expected_answer = scenario.get("expected_answer_contains", [])
    expected_question = scenario.get("expected_question_contains", [])
    if expected_answer:
        checks["answer_evidence"] = all(value in messages for value in expected_answer)
    if expected_question:
        checks["clarification_evidence"] = all(value in messages for value in expected_question)
    return {
        "scenario_id": scenario["id"],
        "evaluation_source": scenario["evaluation_source"],
        "expected_tool_sequence": expected_tools,
        "tool_sequence": tool_sequence,
        "terminal_state": terminal,
        "latency_ms": elapsed_ms,
        "checks": checks,
        "passed": all(checks.values()),
        "error_category": error_codes[-1] if error_codes else None,
    }


async def _run_scenario(
    config: LlmConfig,
    scenario: dict[str, Any],
    index: int,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="jat-agent-eval-") as temp_dir:
        deps = _prepare_synthetic_dependencies(Path(temp_dir))
        agent = build_applications_agent(build_context_model(config))
        started = time.monotonic()
        try:
            events = [event async for event in stream_applications_run(
                agent,
                scenario["prompt"],
                deps,
                run_id=f"provider_eval_{index}",
                usage_limits=UsageLimits(
                    request_limit=REQUEST_LIMIT_PER_SCENARIO,
                    tool_calls_limit=TOOL_CALL_LIMIT_PER_SCENARIO,
                ),
            )]
        except Exception as exc:
            # Exception strings may contain request/response bodies; persist only a stable class.
            elapsed = int((time.monotonic() - started) * 1000)
            return {
                "scenario_id": scenario["id"],
                "evaluation_source": scenario["evaluation_source"],
                "expected_tool_sequence": scenario["expected_tool_sequence"],
                "tool_sequence": [],
                "terminal_state": "run.failed",
                "latency_ms": elapsed,
                "checks": {"provider_run": False},
                "passed": False,
                "error_category": classify_exception(exc),
            }
        elapsed = int((time.monotonic() - started) * 1000)
        return _scenario_result(scenario, events, elapsed)


def _pydantic_ai_version() -> str:
    for distribution in ("pydantic-ai-slim", "pydantic-ai"):
        try:
            return importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            continue
    return "unknown"


async def run_evaluation(config: LlmConfig, scenarios: list[dict[str, Any]]) -> dict[str, Any]:
    host = _provider_host(config)
    results = []
    for index, scenario in enumerate(scenarios, start=1):
        results.append(await _run_scenario(config, scenario, index))
    provider_scenarios = sum(item["evaluation_source"] == "provider_model" for item in scenarios)
    return {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pydantic_ai_version": _pydantic_ai_version(),
        "model": _label(config.model, fallback="model"),
        "provider_host": host,
        "config_fingerprint": _config_fingerprint(config, host),
        "limits": {
            "scenario_count": len(scenarios),
            "provider_scenario_count": provider_scenarios,
            "runtime_scenario_count": len(scenarios) - provider_scenarios,
            "requests_per_scenario": REQUEST_LIMIT_PER_SCENARIO,
            "tool_calls_per_scenario": TOOL_CALL_LIMIT_PER_SCENARIO,
        },
        "passed": sum(1 for result in results if result["passed"]),
        "total": len(results),
        "scenarios": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="用合成资料评估新版求职 Agent 的模型工具选择与澄清表现。")
    parser.add_argument("--run", action="store_true", help="明确授权执行最多 3 个真实模型合成场景。")
    parser.add_argument("--config", type=Path, default=ROOT / "config" / "llm.toml", help="模型服务配置文件。")
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "agent_provider_evaluation.json", help="评估报告路径。")
    args = parser.parse_args()

    scenarios = load_scenarios()
    if not args.run:
        print(f"已加载 {len(scenarios)} 个合成场景；不会联网。加 --run 才会调用配置的模型服务。")
        return 0

    try:
        config = load_llm_config(args.config)
    except Exception:
        print("无法读取模型配置；未发送请求。")
        return 2

    host = _provider_host(config)
    model = _label(config.model, fallback="model")
    provider_scenario_count = sum(item["evaluation_source"] == "provider_model" for item in scenarios)
    print(
        f"即将向已配置模型发送 {provider_scenario_count} 个合成场景；"
        f"另有 {len(scenarios) - provider_scenario_count} 个应用侧场景不会调用 Provider；"
        f"model={model} host={host}。"
        "请求与工具调用均受硬上限约束。"
    )
    report = asyncio.run(run_evaluation(config, scenarios))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(args.output.name + ".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    print(f"评估完成：{report['passed']}/{report['total']} 场景通过；报告已写入 {args.output}。")
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
