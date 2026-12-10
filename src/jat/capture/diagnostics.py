"""Capture-specific issue definitions and structural diagnostics."""
from __future__ import annotations

import json
import re

from jat.executor import IssueSpec, record_exception, record_issue
from jat.core.response import classify_response


ISSUES = {
    name: IssueSpec(f"capture.{name}", message, suggestion, severity=severity)
    for name, message, suggestion, severity in [
        ("LISTENER_FAILED", "页面监听启动失败", "重新开始捕获", "error"),
        ("NO_REQUESTS", "本次没有捕获到请求", "进入我的投递页并重新查询", "error"),
        ("RESPONSE_BODY_MISSING", "相关请求缺少响应正文", "重新进入投递页查询后保存", "error"),
        ("BUFFER_TRUNCATED", "捕获缓存达到上限，数据可能不完整", "重新捕获投递页所需请求", "warning"),
        ("HELPER_UNREACHABLE", "无法连接本地助手", "启动本地助手后重试", "error"),
        ("HELPER_AUTH_REJECTED", "本地助手拒绝连接凭据", "重新配置本地助手连接", "error"),
        ("RESPONSE_NOT_JSON", "响应正文不是 JSON", "检查是否返回登录页或其他页面", "error"),
        ("JSON_INVALID", "响应 JSON 格式无效", "检查响应格式和解析位置", "error"),
        ("APPLICATION_ENDPOINT_NOT_FOUND", "未识别到个人投递接口", "查看候选接口和字段结构", "error"),
        ("ENDPOINT_CONFLICT", "候选接口的投递结果存在冲突", "核对候选接口的流程与状态", "error"),
        ("ITEMS_PATH_MISMATCH", "规则的数据路径与响应结构不符", "重新识别或修正规则路径", "error"),
        ("REQUEST_FIELD_MISSING", "官网接口要求的请求字段缺失", "检查捕获请求中的字段并更新本地会话配置", "error"),
        ("RESPONSE_REJECTED", "官网接口明确拒绝本次请求", "检查官网响应和捕获请求配置", "error"),
        ("HTTP_ERROR", "官网接口返回 HTTP 错误", "查看状态码并重新捕获成功响应", "error"),
        ("LOGIN_INVALID", "响应明确提示登录或会话失效", "根据官网提示重新登录并重新查询", "error"),
        ("PERMISSION_DENIED", "官网接口拒绝当前权限", "确认当前账号是否有权查看投递记录", "error"),
        ("RESPONSE_UNDETERMINED", "无法确认官网响应是否成功", "保留已有记录并检查响应结构", "warning"),
        ("BUILTIN_RULES_INVALID", "本地已验证规则无法读取", "检查本地规则文件并重新识别", "error"),
        ("JOB_FIELD_MISSING", "投递记录缺少可识别的岗位名称", "检查岗位字段路径", "warning"),
        ("APPLICATION_ID_MISSING", "官网记录没有可验证的申请 ID", "检查投递时间和稳定职位字段能否构成本地匹配指纹", "warning"),
        ("STATUS_FIELD_MISSING", "投递记录缺少可识别的状态字段", "检查状态字段路径", "warning"),
        ("STATUS_UNMAPPED", "官网状态尚无明确文字解释", "补充状态文字映射", "warning"),
        ("COMPANY_UNCERTAIN", "公司名称尚未确认", "按记录 UUID 修正显示名称", "warning"),
        ("RECORDS_PARTIALLY_PARSED", "部分投递记录无法解析", "检查被跳过记录的结构", "warning"),
        ("RULE_DISCOVERY_FAILED", "新公司规则发现失败", "检查模型配置、调用与返回格式", "error"),
        ("RULE_VALIDATION_FAILED", "新规则未通过本地验证", "修正规则的列表和字段路径", "error"),
        ("RULE_SAVE_FAILED", "新规则未能保存，但本次解析结果仍可导入", "检查本地规则文件的写入权限", "warning"),
        ("RULE_PROPOSAL_PENDING", "记录已写入；通用解析规则正在后台提议和回放验证", "查看同一捕获的规则提议诊断；验证通过后才会启用", "warning"),
        ("RULE_PROPOSAL_FAILED", "记录已写入；后台规则提议或回放验证未通过", "检查诊断原因；规则未启用，后续捕获继续使用现有解析器", "warning"),
        ("RULE_PROPOSAL_ENABLED", "自动接入已完成；当前仅同步首页记录，后续分页暂不支持", "自动查询仅覆盖捕获的首页记录；后续分页暂不自动同步", "info"),
        ("RULE_PROPOSAL_PARSED", "已用本次捕获修正投递记录；主动查询尚未接入", "记录已保存；配置可用的登录会话后才能自动查询", "warning"),
        ("SESSION_IMPORT_FAILED", "会话配置导入失败", "检查 config/sessions.toml 是否可写并重新登录捕获", "error"),
        ("SITE_STATUS_UPDATE_FAILED", "Dashboard已更新，站点状态未刷新", "刷新Dashboard；若仍失败，请检查文件权限", "warning"),
    ]
}


