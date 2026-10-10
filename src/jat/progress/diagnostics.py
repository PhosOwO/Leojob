from __future__ import annotations

import re

from jat.executor import DiagnosticError, IssueSpec, record_exception
from jat.executor.diagnostics.classify import exception_kind
from jat.capture.diagnostics import ISSUES as CAPTURE_ISSUES


ISSUES = {
    name: IssueSpec(f"progress.{name}", message, suggestion, certainty=certainty)
    for name, message, suggestion, certainty in [
        ("SESSION_MISSING", "登录配置缺失", "登录官网后重试", "confirmed"),
        ("AUTH_REJECTED", "官网拒绝了认证信息，具体原因未确认", "检查官网响应和本地会话配置", "unknown"),
        ("SESSION_EXPIRED", "登录已过期", "重新登录后重试", "confirmed"),
        ("ACCESS_DENIED", "官网拒绝访问", "检查权限或官网提示", "unknown"),
        ("ENDPOINT_UNCONFIGURED", "尚未配置查询接口", "先捕获官网查询接口", "confirmed"),
        ("METHOD_NOT_ALLOWED", "HTTP 405：官网不接受当前查询请求方式，无法据此判断会话是否过期", "核对最新抓包中的请求地址和方法", "confirmed"),
        ("ENDPOINT_UNAVAILABLE", "查询接口不可用", "重新捕获查询接口", "confirmed"),
        ("RATE_LIMITED", "查询频率受限", "稍后重试", "confirmed"),
        ("REQUEST_TIMEOUT", "查询超时", "检查网络后重试", "confirmed"),
        ("CONNECTION_FAILED", "无法连接官网", "检查网络后重试", "confirmed"),
        ("RESPONSE_REJECTED", "官网拒绝本次查询，具体原因未确认", "检查官网响应和接口配置", "unknown"),
    ]
}


def query_exception(exc: Exception, *, company: str) -> IssueSpec:
    kind = exception_kind(exc)
    issue = exc.issue if isinstance(exc, DiagnosticError) else ISSUES.get(kind) or CAPTURE_ISSUES.get(kind)
    event = record_exception(exc, issue=issue, company=company, action="保留旧进度和旧更新时间")
    return issue or IssueSpec("executor.UNEXPECTED_ERROR", event.message if event else "查询异常，原因尚未确认", "查看本地诊断日志", certainty="unknown")


def raise_if_login_invalid(response: object) -> None:
    """Raise only when a structured official response clearly rejects login."""
    if not isinstance(response, dict):
        return
    candidates = [response]
    if isinstance(response.get("data"), dict):
        candidates.append(response["data"])
    for candidate in candidates:
        code = candidate.get("code")
        message = str(candidate.get("message") or candidate.get("msg") or "")
        if re.search(r"(?:登录|会话).{0,8}(?:过期|失效)|session\s*expired", message, re.I):
            raise DiagnosticError(ISSUES["SESSION_EXPIRED"], {"business_code": code})
        if str(code).strip() == "401" or re.search(
            r"未登录|请先登录|请重新登录|not\s*login|unauthorized", message, re.I
        ):
            raise DiagnosticError(ISSUES["AUTH_REJECTED"], {"business_code": code})
