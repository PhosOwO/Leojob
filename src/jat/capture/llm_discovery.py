from __future__ import annotations

import json
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from jat.capture.discovery import CandidateEvidence, candidates_for_llm
from jat.capture.rules import CaptureRule
from jat.resume.llm import ResumeLlmError, complete_json


RuleProposalLlm = Callable[[str, list[dict[str, object]]], dict[str, object]]


SYSTEM_PROMPT = """
你正在帮助识别招聘网站个人中心里的“我的投递/申请记录”接口。
输入是一批本地粗筛后的 HTTP 结构证据，只包含字段路径、字段类型和脱敏请求路径，不包含记录值、请求头或查询参数值。
请选择最可能表示个人投递列表的一个请求，并生成解析规则。

要求：
- 不要选择公开岗位列表、岗位搜索结果、埋点、页面配置、用户资料。
- 个人投递列表通常包含岗位名称、投递状态/流程状态、投递时间、申请 ID。
- 输出严格 JSON 对象，不要解释正文。
- rule.items_path 是列表路径。
- rule.job_title_path/status_path/id_path/applied_at_path 是相对于列表 item 的路径。
- job_title_path 必须指向岗位名称本身（如“Java开发工程师”），不能是 JobId、JobAdID、岗位编码、申请 ID、UUID 等标识符。输入只包含路径和类型，不包含样本值；不得假定看到了值。
- status_path 指向官网进度字段。它可以是文本、数字或空值；数字、空值和未知文本由解析器安全展示为“官网查看”，不得猜测或生成阶段映射。
- 如果同一个列表 item 存在多种结构，可以返回 job_title_paths/status_paths/id_paths/applied_at_paths 数组，按优先级从高到低排列。
- pagination_fields 非空时，捕获可能只覆盖部分记录。不要推断完整分页规则；必须把分页处理标为未验证。
- 只有证据明确时才选择候选；confidence 必须是 0 到 1 的数值，低于 0.75 时不要提议规则。
- 不得返回捕获证据中不存在的字段路径；没有官网投递记录 ID 时 id_path 返回 null。
""".strip()


def propose_rule_with_llm(
    *,
    company: str,
    candidates: list[CandidateEvidence],
    config_path: Path | None = None,
    llm: RuleProposalLlm | None = None,
) -> CaptureRule:
    candidate_payload = candidates_for_llm(candidates)
    if not candidate_payload:
        raise ResumeLlmError("没有可供模型判断的候选响应。")

    data = (
        llm(company, candidate_payload)
        if llm is not None
        else complete_json(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=json.dumps(
                {
                    "company": company,
                    "candidates": candidate_payload,
                    "output_schema": {
                        "selected_request_index": "number",
                        "confidence": "0-1 number",
                        "pagination_fields": "string[]",
                        "rule": {
                            "items_path": "string",
                            "job_title_path": "string",
                            "status_path": "string",
                            "id_path": "string or null",
                            "applied_at_path": "string or null",
                            "job_title_paths": "optional string[] fallback paths",
                            "status_paths": "optional string[] fallback paths",
                            "id_paths": "optional string[] fallback paths",
                            "applied_at_paths": "optional string[] fallback paths",
                        },
                        "reason": "string",
                    },
                },
                ensure_ascii=False,
            ),
            config_path=config_path,
        )
    )
    return _rule_from_payload(company=company, candidates=candidates, payload=data)


def _rule_from_payload(
    *,
    company: str,
    candidates: list[CandidateEvidence],
    payload: dict[str, object],
) -> CaptureRule:
    selected = payload.get("selected_request_index")
    try:
        selected_index = int(selected)
    except (TypeError, ValueError):
        raise ResumeLlmError("模型未返回有效 selected_request_index。")

    candidate = next((item for item in candidates if item.request_index == selected_index), None)
    if candidate is None:
        raise ResumeLlmError("模型选择的请求不在候选列表中。")

    try:
        confidence = float(payload.get("confidence"))
    except (TypeError, ValueError):
        raise ResumeLlmError("模型未返回有效 confidence。")
    if not 0.75 <= confidence <= 1:
        raise ResumeLlmError("模型置信度低于规则提议阈值。")
    pagination_fields = payload.get("pagination_fields")
    if pagination_fields is not None and (not isinstance(pagination_fields, list)
            or any(not isinstance(item, str) for item in pagination_fields)):
        raise ResumeLlmError("模型返回的 pagination_fields 格式无效。")
    if candidate.pagination_fields or pagination_fields:
        raise ResumeLlmError("候选接口存在未验证的分页字段，暂不生成单页规则。")

    rule_payload = payload.get("rule")
    if not isinstance(rule_payload, dict):
        raise ResumeLlmError("模型未返回 rule 对象。")

    items_path = _required_text(rule_payload, "items_path")
    job_title_paths = _required_paths(rule_payload, "job_title_path", "job_title_paths")
    status_paths = _required_paths(rule_payload, "status_path", "status_paths")
    id_paths = _optional_paths(rule_payload, "id_path", "id_paths")
    applied_at_paths = _optional_paths(rule_payload, "applied_at_path", "applied_at_paths")
    return CaptureRule(
        company=company,
        method=candidate.method,
        url_contains=urlparse(candidate.url).netloc + urlparse(candidate.url).path,
        items_path=items_path,
        job_title_path=job_title_paths[0],
        status_path=status_paths[0],
        id_path=id_paths[0] if id_paths else None,
        applied_at_path=applied_at_paths[0] if applied_at_paths else None,
        job_title_paths=tuple(job_title_paths),
        status_paths=tuple(status_paths),
        id_paths=tuple(id_paths),
        applied_at_paths=tuple(applied_at_paths),
        source="llm",
    )


def _required_text(payload: dict[str, object], key: str) -> str:
    text = _optional_text(payload.get(key))
    if not text:
        raise ResumeLlmError(f"模型 rule 缺少 {key}。")
    return text


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "null":
        return None
    return text


def _required_paths(payload: dict[str, object], singular_key: str, plural_key: str) -> list[str]:
    paths = _optional_paths(payload, singular_key, plural_key)
    if not paths:
        raise ResumeLlmError(f"模型 rule 缺少 {singular_key}。")
    return paths


def _optional_paths(payload: dict[str, object], singular_key: str, plural_key: str) -> list[str]:
    paths: list[str] = []
    singular = _optional_text(payload.get(singular_key))
    if singular:
        paths.append(singular)
    plural = payload.get(plural_key)
    if isinstance(plural, list):
        paths.extend(text for item in plural if (text := _optional_text(item)))
    return _dedupe(paths)


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        result.append(value)
        seen.add(value)
    return result