def display_status(value: object, *, company: str | None = None, record_uuid: str | None = None) -> str:
    text = str(value if value is not None else "").strip()
    if not text or text.upper() == "UNKNOWN" or re.fullmatch(r"[+-]?\d+(\.\d+)?", text):
        record_issue(ISSUES["STATUS_UNMAPPED"], company=company, record_uuid=record_uuid,
                     evidence={"raw_status": text}, action="写入状态待识别")
        return "状态待识别"
    return text


def inspect_responses(payload: dict[str, object]) -> None:
    requests = payload.get("requests")
    if not isinstance(requests, list) or not requests:
        record_issue(ISSUES["NO_REQUESTS"])
        return
    for index, request in enumerate(requests):
        if not isinstance(request, dict):
            continue
        classification = classify_response(request)
        kind = classification.get("kind")
        if kind == "valid":
            continue
        # A missing body on unrelated resume resources (attachments, profile,
        # resume metadata) does not mean the personal application response is
        # missing. Keep this diagnostic scoped to application-flow endpoints.
        if not re.search(r"apply|applic|deliver|process|interview", str(request.get("url") or ""), re.I):
            continue
        evidence = {"request_index": index, "url": request.get("url"), "method": request.get("method"),
                    "http_status": classification.get("http_status"), "request_id": request.get("requestId") or request.get("captureId"),
                    "response_classification": kind, "business_code": classification.get("business_code"),
                    "required_field": classification.get("required_field")}
        response = request.get("responseJson")
        evidence["response_type"] = ("json_object" if isinstance(response, dict) else "json_array" if isinstance(response, list)
                                      else "json_null" if response is None and request.get("responseParseStatus") == "json"
                                      else "unknown")
        if isinstance(response, dict):
            evidence["response_keys"] = ",".join(sorted(
                str(key)[:40] for key in list(response)[:20] if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", str(key))))
        if kind in {"http_error", "login_invalid", "permission_denied", "required_field_missing", "business_rejected", "undetermined"}:
            issue_name = {"http_error": "HTTP_ERROR", "login_invalid": "LOGIN_INVALID",
                          "permission_denied": "PERMISSION_DENIED", "required_field_missing": "REQUEST_FIELD_MISSING",
                          "business_rejected": "RESPONSE_REJECTED", "undetermined": "RESPONSE_UNDETERMINED"}[kind]
            record_issue(ISSUES[issue_name], evidence=evidence)
            continue
        if kind in {"invalid_json", "non_json"}:
            record_issue(ISSUES["JSON_INVALID" if kind == "invalid_json" else "RESPONSE_NOT_JSON"], evidence=evidence)
            continue
        if kind == "missing_response":
            evidence.pop("response_classification", None)
        text = request.get("responseText")
        if not isinstance(text, str) or not text.strip():
            record_issue(ISSUES["RESPONSE_BODY_MISSING"], evidence=evidence)
        elif text.lstrip().startswith(("{", "[")):
            try:
                request["responseJson"] = json.loads(text)
                request["responseBodyCaptured"] = True
                request["responseParseStatus"] = "json"
            except json.JSONDecodeError as exc:
                record_exception(exc, issue=ISSUES["JSON_INVALID"], evidence=evidence)
        else:
            record_issue(ISSUES["RESPONSE_NOT_JSON"], evidence=evidence)


def model_failure_kind(exc: Exception) -> str:
    from urllib.error import URLError
    from tomllib import TOMLDecodeError

    if isinstance(exc.__cause__, URLError):
        return "model_request"
    if isinstance(exc.__cause__, TOMLDecodeError) or str(exc).startswith("未配置大模型 API Key"):
        return "model_configuration"
    if isinstance(exc.__cause__, (json.JSONDecodeError, KeyError, IndexError, TypeError)):
        return "model_response_format"
    if any(word in str(exc) for word in ("模型未返回", "模型选择", "模型 rule", "合法 JSON", "根节点")):
        return "model_rule_output"
    return "unconfirmed"
