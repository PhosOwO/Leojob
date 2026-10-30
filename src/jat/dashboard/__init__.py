"""Dashboard server public entry points."""

from jat.dashboard.data import read_opportunities
from jat.dashboard.page import STATIC_DIR, html_page, index_page
from jat.dashboard.server import (
    _build_handler,
    _is_local_client_address,
    run_dashboard_from_args,
)

__all__ = [
    "STATIC_DIR",
    "_build_handler",
    "_is_local_client_address",
    "html_page",
    "index_page",
    "read_opportunities",
    "run_dashboard_from_args",
]
