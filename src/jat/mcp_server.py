"""Read-only MCP bridge to LeoJob's local job and application data."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from jat.agent import read_tools
from jat.privacy import assert_agent_request_safe


def create_server(
    *, database_path: Path, catalog_path: Path, marks_path: Path,
    host: str = "127.0.0.1", port: int = 8766,
) -> FastMCP:
    """Create an MCP server whose tools reuse LeoJob's validated read adapters."""
    server = FastMCP(
        "LeoJob", host=host, port=port,
        streamable_http_path="/mcp", json_response=True,
    )

    @server.tool()
    def jobs_search(
        query: str = "", industry: str = "", location: str = "", limit: int = 20,
    ) -> dict[str, Any]:
        """Search active job openings in LeoJob's local catalog."""
        args = read_tools.JobsSearchArgs(
            query=query, industry=industry, location=location, limit=limit,
        )
        return read_tools.jobs_search(
            args, database_path=database_path, catalog_path=catalog_path,
            marks_path=marks_path, privacy_checker=assert_agent_request_safe,
        )

    @server.tool()
    def jobs_recommend(
        query: str = "", industry: str = "", location: str = "", limit: int = 20,
    ) -> dict[str, Any]:
        """Recommend active jobs not marked as applied or rejected."""
        args = read_tools.JobsRecommendArgs(
            query=query, industry=industry, location=location, limit=limit,
        )
        return read_tools.jobs_recommend(
            args, database_path=database_path, catalog_path=catalog_path,
            marks_path=marks_path, privacy_checker=assert_agent_request_safe,
        )

    @server.tool()
    def job_detail(job_id: str) -> dict[str, Any]:
        """Read the bounded description and requirements for one catalog job."""
        args = read_tools.JobDetailArgs(job_id=job_id)
        return read_tools.job_detail(
            args, database_path=database_path, catalog_path=catalog_path,
            marks_path=marks_path, privacy_checker=assert_agent_request_safe,
        )

    @server.tool()
    def applications_search(
        query: str = "", status: str = "", limit: int = 20,
    ) -> dict[str, Any]:
        """Search recorded applications using display-safe fields only."""
        args = read_tools.ApplicationsSearchArgs(query=query, status=status, limit=limit)
        return read_tools.applications_search(
            args, database_path=database_path,
            privacy_checker=assert_agent_request_safe,
        )

    return server


def run_mcp_from_args(args: argparse.Namespace) -> None:
    server = create_server(
        database_path=args.database,
        catalog_path=args.catalog,
        marks_path=args.marks,
        host=args.host,
        port=args.port,
    )
    if args.transport == "streamable-http":
        print(
            f"LeoJob MCP listening at http://{args.host}:{args.port}/mcp "
            "(Streamable HTTP; read-only tools)", flush=True,
        )
    # stdio is a protocol channel: stdout must remain reserved for MCP frames.
    server.run(transport=args.transport)

