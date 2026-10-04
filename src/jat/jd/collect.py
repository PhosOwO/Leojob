from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from openpyxl import load_workbook

from jat.company import default_catalog
from jat.capture import applications_from_capture, capture_path, load_capture
from jat.jd.collectors import (
    collect_dji,
    collect_jingdong,
    collect_kuaishou,
    collect_netease,
    collect_tencent,
    netease_applications_from_capture,
)
from jat.jd.common import _optional_string
from jat.jd.matching import _error_match, _normalize_title, _title_score
from jat.jd.models import AppliedJob, JDMatch
from jat.jd.render import render_markdown


SUPPORTED_COLLECTORS = {"tencent", "netease", "kuaishou", "jd", "dji"}
TARGET_COMPANIES = [
    company.key
    for company in default_catalog().companies
    if company.jd.collector in SUPPORTED_COLLECTORS
]
COMPANY_ALIASES = {
    alias: company.key
    for company in default_catalog().companies
    for alias in [company.label, *company.aliases]
}
Collector = Callable[[AppliedJob], JDMatch]


def run_collect_jds_from_args(args: argparse.Namespace) -> None:
    applied_jobs = _load_applied_jobs(
        excel_path=args.excel,
        sheet_name=args.sheet,
        captures_dir=args.captures_dir,
        company_column=args.company_column,
        job_column=args.job_column,
        status_column=args.status_column,
    )
    selected = [job for job in applied_jobs if job.company in TARGET_COMPANIES]
    matches = [collect_match(job, timeout=args.timeout) for job in selected]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.markdown.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps([asdict(match) for match in matches], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    args.markdown.write_text(render_markdown(matches), encoding="utf-8")

    print(f"Wrote {args.output}")
    print(f"Wrote {args.markdown}")
    for match in matches:
        print(f"{match.company_label}: {match.status} ({match.confidence:.2f}) {match.matched_title or ''}")


def collect_match(job: AppliedJob, *, timeout: int = 30) -> JDMatch:
    collectors = _collectors(timeout)
    collector = collectors.get(job.company)
    if collector is None:
        return _error_match(job, "unsupported company")

    try:
        return collector(job)
    except Exception as exc:  # noqa: BLE001 - experiment report should keep going.
        return _error_match(job, f"{type(exc).__name__}: {exc}")


def _collectors(timeout: int) -> dict[str, Collector]:
    return {
        "tencent": lambda job: collect_tencent(job, timeout=timeout),
        "dji": lambda job: collect_dji(job, timeout=timeout),
        "jd": lambda job: collect_jingdong(job, timeout=timeout),
        "netease": lambda job: collect_netease(job, timeout=timeout),
        "kuaishou": lambda job: collect_kuaishou(job, timeout=timeout),
    }


def _load_applied_jobs(
    *,
    excel_path: Path,
    sheet_name: str | None,
    captures_dir: Path,
    company_column: str,
    job_column: str,
    status_column: str,
) -> list[AppliedJob]:
    jobs = _load_excel_jobs(excel_path, sheet_name, company_column, job_column, status_column)
    by_company = {job.company: job for job in jobs}
    for company in TARGET_COMPANIES:
        path = capture_path(captures_dir, company)
        if not path.exists():
            continue
        capture = load_capture(path)
        applications = applications_from_capture(
            capture,
            company=company,
            provider=str(capture.get("provider") or "") or None,
        )
        if company == "netease":
            applications = netease_applications_from_capture(capture) or applications
        if not applications:
            continue
        existing = by_company.get(company)
        app = _best_application_for_existing(applications, existing)
        extra = dict(app.extra)
        if company == "tencent":
            profile = _find_capture_response(capture, "/resume/getResumeProfile")
            if isinstance(profile, dict):
                extra["resumeProfile"] = profile.get("data")
                if isinstance(profile.get("data"), dict):
                    extra["recruiProjectTxt"] = profile["data"].get("recruiProjectTxt")
        by_company[company] = AppliedJob(
            company=company,
            company_label=existing.company_label if existing else company,
            title=app.job_title or (existing.title if existing else ""),
            raw_status=app.raw_status or (existing.raw_status if existing else None),
            source="capture",
            source_id=app.source_id,
            extra=extra,
        )
    return list(by_company.values())


def _load_excel_jobs(
    excel_path: Path,
    sheet_name: str | None,
    company_column: str,
    job_column: str,
    status_column: str,
) -> list[AppliedJob]:
    workbook = load_workbook(excel_path)
    sheet = workbook[sheet_name] if sheet_name else workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return []
    header = {str(value): index for index, value in enumerate(rows[0]) if value}
    jobs: list[AppliedJob] = []
    for row in rows[1:]:
        company_label = _cell(row, header.get(company_column))
        title = _cell(row, header.get(job_column))
        if not company_label or not title:
            continue
        company = COMPANY_ALIASES.get(company_label, company_label.lower())
        jobs.append(
            AppliedJob(
                company=company,
                company_label=company_label,
                title=title,
                raw_status=_cell(row, header.get(status_column)),
            )
        )
    return jobs


def _best_application_for_existing(applications: list[Any], existing: AppliedJob | None) -> Any:
    if not applications:
        raise ValueError("applications must not be empty")
    if existing is None or not existing.title:
        return applications[0]

    ranked = []
    for application in applications:
        title = _optional_string(getattr(application, "job_title", None)) or ""
        ranked.append((_title_score(_normalize_title(existing.title), _normalize_title(title)), application))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked[0][1]


def _find_capture_response(capture: dict[str, Any], url_part: str) -> dict[str, Any] | None:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return None
    for item in requests:
        if not isinstance(item, dict):
            continue
        if url_part in str(item.get("url") or "") and isinstance(item.get("responseJson"), dict):
            return item["responseJson"]
    return None


def _cell(row: tuple[Any, ...], index: int | None) -> str | None:
    if index is None or index >= len(row):
        return None
    return _optional_string(row[index])


