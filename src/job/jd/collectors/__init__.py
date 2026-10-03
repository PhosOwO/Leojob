from __future__ import annotations

from job.jd.collectors.dji import collect_dji
from job.jd.collectors.jingdong import collect_jingdong
from job.jd.collectors.kuaishou import collect_kuaishou
from job.jd.collectors.netease import collect_netease, netease_applications_from_capture
from job.jd.collectors.tencent import collect_tencent

__all__ = [
    "collect_dji",
    "collect_jingdong",
    "collect_kuaishou",
    "collect_netease",
    "collect_tencent",
    "netease_applications_from_capture",
]


