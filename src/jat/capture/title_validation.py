from __future__ import annotations

import re


_STATUS_TITLES = {
    "已激活", "未激活", "已投", "已投递", "已申请", "投递成功", "申请成功",
    "处理中", "待处理", "待审核", "审核中", "已撤回", "已结束", "已取消",
    "已拒绝", "不通过", "通过", "未通过", "open", "completed", "closed",
    "pending", "active", "inactive", "applied", "rejected", "withdrawn",
}
_STATUS_FIELD = re.compile(r"status|state|stage|progress|handle|流程|状态", re.I)


def is_valid_job_title(value: object, *, field_path: str | None = None, raw_status: str | None = None) -> bool:
    """Reject values that look like application state labels, not position names."""
    if not isinstance(value, str):
        return False
    title = " ".join(value.split()).strip()
    if not title or len(title) > 160:
        return False
    normalized = title.casefold().strip(" ._:-")
    status = " ".join(str(raw_status or "").split()).casefold().strip(" ._:-")
    if normalized in _STATUS_TITLES or (status and normalized == status):
        return False
    if field_path and _STATUS_FIELD.search(field_path):
        return False
    if re.fullmatch(r"(?:open|closed|completed|pending|active|inactive|\d+)", normalized, re.I):
        return False
    return True
