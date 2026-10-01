from __future__ import annotations

from job_excel.adapters.dji import DJIAdapter
from job_excel.adapters.jd import JDAdapter
from job_excel.adapters.kuaishou import KuaishouAdapter
from job_excel.adapters.netease import NetEaseAdapter
from job_excel.adapters.registry import AdapterRegistry
from job_excel.adapters.tencent import TencentAdapter


def build_default_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    registry.register(TencentAdapter, aliases=["腾讯", "腾讯控股", "tencent"])
    registry.register(KuaishouAdapter, aliases=["快手", "kuaishou"])
    registry.register(NetEaseAdapter, aliases=["网易", "netease", "163"])
    registry.register(JDAdapter, aliases=["京东", "jd", "jingdong"])
    registry.register(DJIAdapter, aliases=["大疆", "dji"])
    return registry


__all__ = ["build_default_registry"]
