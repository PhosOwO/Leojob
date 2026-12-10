from __future__ import annotations

import argparse
import json
import threading
from pathlib import Path

from jat.capture import applications_from_capture, capture_path, inspect_capture, load_capture
from jat.dashboard import run_dashboard_from_args
from jat.jd.collect import run_collect_jds_from_args
from jat.capture.ingest import ingest_capture_payload
from jat.capture.session_helper import run_session_helper_from_args
from jat.dashboard.data import maintain_application_data, sync_database
from jat.storage import export_workbook
from jat.metrics import collect_metrics, format_metrics


DEFAULT_OPPORTUNITIES_PATH = Path("assets") / "27秋招信息整理.xlsx"
DEFAULT_JD_DIR = Path("config") / "jd"
DEFAULT_DATABASE_PATH = Path("assets") / "applications.sqlite3"


def main() -> None:
    args = parse_args()
    if getattr(args, "command", None) == "session-helper":
        run_session_helper_from_args(args)
        return
    if getattr(args, "command", None) == "mcp":
        from jat.mcp_server import run_mcp_from_args

        run_mcp_from_args(args)
        return
    if getattr(args, "command", None) == "inspect-capture":
        inspect_capture_from_args(args)
        return
    if getattr(args, "command", None) == "metrics":
        report = collect_metrics(diagnostics_dir=args.diagnostics_dir, since=args.since, feature=args.feature)
        print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_metrics(report))
        return
    if getattr(args, "command", None) == "export-excel":
        export_workbook(args.database, args.output)
        print(f"Exported: {args.output}")
        return
    if getattr(args, "command", None) == "maintain-database":
        result = maintain_application_data(
            args.database,
            opportunity_catalog_path=args.job_catalog_snapshot,
            llm_config_path=args.llm_config,
        )
        print(f"归档无效岗位名记录: {result['invalid_titles_reconciled']}")
        print(f"更新公司显示名: {result['company_names_resolved']}")
        return
    if getattr(args, "command", None) == "dashboard":
        run_dashboard_from_args(args)
        return
    if getattr(args, "command", None) == "start":
        print(f"🦊小狸工作台已启动  http://{args.host}:{args.port}", flush=True)
        helper_args = argparse.Namespace(
            host=args.helper_host,
            port=args.helper_port,
            sessions=args.sessions,
            database=args.database,
            no_auto_ingest=False,
            llm_config=args.llm_config,
            token=None,
            quiet_startup=True,
        )
        helper_thread = threading.Thread(
            target=run_session_helper_from_args,
            args=(helper_args,),
            name="session-helper",
            daemon=True,
        )
        helper_thread.start()
        run_dashboard_from_args(args)
        return
    if getattr(args, "command", None) == "collect-jds":
        run_collect_jds_from_args(args)
        return
    if getattr(args, "command", None) == "ingest-capture":
        ingest_capture_from_args(args)
        return

    summary = sync_database(
        database_path=args.database,
        sessions_path=args.sessions,
        captures_dir=args.captures_dir,
        dry_run=args.dry_run,
    )
    mode = "DRY RUN" if summary.dry_run else {
        "success": "UPDATED",
        "warning": "PARTIAL",
        "partial": "PARTIAL",
        "failed": "FAILED",
    }.get(summary.diagnostics_status, "UPDATED")
    print(f"{mode}: {summary.database_path}")
    print(f"Table: {summary.table_name}")
    print(f"Rows seen: {summary.rows_seen}")
    print(f"Rows updated in database: {summary.rows_updated}")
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
    session_helper.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH, help="统一应用数据库路径。")
    session_helper.add_argument(
        "--no-auto-ingest",
        action="store_true",
        help="Only save capture/session data; do not import application records.",
    )
    session_helper.add_argument(
        "--llm-config",
        type=Path,
        default=Path("config") / "llm.toml",
        help="Path to local LLM config used for unknown capture discovery.",
    )
    session_helper.add_argument("--token", help="Optional fixed helper token. Defaults to a generated token.")

    mcp = subparsers.add_parser(
        "mcp",
        help="Expose LeoJob's read-only job and application tools over MCP Streamable HTTP.",
    )
    mcp.add_argument("--host", default="127.0.0.1", help="Bind host. Keep the default for local tunnel use.")
    mcp.add_argument("--port", type=int, default=8766, help="MCP server port.")
    mcp.add_argument(
        "--transport", choices=("stdio", "streamable-http"), default="streamable-http",
        help="MCP transport. Use stdio when an agent launches this local process.",
    )
    mcp.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH, help="Unified application database path.")
    mcp.add_argument(
        "--catalog", type=Path, default=Path("config") / "job_catalog_snapshot.json",
        help="LeoJob job catalog snapshot path.",
    )
    mcp.add_argument(
        "--marks", type=Path, default=Path("config") / "job_catalog_marks.json",
        help="LeoJob job catalog marks path.",
    )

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

    metrics = subparsers.add_parser(
        "metrics",
        help="Summarize local diagnostic logs without printing their evidence or personal data.",
    )
    metrics.add_argument("--since", default="7d", help="Time window: 7d, 24h, or YYYY-MM-DD.")
    metrics.add_argument(
        "--feature", choices=("all", "capture", "sync", "progress", "resume_analysis"),
        default="all", help="Only include one feature.",
    )
    metrics.add_argument("--diagnostics-dir", type=Path, help="Diagnostics root; defaults to the local .logs directory.")
    metrics.add_argument("--json", action="store_true", help="Print the aggregate report as JSON.")

    dashboard = subparsers.add_parser(
        "dashboard",
        help="Run a local page backed by the unified SQLite database.",
    )
    dashboard.add_argument("--host", default="127.0.0.1", help="Bind host. Keep the default for safety.")
    dashboard.add_argument("--port", type=int, default=8770, help="Bind port.")
    dashboard.add_argument("--demo", action="store_true", help="Run the shared Dashboard with isolated in-memory sample data.")
    dashboard.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH, help="统一应用数据库路径。")
    dashboard.add_argument(
        "--sessions",
        type=Path,
        default=Path("config") / "sessions.toml",
        help="Path to local session/cookie config.",
    )

    start = subparsers.add_parser(
        "start",
        help="Run the Dashboard and session helper together.",
    )
    start.add_argument("--host", default="127.0.0.1", help="Dashboard bind host. Keep the default for safety.")
    start.add_argument("--port", type=int, default=8770, help="Dashboard port.")
    start.add_argument("--helper-host", default="127.0.0.1", help="Helper bind host. Keep the default for safety.")
    start.add_argument("--helper-port", type=int, default=8765, help="Helper port.")
    start.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH, help="统一应用数据库路径。")
    start.add_argument("--sessions", type=Path, default=Path("config") / "sessions.toml", help="Path to local session/cookie config.")
    start.add_argument("--captures-dir", type=Path, default=Path("config") / "captures", help="Directory containing manual-query capture files.")
    start.add_argument("--jd-categories", type=Path, default=DEFAULT_JD_DIR / "jd_categories.json", help="Path to cached JD category analysis.")
    start.add_argument("--llm-config", type=Path, default=Path("config") / "llm.toml", help="Path to local LLM config. Environment variables override this file.")
    start.add_argument("--opportunities-excel", type=Path, default=None, help="Optional legacy opportunity workbook.")
    start.add_argument("--opportunities-sheet", default="27秋招正式批+提前批", help="Worksheet name for the industry opportunity panel.")
    dashboard.add_argument(
        "--captures-dir",
        type=Path,
        default=Path("config") / "captures",
        help="Directory containing manual-query capture files.",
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
        default=None,
        help="Optional legacy opportunity workbook (the job library now uses its local Tencent Docs snapshot).",
    )
    dashboard.add_argument(
        "--opportunities-sheet",
        default="27秋招正式批+提前批",
        help="Worksheet name for the industry opportunity panel.",
    )

    collect_jds = subparsers.add_parser(
        "collect-jds",
        help="Collect JD matches for applications in the database.",
    )
    collect_jds.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH, help="统一应用数据库路径。")
    collect_jds.add_argument(
        "--markdown",
        type=Path,
        default=DEFAULT_JD_DIR / "jd_matches.md",
        help="Markdown output path.",
    )
    collect_jds.add_argument("--timeout", type=int, default=30, help="HTTP timeout in seconds.")

    export_excel = subparsers.add_parser("export-excel", help="Export database records to an Excel file.")
    export_excel.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH, help="Unified application database path.")
    export_excel.add_argument("--output", type=Path, default=Path("assets") / "applications-export.xlsx", help="Export destination.")

    maintain = subparsers.add_parser(
        "maintain-database",
        help="Reconcile invalid capture titles and infer company display names.",
    )
    maintain.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH, help="Unified application database path.")
    maintain.add_argument(
        "--job-catalog-snapshot",
        type=Path,
        default=Path("config") / "job_catalog_snapshot.json",
        help="Local job catalog snapshot used as context for company-name inference.",
    )
    maintain.add_argument(
        "--llm-config",
        type=Path,
        default=Path("config") / "llm.toml",
        help="Path to local LLM config; environment variables override this file.",
    )

    ingest_capture = subparsers.add_parser(
        "ingest-capture",
        help="Save/parse a capture and update the unified application database.",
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
    ingest_capture.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH, help="统一应用数据库路径。")
    ingest_capture.add_argument(
        "--llm-config",
        type=Path,
        default=Path("config") / "llm.toml",
        help="Path to local LLM config used for unknown capture discovery.",
    )

    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH, help="统一应用数据库路径。")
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
    parser.add_argument("--dry-run", action="store_true", help="Run without saving database changes.")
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
        database_path=args.database,
        llm_config_path=args.llm_config,
    )
    print(summary.message)
    print(f"Capture: {summary.capture_status}; parse: {summary.parse_status}; session: {summary.session_status}")
    print(f"Database: {summary.database_status}; rows written: {summary.database_rows_written}; sync state: {summary.sync_state_status}")
    print(f"Diagnostics: {summary.diagnostics_id}; saved: {summary.diagnostics_saved}; result: {summary.diagnostics_status}")


if __name__ == "__main__":
    main()



