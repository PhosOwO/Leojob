from __future__ import annotations

import argparse
from pathlib import Path

from jat.progress import build_default_registry
from jat.capture import applications_from_capture, capture_path, inspect_capture, load_capture
from jat.core.config import load_session_configs
from jat.dashboard import run_dashboard_from_args
from jat.sync import sync_workbook
from jat.jd.collect import run_collect_jds_from_args
from jat.core.models import ExcelColumns
from jat.capture.ingest import ingest_capture_payload
from jat.capture.session_helper import run_session_helper_from_args


DEFAULT_EXCEL_PATH = Path("assets") / "progress.xlsx"
DEFAULT_OPPORTUNITIES_PATH = Path("assets") / "27秋招信息整理.xlsx"
DEFAULT_JD_DIR = Path("config") / "jd"


def main() -> None:
    args = parse_args()
    if getattr(args, "command", None) == "session-helper":
        run_session_helper_from_args(args)
        return
    if getattr(args, "command", None) == "inspect-capture":
        inspect_capture_from_args(args)
        return
    if getattr(args, "command", None) == "dashboard":
        run_dashboard_from_args(args)
        return
    if getattr(args, "command", None) == "collect-jds":
        run_collect_jds_from_args(args)
        return
    if getattr(args, "command", None) == "ingest-capture":
        ingest_capture_from_args(args)
        return

    registry = build_default_registry()
    sessions = load_session_configs(args.sessions)
    columns = ExcelColumns(
        company=args.company_column,
        job_title=args.job_column,
    )

    summary = sync_workbook(
        args.excel,
        sheet_name=args.sheet,
        registry=registry,
        sessions=sessions,
        columns=columns,
        captures_dir=args.captures_dir,
        dry_run=args.dry_run,
    )

    mode = "DRY RUN" if summary.dry_run else "UPDATED"
    print(f"{mode}: {summary.workbook_path}")
    print(f"Sheet: {summary.sheet_name}")
    print(f"Rows seen: {summary.rows_seen}")
    print(f"Rows updated: {summary.rows_updated}")
    for message in summary.messages:
        print(message)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Track job opportunities, applications, official progress, JDs, and resume targeting."
    )
    subparsers = parser.add_subparsers(dest="command")

    session_helper = subparsers.add_parser(
        "session-helper",
        help="Run a local helper that lets the Chrome extension write sessions.toml.",
    )
    session_helper.add_argument("--host", default="127.0.0.1", help="Bind host. Keep the default for safety.")
    session_helper.add_argument("--port", type=int, default=8765, help="Bind port.")
    session_helper.add_argument(
        "--sessions",
        type=Path,
        default=Path("config") / "sessions.toml",
        help="Path to local session/cookie config.",
    )
    session_helper.add_argument(
        "--excel",
        type=Path,
        default=DEFAULT_EXCEL_PATH,
        help="Path to the Excel workbook updated after capture import. Defaults to assets/progress.xlsx.",
    )
    session_helper.add_argument("--sheet", help="Worksheet name. Defaults to the active sheet.")
    session_helper.add_argument(
        "--no-auto-ingest",
        action="store_true",
        help="Only save capture/session data; do not update the Excel workbook after capture import.",
    )
    session_helper.add_argument(
        "--llm-config",
        type=Path,
        default=Path("config") / "llm.toml",
        help="Path to local LLM config used for unknown capture discovery.",
    )
    session_helper.add_argument("--token", help="Optional fixed helper token. Defaults to a generated token.")

    inspect_capture_parser = subparsers.add_parser(
        "inspect-capture",
        help="Analyze a saved browser capture and print candidate application APIs.",
    )
    inspect_capture_parser.add_argument("--company", required=True, help="Company key, for example: dji.")
    inspect_capture_parser.add_argument(
        "--captures-dir",
        type=Path,
        default=Path("config") / "captures",
        help="Directory containing <company>-latest.json capture files.",
    )
    inspect_capture_parser.add_argument("--capture", type=Path, help="Specific capture JSON file to inspect.")

    dashboard = subparsers.add_parser(
        "dashboard",
        help="Run a local page with one-click sync and assets/progress.xlsx table view.",
    )
    dashboard.add_argument("--host", default="127.0.0.1", help="Bind host. Keep the default for safety.")
    dashboard.add_argument("--port", type=int, default=8770, help="Bind port.")
    dashboard.add_argument(
        "--excel",
        type=Path,
        default=DEFAULT_EXCEL_PATH,
        help="Path to the Excel workbook. Defaults to assets/progress.xlsx.",
    )
    dashboard.add_argument("--sheet", help="Worksheet name. Defaults to the active sheet.")
    dashboard.add_argument(
        "--sessions",
        type=Path,
        default=Path("config") / "sessions.toml",
        help="Path to local session/cookie config.",
    )
    dashboard.add_argument(
        "--captures-dir",
        type=Path,
        default=Path("config") / "captures",
        help="Directory containing manual-query capture files.",
    )
    dashboard.add_argument(
        "--jd-matches",
        type=Path,
        default=DEFAULT_JD_DIR / "jd_matches.json",
        help="Path to collect-jds JSON output.",
    )
    dashboard.add_argument(
        "--jd-categories",
        type=Path,
        default=DEFAULT_JD_DIR / "jd_categories.json",
        help="Path to cached JD category analysis.",
    )
    dashboard.add_argument(
        "--llm-config",
        type=Path,
        default=Path("config") / "llm.toml",
        help="Path to local LLM config. Environment variables override this file.",
    )
    dashboard.add_argument(
        "--opportunities-excel",
        type=Path,
        default=DEFAULT_OPPORTUNITIES_PATH,
        help="Path to the campus opportunity workbook used by the industry panel. Defaults to assets/27秋招信息整理.xlsx.",
    )
    dashboard.add_argument(
        "--opportunities-sheet",
        default="27秋招正式批+提前批",
        help="Worksheet name for the industry opportunity panel.",
    )
    dashboard.add_argument("--company-column", default="公司", help="Column containing company names.")
    dashboard.add_argument("--job-column", default="岗位", help="Column containing job titles.")

    collect_jds = subparsers.add_parser(
        "collect-jds",
        help="Experimentally collect official JD matches for current applications.",
    )
    collect_jds.add_argument(
        "--excel",
        type=Path,
        default=DEFAULT_EXCEL_PATH,
        help="Path to the Excel workbook. Defaults to assets/progress.xlsx.",
    )
    collect_jds.add_argument("--sheet", help="Worksheet name. Defaults to the active sheet.")
    collect_jds.add_argument(
        "--captures-dir",
        type=Path,
        default=Path("config") / "captures",
        help="Directory containing <company>-latest.json capture files.",
    )
    collect_jds.add_argument("--company-column", default="公司", help="Column containing company names.")
    collect_jds.add_argument("--job-column", default="岗位", help="Column containing job titles.")
    collect_jds.add_argument("--status-column", default="官网进度", help="Column containing official status.")
    collect_jds.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_JD_DIR / "jd_matches.json",
        help="JSON output path.",
    )
    collect_jds.add_argument(
        "--markdown",
        type=Path,
        default=DEFAULT_JD_DIR / "jd_matches.md",
        help="Markdown output path.",
    )
    collect_jds.add_argument("--timeout", type=int, default=30, help="HTTP timeout in seconds.")

    ingest_capture = subparsers.add_parser(
        "ingest-capture",
        help="Save/parse a capture and update the progress workbook.",
    )
    ingest_capture.add_argument("--company", required=True, help="Company key, for example: pddglobalhr.")
    ingest_capture.add_argument(
        "--capture",
        type=Path,
        help="Specific capture JSON file. Defaults to config/captures/<company>-latest.json.",
    )
    ingest_capture.add_argument(
        "--captures-dir",
        type=Path,
        default=Path("config") / "captures",
        help="Directory containing <company>-latest.json capture files.",
    )
    ingest_capture.add_argument(
        "--sessions",
        type=Path,
        default=Path("config") / "sessions.toml",
        help="Path to local session/cookie config.",
    )
    ingest_capture.add_argument(
        "--excel",
        type=Path,
        default=DEFAULT_EXCEL_PATH,
        help="Path to the Excel workbook. Defaults to assets/progress.xlsx.",
    )
    ingest_capture.add_argument("--sheet", help="Worksheet name. Defaults to the active sheet.")
    ingest_capture.add_argument(
        "--llm-config",
        type=Path,
        default=Path("config") / "llm.toml",
        help="Path to local LLM config used for unknown capture discovery.",
    )

    parser.add_argument(
        "--excel",
        type=Path,
        default=DEFAULT_EXCEL_PATH,
        help="Path to the existing Excel workbook. Defaults to assets/progress.xlsx.",
    )
    parser.add_argument("--sheet", help="Worksheet name. Defaults to the active sheet.")
    parser.add_argument(
        "--sessions",
        type=Path,
        default=Path("config") / "sessions.toml",
        help="Path to local session/cookie config.",
    )
    parser.add_argument(
        "--captures-dir",
        type=Path,
        default=Path("config") / "captures",
        help="Directory containing manual-query capture files.",
    )
    parser.add_argument("--company-column", default="公司", help="Column containing company names.")
    parser.add_argument("--job-column", default="岗位", help="Column containing job titles.")
    parser.add_argument("--dry-run", action="store_true", help="Run without saving workbook changes.")
    args = parser.parse_args()
    return args


