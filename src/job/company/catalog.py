from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from job.company.identity import normalize_company_key


@dataclass(frozen=True)
class CapabilityRule:
    adapter: str | None = None
    collector: str | None = None
    mode: str = "auto"


@dataclass(frozen=True)
class CompanyRule:
    key: str
    label: str
    aliases: tuple[str, ...]
    domains: tuple[str, ...]
    provider: str | None
    progress: CapabilityRule
    jd: CapabilityRule


@dataclass(frozen=True)
class ProviderRule:
    key: str
    label: str
    domains: tuple[str, ...]
    progress: CapabilityRule
    jd: CapabilityRule


class CompanyCatalog:
    def __init__(self, companies: list[CompanyRule], providers: list[ProviderRule]) -> None:
        self.companies = tuple(companies)
        self.providers = tuple(providers)

    @cached_property
    def companies_by_key(self) -> dict[str, CompanyRule]:
        return {company.key: company for company in self.companies}

    @cached_property
    def aliases(self) -> dict[str, str]:
        aliases: dict[str, str] = {}
        for company in self.companies:
            aliases[normalize_company_key(company.key)] = company.key
            aliases[normalize_company_key(company.label)] = company.key
            for alias in company.aliases:
                aliases[normalize_company_key(alias)] = company.key
        return aliases

    def resolve_company_key(self, value: str | None) -> str | None:
        normalized = normalize_company_key(value)
        return self.aliases.get(normalized)

    def company_for_host(self, host: str) -> CompanyRule | None:
        normalized_host = host.lower().strip()
        for company in self.companies:
            if any(_domain_matches(normalized_host, domain) for domain in company.domains):
                return company
        return None

    def provider_for_host(self, host: str) -> ProviderRule | None:
        normalized_host = host.lower().strip()
        for provider in self.providers:
            if any(_domain_matches(normalized_host, domain) for domain in provider.domains):
                return provider
        return None


def load_catalog(path: Path | None = None) -> CompanyCatalog:
    catalog_path = path or Path(__file__).with_name("catalog.json")
    raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    return CompanyCatalog(
        companies=[_parse_company(item) for item in raw.get("companies", []) if isinstance(item, dict)],
        providers=[_parse_provider(item) for item in raw.get("providers", []) if isinstance(item, dict)],
    )


def default_catalog() -> CompanyCatalog:
    return load_catalog()


def _parse_company(raw: dict[str, Any]) -> CompanyRule:
    return CompanyRule(
        key=str(raw["key"]).strip().lower(),
        label=str(raw.get("label") or raw["key"]).strip(),
        aliases=tuple(str(alias).strip() for alias in raw.get("aliases", []) if str(alias).strip()),
        domains=tuple(str(domain).strip().lower() for domain in raw.get("domains", []) if str(domain).strip()),
        provider=_optional_text(raw.get("provider")),
        progress=_parse_capability(raw.get("progress")),
        jd=_parse_capability(raw.get("jd")),
    )


def _parse_provider(raw: dict[str, Any]) -> ProviderRule:
    return ProviderRule(
        key=str(raw["key"]).strip().lower(),
        label=str(raw.get("label") or raw["key"]).strip(),
        domains=tuple(str(domain).strip().lower() for domain in raw.get("domains", []) if str(domain).strip()),
        progress=_parse_capability(raw.get("progress")),
        jd=_parse_capability(raw.get("jd")),
    )


def _parse_capability(raw: object) -> CapabilityRule:
    if not isinstance(raw, dict):
        return CapabilityRule()
    return CapabilityRule(
        adapter=_optional_text(raw.get("adapter")),
        collector=_optional_text(raw.get("collector")),
        mode=str(raw.get("mode") or "auto").strip().lower() or "auto",
    )


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _domain_matches(host: str, pattern: str) -> bool:
    if pattern.startswith("*."):
        suffix = pattern[2:]
        return host == suffix or host.endswith(f".{suffix}")
    return host == pattern or host.endswith(f".{pattern}")

