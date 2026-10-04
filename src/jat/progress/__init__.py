from __future__ import annotations

from jat.progress.dji import DJIAdapter
from jat.progress.jd import JDAdapter
from jat.progress.kuaishou import KuaishouAdapter
from jat.progress.netease import NetEaseAdapter
from jat.progress.registry import AdapterRegistry
from jat.progress.tencent import TencentAdapter
from jat.company import default_catalog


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