def inspect_capture_from_args(args: argparse.Namespace) -> None:
    path = args.capture or capture_path(args.captures_dir, args.company)
    if not path.exists():
        print(f"Capture not found: {path}")
        return

    capture = load_capture(path)
    applications = applications_from_capture(
        capture,
        company=args.company,
        provider=str(capture.get("provider") or "") or None,
    )
    if applications:
        print("Extracted applications:")
        for application in applications:
            print(f"  company = {application.company}")
            print(f"  job_title = {application.job_title or ''}")
            print(f"  raw_status = {application.raw_status}")
            if application.source_url:
                print(f"  source_url = {application.source_url}")
        return

    candidates = inspect_capture(capture)
    print(f"Capture: {path}")
    if not candidates:
        print("No application candidates found.")
        return

    for index, candidate in enumerate(candidates, start=1):
        print(f"Candidate {index}:")
        print(f"  method = {candidate.method}")
        print(f"  url = {candidate.relative_url}")
        print(f"  items_path = {candidate.items_path}")
        print(f"  job_title_path = {candidate.job_title_path}")
        print(f"  status_path = {candidate.status_path}")
        if candidate.id_path:
            print(f"  id_path = {candidate.id_path}")
        print(f"  score = {candidate.score}")


def ingest_capture_from_args(args: argparse.Namespace) -> None:
    path = args.capture or capture_path(args.captures_dir, args.company)
    if not path.exists():
        print(f"Capture not found: {path}")
        return

    payload = load_capture(path)
    _, summary = ingest_capture_payload(
        payload=payload,
        captures_dir=args.captures_dir,
        sessions_path=args.sessions,
        workbook_path=args.excel,
        sheet_name=args.sheet,
        columns=ExcelColumns(),
        llm_config_path=args.llm_config,
    )
    print(summary.message)


if __name__ == "__main__":
    main()



