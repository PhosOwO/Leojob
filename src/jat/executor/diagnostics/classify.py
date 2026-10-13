from __future__ import annotations

import json
import sqlite3
import socket
from urllib.error import HTTPError, URLError

from jat.executor.diagnostics.models import DiagnosticError, IssueSpec


UNEXPECTED = IssueSpec("executor.UNEXPECTED_ERROR", "处理发生异常，原因尚未确认", "查看异常类型和代码位置后排查", certainty="unknown")
STORAGE_FAILED = IssueSpec("sync.DIAGNOSTIC_SAVE_FAILED", "操作详情保存失败", "检查本地诊断目录的访问权限与磁盘空间", severity="warning", certainty="unknown")


def exception_kind(exc: Exception) -> str:
    if isinstance(exc, HTTPError):
        return {401: "AUTH_REJECTED", 403: "ACCESS_DENIED", 404: "ENDPOINT_UNAVAILABLE",
                405: "METHOD_NOT_ALLOWED", 410: "ENDPOINT_UNAVAILABLE", 429: "RATE_LIMITED"}.get(exc.code, "RESPONSE_REJECTED")
    if isinstance(exc, json.JSONDecodeError):
        return "JSON_INVALID"
    if isinstance(exc, TimeoutError) or (isinstance(exc, URLError) and isinstance(exc.reason, (TimeoutError, socket.timeout))):
        return "REQUEST_TIMEOUT"
    if isinstance(exc, URLError):
        return "CONNECTION_FAILED"
    if isinstance(exc, PermissionError):
        return "FILE_ACCESS_DENIED"
    if isinstance(exc, NotImplementedError):
        return "ENDPOINT_UNCONFIGURED"
    if type(exc).__name__ == "AdapterSessionError":
        return "SESSION_MISSING"
    return "UNEXPECTED_ERROR"


def exception_evidence(exc: Exception) -> dict[str, object]:
    evidence: dict[str, object] = {"exception_type": type(exc).__name__}
    if isinstance(exc, sqlite3.Error):
        evidence.update(
            exception_message=str(exc),
            sqlite_errorname=getattr(exc, "sqlite_errorname", None),
            sqlite_errorcode=getattr(exc, "sqlite_errorcode", None),
        )
    if isinstance(exc, DiagnosticError):
        evidence.update(exc.evidence)
    if isinstance(exc, HTTPError):
        evidence.update(http_status=exc.code, url=exc.url)
        evidence.update(getattr(exc, "jat_response_evidence", {}))
    if isinstance(exc, json.JSONDecodeError):
        evidence.update(line=exc.lineno, column=exc.colno)
    return evidence
