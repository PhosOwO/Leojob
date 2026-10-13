from __future__ import annotations

UI_STATUS = {
    "not_integrated": "未接入",
    "queryable": "可查询",
    "auth_failed": "认证失败",
    # Old rows stored before recovery was unified should take the same
    # login-and-refresh path as newly failed queries.
    "unavailable": "认证失败",
    # Legacy values are mapped to the consolidated UI vocabulary.
    "reauth_required": "认证失败",
    "query_failed": "认证失败",
    "manual_required": "需手动更新",
}
