from __future__ import annotations

from jat.executor import DiagnosticError, IssueSpec, record_exception
from jat.executor.diagnostics.classify import exception_kind
from jat.capture.diagnostics import ISSUES as CAPTURE_ISSUES


ISSUES = {
    name: IssueSpec(f"progress.{name}", message, suggestion, certainty=certainty)
    for name, message, suggestion, certainty in [
        ("SESSION_MISSING", "未配置可用的登录凭据", "登录官网并重新保存", "confirmed"),
        ("AUTH_REJECTED", "官网登录验证失败", "重新登录后重试", "confirmed"),
        ("SESSION_EXPIRED", "官网登录已过期", "重新登录后重试", "confirmed"),
        ("ACCESS_DENIED", "官网拒绝访问，具体原因尚未确认", "检查权限、登录状态或风控提示", "unknown"),
        ("ENDPOINT_UNCONFIGURED", "尚未配置已验证的官网查询接口", "在官网查询并捕获接口", "confirmed"),
        ("ENDPOINT_UNAVAILABLE", "官网接口不存在或不支持当前请求方式", "重新捕获或核对查询接口", "confirmed"),
        ("RATE_LIMITED", "官网限制查询频率", "稍后再试", "confirmed"),
        ("REQUEST_TIMEOUT", "官网查询超时", "稍后重试并检查网络", "confirmed"),
        ("CONNECTION_FAILED", "无法连接官网", "检查网络连接", "confirmed"),
        ("RESPONSE_REJECTED", "官网返回异常或业务失败", "检查响应状态及业务错误码", "confirmed"),
    ]
}


def query_exception(exc: Exception, *, company: str) -> IssueSpec:
    kind = exception_kind(exc)
    issue = exc.issue if isinstance(exc, DiagnosticError) else ISSUES.get(kind) or CAPTURE_ISSUES.get(kind)
    event = record_exception(exc, issue=issue, company=company, action="保留旧进度和旧更新时间")
    return issue or IssueSpec("executor.UNEXPECTED_ERROR", event.message if event else "查询异常，原因尚未确认", "查看本地诊断日志", certainty="unknown")
