from __future__ import annotations

from jat.jd.collectors.dji import collect_dji
from jat.jd.collectors.jingdong import collect_jingdong
from jat.jd.collectors.kuaishou import collect_kuaishou
from jat.jd.collectors.netease import collect_netease, netease_applications_from_capture
from jat.jd.collectors.tencent import collect_tencent

__all__ = [
    "collect_dji",
    "collect_jingdong",
    "collect_kuaishou",
    "collect_netease",
    "collect_tencent",
    "netease_applications_from_capture",
]


