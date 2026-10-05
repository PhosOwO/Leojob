from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from jat.capture.discovery import CandidateEvidence, candidates_for_llm
from jat.capture.rules import CaptureRule
from jat.resume.llm import ResumeLlmError, complete_json


RuleProposalLlm = Callable[[str, list[dict[str, object]]], dict[str, object]]


SYSTEM_PROMPT = """
你正在帮助识别招聘网站个人中心里的“我的投递/申请记录”接口。
输入是一批本地粗筛后的、已脱敏的 HTTP JSON 响应证据片段。
请选择最可能表示个人投递列表的一个请求，并生成解析规则。

要求：
- 不要选择公开岗位列表、岗位搜索结果、埋点、页面配置、用户资料。
- 个人投递列表通常包含岗位名称、投递状态/流程状态、投递时间、申请 ID。
- 输出严格 JSON 对象，不要解释正文。
- rule.items_path 是列表路径。
- rule.job_title_path/status_path/id_path/applied_at_path 是相对于列表 item 的路径。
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
                        "rule": {
                            "items_path": "string",
                            "job_title_path": "string",
                            "status_path": "string",
                            "id_path": "string or null",
                            "applied_at_path": "string or null",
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

    rule_payload = payload.get("rule")
    if not isinstance(rule_payload, dict):
        raise ResumeLlmError("模型未返回 rule 对象。")

    items_path = _required_text(rule_payload, "items_path")
    job_title_path = _required_text(rule_payload, "job_title_path")
    status_path = _required_text(rule_payload, "status_path")
    return CaptureRule(
        company=company,
        method=candidate.method,
        url_contains=candidate.url_path,
        items_path=items_path,
        job_title_path=job_title_path,
        status_path=status_path,
        id_path=_optional_text(rule_payload.get("id_path")),
        applied_at_path=_optional_text(rule_payload.get("applied_at_path")),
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
