"""Shared route context preserving handler configuration and patch seams."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

@dataclass(frozen=True, slots=True)
class DashboardRequestContext:
    """Resolve build-time closure values and live server-module dependencies."""

    closure_values: Mapping[str, Any]
    module_globals: Mapping[str, Any]

    def resolve(self, name: str) -> Any:
        if name in self.module_globals:
            return self.module_globals[name]
        return self.closure_values[name]
