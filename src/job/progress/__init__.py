from __future__ import annotations

from job.progress.dji import DJIAdapter
from job.progress.jd import JDAdapter
from job.progress.kuaishou import KuaishouAdapter
from job.progress.netease import NetEaseAdapter
from job.progress.registry import AdapterRegistry
from job.progress.tencent import TencentAdapter


def build_default_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    registry.register(TencentAdapter, aliases=["腾讯", "腾讯控股", "tencent"])
    registry.register(KuaishouAdapter, aliases=["快手", "kuaishou"])
    registry.register(NetEaseAdapter, aliases=["网易", "netease", "163"])
    registry.register(JDAdapter, aliases=["京东", "jd", "jingdong"])
    registry.register(DJIAdapter, aliases=["大疆", "dji"])
    return registry


__all__ = ["build_default_registry"]



