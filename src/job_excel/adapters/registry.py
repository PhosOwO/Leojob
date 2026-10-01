from __future__ import annotations

from collections.abc import Iterable

from job_excel.adapters.base import CompanyAdapter
from job_excel.models import SessionConfig


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapter_types: dict[str, type[CompanyAdapter]] = {}
        self._aliases: dict[str, str] = {}

    def register(
        self,
        adapter_type: type[CompanyAdapter],
        *,
        aliases: Iterable[str] = (),
    ) -> None:
        key = normalize_company(adapter_type.company)
        self._adapter_types[key] = adapter_type
        self._aliases[key] = key

        for alias in aliases:
            self._aliases[normalize_company(alias)] = key

    def create(
        self,
        company: str,
        sessions: dict[str, SessionConfig],
    ) -> CompanyAdapter | None:
        key = self.resolve(company)
        if key is None:
            return None
        adapter_type = self._adapter_types[key]
        return adapter_type(sessions.get(key))

    def resolve(self, company: str) -> str | None:
        return self._aliases.get(normalize_company(company))

    def companies(self) -> list[str]:
        return sorted(self._adapter_types)


def normalize_company(value: str | None) -> str:
    if value is None:
        return ""
    return value.strip().lower().replace(" ", "").replace("　", "")
