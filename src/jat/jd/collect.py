from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from jat.company import default_catalog
from jat.jd.collectors import collect_dji, collect_jingdong, collect_kuaishou, collect_netease, collect_tencent
from jat.jd.matching import _error_match
from jat.jd.models import AppliedJob, JDMatch
from jat.jd.render import render_markdown
from jat.storage import list_applications, upsert_jd_matches


SUPPORTED_COLLECTORS = {"tencent", "netease", "kuaishou", "jd", "dji"}
TARGET_COMPANIES = [
    company.key
    for company in default_catalog().companies
    if company.jd.collector in SUPPORTED_COLLECTORS
]
Collector = Callable[[AppliedJob], JDMatch]


def run_collect_jds_from_args(args: argparse.Namespace) -> None:
    applied_jobs = [
        AppliedJob(
            company=str(row["company_key"]), company_label=str(row["company"]),
            title=str(row["job_title"]), raw_status=row.get("application_status"),
            source="database", source_id=str(row["record_uuid"]),
            extra=json.loads(row["extra_data"] or "{}"),
        )
        for row in list_applications(args.database)
    ]
    selected = [job for job in applied_jobs if job.company in TARGET_COMPANIES]
    matches = [collect_match(job, timeout=args.timeout) for job in selected]

    args.markdown.parent.mkdir(parents=True, exist_ok=True)
    upsert_jd_matches(args.database, [asdict(match) for match in matches])
    args.markdown.write_text(render_markdown(matches), encoding="utf-8")

    print(f"Saved JD records to {args.database}")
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
