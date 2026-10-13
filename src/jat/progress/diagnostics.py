from __future__ import annotations

import json

from jat.executor import DiagnosticError, IssueSpec, record_exception
from jat.executor.diagnostics.classify import exception_kind
from jat.capture.diagnostics import ISSUES as CAPTURE_ISSUES
from jat.core.response import classify_response


ISSUES = {
    name: IssueSpec(f"progress.{name}", message, suggestion, certainty=certainty)
    for name, message, suggestion, certainty in [
        ("SESSION_MISSING", "未登录或 Session 未启用", "登录官网后重试", "confirmed"),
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
        ("REQUEST_FIELD_MISSING", "官网接口要求的请求字段未提供", "对照最近捕获的请求补齐该字段，再更新本地同步配置", "confirmed"),
    ]
}


def query_exception(exc: Exception, *, company: str) -> IssueSpec:
    kind = exception_kind(exc)
    issue = exc.issue if isinstance(exc, DiagnosticError) else ISSUES.get(kind) or CAPTURE_ISSUES.get(kind)
    if issue is not None and isinstance(exc, DiagnosticError) and issue.code == "progress.REQUEST_FIELD_MISSING":
        from dataclasses import replace
        import re

        required_field = str(exc.evidence.get("required_field") or "")
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", required_field):
            issue = replace(issue, message=(
                f"官网响应明确提示请求字段 {required_field} 缺失；请重新捕获成功的个人投递请求并更新本地 Session。"
            ))
    elif issue is not None and kind == "ENDPOINT_UNCONFIGURED" and str(exc).strip():
        from dataclasses import replace

        issue = replace(issue, message=str(exc).strip())
    event = record_exception(exc, issue=issue, company=company, action="保留旧进度和旧更新时间")
    return issue or IssueSpec("executor.UNEXPECTED_ERROR", event.message if event else "查询异常，原因尚未确认", "查看本地诊断日志", certainty="unknown")


def raise_if_login_invalid(response: object, http_status: int | None = 200) -> None:
    """Keep the established call name while validating all business outcomes."""
    classified = classify_response({"responseStatus": http_status, "responseJson": response,
                                    "responseBodyCaptured": True, "responseParseStatus": "json"})
    kind = classified.get("kind")
    if kind == "login_invalid":
        issue = ISSUES["AUTH_REJECTED"]
    elif kind == "permission_denied":
        issue = ISSUES["ACCESS_DENIED"]
    elif kind == "required_field_missing":
        issue = ISSUES["REQUEST_FIELD_MISSING"]
    elif kind == "business_rejected":
        issue = ISSUES["RESPONSE_REJECTED"]
    elif kind == "http_error":
        issue = CAPTURE_ISSUES["HTTP_ERROR"]
    elif kind != "valid":
        issue = CAPTURE_ISSUES["RESPONSE_UNDETERMINED"]
    else:
        return
    raise DiagnosticError(issue, {"http_status": classified.get("http_status"),
                                  "business_code": classified.get("business_code"),
                                  "required_field": classified.get("required_field"),
                                  "response_classification": kind})


def read_verified_json_response(response: object) -> object:
    """Read and validate one successful urllib response before adapter parsing."""
    http_status = getattr(response, "status", None)
    if http_status is None and callable(getattr(response, "getcode", None)):
        http_status = response.getcode()
    # urllib only returns normally when the HTTP request succeeded.
    if http_status is None:
        http_status = 200
    data = json.loads(response.read().decode("utf-8"))
    raise_if_login_invalid(data, int(http_status))
    return data
