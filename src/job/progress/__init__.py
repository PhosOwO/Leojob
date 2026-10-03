from __future__ import annotations

from job.progress.dji import DJIAdapter
from job.progress.jd import JDAdapter
from job.progress.kuaishou import KuaishouAdapter
from job.progress.netease import NetEaseAdapter
from job.progress.registry import AdapterRegistry
from job.progress.tencent import TencentAdapter
from job.company import default_catalog


def build_default_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    catalog = default_catalog()
    aliases_by_key = {
        company.key: [company.label, *company.aliases]
        for company in catalog.companies
    }
    registry.register(TencentAdapter, aliases=aliases_by_key.get("tencent", ()))
    registry.register(KuaishouAdapter, aliases=aliases_by_key.get("kuaishou", ()))
    registry.register(NetEaseAdapter, aliases=aliases_by_key.get("netease", ()))
    registry.register(JDAdapter, aliases=aliases_by_key.get("jd", ()))
    registry.register(DJIAdapter, aliases=aliases_by_key.get("dji", ()))
    return registry


__all__ = ["build_default_registry"]



