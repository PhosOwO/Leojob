"""Resolve a company display name from local opportunities and a recruitment host."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from jat.company import normalize_company_key
from jat.resume.llm import complete_json, load_llm_config


SYSTEM_PROMPT = """根据招聘官网域名，为公司选择合适的展示名称。
优先从给定的岗位机会公司名称中选择确实对应的名称；无法确认匹配时，根据域名生成简短、自然的公司名称。
不要把招聘平台、ATS、通用子域名（如 jobs、careers、campus-talent）当作公司名。
逐个处理输入 companies，原样返回 company_uuid。只输出 JSON：
{"companies":[{"company_uuid":"输入 UUID","matched_opportunity":"输入候选之一或 null","display_name":"2 到 40 个字符的公司名称"}]}。"""


def opportunity_company_names(path: Path | None) -> list[str]:
    if path is None or not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    names = {
        str(row.get("company") or "").strip()
        for row in rows
        if isinstance(row, dict) and row.get("active") is not False and str(row.get("company") or "").strip()
    }
    return sorted(names, key=str.casefold)[:500]


def company_display_context_hash(host: str, opportunity_names: list[str], model_key: str = "") -> str:
    payload = json.dumps(
        {"host": _host(host), "opportunities": sorted(opportunity_names, key=str.casefold), "model": model_key},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def suggest_company_display_names(
    companies: list[dict[str, str]],
    opportunity_names: list[str],
    *,
    config_path: Path | None = None,
) -> dict[str, tuple[str, str]]:
    """Return UUID -> (display name, source); failures use readable domain labels."""
    fallbacks = {
        item["company_uuid"]: display_name_from_host(item.get("host", ""))
        for item in companies
    }
    fallback_sources = {key: (name, "domain") for key, name in fallbacks.items()}
    safe_companies = [
        {"company_uuid": item["company_uuid"], "domain": _host(item.get("host", ""))}
        for item in companies
        if _host(item.get("host", ""))
    ]
    if not safe_companies:
        return fallback_sources
    try:
        config = load_llm_config(config_path)
        config = replace(config, timeout_seconds=min(config.timeout_seconds, 15))
        result = complete_json(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=json.dumps(
                {"companies": safe_companies, "opportunity_company_names": opportunity_names},
                ensure_ascii=False,
            ),
            config=config,
            diagnostic_operation="company_display_name",
            privacy_purpose="job_content",
        )
    except Exception:
        return fallback_sources

    rows = result.get("companies")
    if not isinstance(rows, list):
        return fallback_sources
    output = dict(fallback_sources)
    allowed_ids = {item["company_uuid"] for item in safe_companies}
    for row in rows:
        if not isinstance(row, dict):
            continue
        company_uuid = row.get("company_uuid")
        if not isinstance(company_uuid, str) or company_uuid not in allowed_ids:
            continue
        matched = row.get("matched_opportunity")
        if isinstance(matched, str):
            candidate = next((name for name in opportunity_names if name.casefold() == matched.strip().casefold()), None)
            if candidate:
                output[company_uuid] = (candidate, "opportunity")
                continue
        suggested = row.get("display_name")
        if isinstance(suggested, str):
            domain = next(item["domain"] for item in safe_companies if item["company_uuid"] == company_uuid)
            cleaned = _clean_name(suggested)
            if cleaned and len(cleaned) <= 40 and normalize_company_key(cleaned) != normalize_company_key(domain):
                output[company_uuid] = (cleaned, "llm")
    return output


def display_name_from_host(host: str) -> str:
    domain = _host(host)
    if not domain:
        return "未知公司"
    shared_ats_domains = (
        "feishu.cn", "larkoffice.com", "myworkdayjobs.com", "workday.com",
        "greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com",
        "bamboohr.com", "successfactors.com", "icims.com", "jobvite.com", "workable.com",
    )
    shared_ats = next((suffix for suffix in shared_ats_domains if domain == suffix or domain.endswith(f".{suffix}")), None)
    if shared_ats:
        prefix = domain[:-len(shared_ats)].strip(".")
        labels = prefix.split(".") if prefix else []
        ignored = {"www", "jobs", "job", "career", "careers", "campus", "talent", "hr", "apply", "recruit", "recruitment", "zhaopin", "ats"}
        labels = [part for part in labels if part.casefold() not in ignored]
        if labels:
            token = re.sub(r"[-_]+", " ", labels[0]).strip()
            return " ".join(part.capitalize() for part in token.split()) if token.isascii() else token
    labels = domain.split(".")
    multi_suffixes = {"co.uk", "com.cn", "com.hk", "com.tw", "com.sg", "co.jp", "com.au"}
    suffix_size = 2 if ".".join(labels[-2:]) in multi_suffixes else 1
    candidates = labels[:-suffix_size]
    ignored = {"www", "jobs", "job", "career", "careers", "campus", "talent", "hr", "apply", "recruit", "recruitment", "zhaopin", "ats"}
    candidates = [part for part in candidates if part.casefold() not in ignored]
    token = candidates[-1] if candidates else labels[0]
    token = re.sub(r"[-_]+", " ", token).strip()
    if not token:
        return "未知公司"
    if token.isascii():
        return " ".join(part.capitalize() for part in token.split())
    return token


def _host(value: str) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    parsed = urlparse(text if "://" in text else f"//{text}")
    host = (parsed.hostname or "").strip(".")
    if not host or len(host) > 253 or not re.fullmatch(r"[a-z0-9.-]+", host) or ".." in host:
        return ""
    if host.startswith("legacy:"):
        return ""
    return host


def _clean_name(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip().strip("`'\" ")
    if any(char in text for char in "\r\n<>/\\"):
        return ""
    return text


