"""Opt-in provider format check using one synthetic JD and no database writes."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jat.agent.jd_import_tools import _parse_jd  # noqa: E402
from jat.resume import llm as llm_module  # noqa: E402
from jat.resume.llm import LlmConfig, load_llm_config  # noqa: E402


SYNTHETIC_COMPANY = "合成云端科技"
SYNTHETIC_JOB = "合成后端工程师"
SYNTHETIC_JD = """岗位职责：负责合成订单系统接口设计、实现和自动化测试。\n任职要求：熟悉 Python、REST API、关系型数据库与代码评审。\n工作地点：上海（合成评估地点）。"""
MAX_PROVIDER_REQUESTS = 2  # complete_json allows one bounded JSON-format repair.


def _host(config: LlmConfig) -> str:
    host = (urlsplit(config.base_url).hostname or "unknown").lower()
    return host if re.fullmatch(r"[a-z0-9.-]{1,253}", host) else "custom-" + hashlib.sha256(host.encode()).hexdigest()[:16]


def _fingerprint(config: LlmConfig, host: str) -> str:
    value = "|".join((host, config.model, str(config.timeout_seconds)))
    return hashlib.sha256(value.encode()).hexdigest()[:20]


def _model_label(value: str) -> str:
    return value if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}", value or "") else "model-" + hashlib.sha256(value.encode()).hexdigest()[:16]


def _version() -> str:
    for name in ("pydantic-ai-slim", "pydantic-ai"):
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            pass
    return "unknown"


def evaluate(config: LlmConfig, config_path: Path) -> dict[str, object]:
    original_urlopen = llm_module.request.urlopen
    request_count = 0

    def counted_urlopen(request, timeout):
        nonlocal request_count
        request_count += 1
        if request_count > MAX_PROVIDER_REQUESTS:
            raise RuntimeError("provider request limit exceeded")
        return original_urlopen(request, timeout=timeout)

    llm_module.request.urlopen = counted_urlopen
    started = time.monotonic()
    fields: dict[str, str] = {}
    error_category: str | None = None
    try:
        fields = _parse_jd(SYNTHETIC_JD, SYNTHETIC_COMPANY, SYNTHETIC_JOB, config_path)
    except Exception as exc:
        # Provider/response text may contain submitted content; record only a stable type.
        error_category = type(exc).__name__
    finally:
        llm_module.request.urlopen = original_urlopen
    elapsed_ms = max(0, int((time.monotonic() - started) * 1000))
    host = _host(config)
    valid = bool(fields and any(fields.get(key) for key in ("responsibilities", "requirements", "bonus", "description")))
    return {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pydantic_ai_version": _version(),
        "model": _model_label(config.model),
        "provider_host": host,
        "config_fingerprint": _fingerprint(config, host),
        "scenario_id": "synthetic_jd_structuring",
        "synthetic_only": True,
        "database_writes": 0,
        "request_limit": MAX_PROVIDER_REQUESTS,
        "provider_requests": request_count,
        "latency_ms": elapsed_ms,
        "schema_valid": valid,
        "nonempty_fields": sorted(key for key, value in fields.items() if value),
        "field_length_buckets": {
            key: "0" if not value else "1-199" if len(value) < 200 else "200-999" if len(value) < 1000 else "1000+"
            for key, value in fields.items()
        },
        "passed": valid and error_category is None and request_count <= MAX_PROVIDER_REQUESTS,
        "error_category": error_category,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="用一条合成 JD 验证配置模型的结构化格式；不写入业务数据库。")
    parser.add_argument("--run", action="store_true", help="授权发送一条合成 JD；最多两次 Provider 请求。")
    parser.add_argument("--config", type=Path, default=ROOT / "config" / "llm.toml")
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "agent_jd_provider_format.json")
    args = parser.parse_args()
    if not args.run:
        print("已加载一条合成 JD 场景；不会联网。加 --run 才会调用配置的模型服务。")
        return 0
    try:
        config = load_llm_config(args.config)
    except Exception:
        print("无法读取模型配置；未发送请求。")
        return 2
    print(f"即将发送 1 条合成 JD，最多 {MAX_PROVIDER_REQUESTS} 次请求；model={_model_label(config.model)} host={_host(config)}。")
    report = evaluate(config, args.config)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(args.output.name + ".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    print(f"格式验证{'通过' if report['passed'] else '失败'}；报告写入 {args.output}。")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
