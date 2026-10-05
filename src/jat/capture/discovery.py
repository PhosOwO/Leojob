from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse


TITLE_WORDS = [
    "工程师",
    "开发",
    "算法",
    "实习生",
    "产品",
    "运营",
    "测试",
    "研发",
]
STATUS_WORDS = [
    "面试",
    "笔试",
    "测评",
    "筛选",
    "终止",
    "offer",
    "录用",
    "投递",
    "流程",
]
URL_POSITIVE_WORDS = ["apply", "application", "deliver", "resume", "position", "interview", "process", "recruit"]
URL_NEGATIVE_WORDS = ["apm", "log", "track", "analytics", "pmm", "beacon", "captcha"]
KEY_TITLE_WORDS = ["job", "position", "title", "岗位", "职位"]
KEY_STATUS_WORDS = ["status", "stage", "process", "interview", "状态", "进度", "流程"]
KEY_ID_WORDS = ["id", "code", "apply"]
KEY_TIME_WORDS = ["time", "date", "at"]


@dataclass(frozen=True)
class CandidateEvidence:
    request_index: int
    method: str
    url: str
    url_path: str
    score: int
    array_path: str
    evidence: list[str] = field(default_factory=list)


def discover_candidates(capture: dict[str, object], *, limit: int = 5) -> list[CandidateEvidence]:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return []

    candidates: list[CandidateEvidence] = []
    for index, request in enumerate(requests):
        if not isinstance(request, dict):
            continue
        response_json = request.get("responseJson")
        if response_json is None:
            continue
        url = str(request.get("url") or "")
        method = str(request.get("method") or "GET").upper()
        for array_path, items in _iter_arrays(response_json):
            sample = next((item for item in items if isinstance(item, dict)), None)
            if sample is None:
                continue
            score, evidence = _score_request_array(url=url, array_path=array_path, sample=sample)
            if score <= 0:
                continue
            candidates.append(
                CandidateEvidence(
                    request_index=index,
                    method=method,
                    url=url,
                    url_path=_url_path(url),
                    score=score,
                    array_path=array_path,
                    evidence=evidence,
                )
            )

    candidates.sort(key=lambda item: item.score, reverse=True)
    return candidates[:limit]


def candidates_for_llm(candidates: list[CandidateEvidence]) -> list[dict[str, object]]:
    return [
        {
            "request_index": item.request_index,
            "method": item.method,
            "url_path": item.url_path,
            "score": item.score,
            "array_path": item.array_path,
            "evidence": item.evidence[:12],
        }
        for item in candidates
    ]


def _iter_arrays(value: object, path: str = "") -> list[tuple[str, list[object]]]:
    found: list[tuple[str, list[object]]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            if isinstance(child, list):
                found.append((child_path, child))
            found.extend(_iter_arrays(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value[:10]):
            child_path = f"{path}.{index}" if path else str(index)
            found.extend(_iter_arrays(child, child_path))
    return found


def _score_request_array(*, url: str, array_path: str, sample: dict[str, object]) -> tuple[int, list[str]]:
    score = 0
    evidence: list[str] = [f"array path: {array_path}"]
    lower_url = url.lower()
    if any(word in lower_url for word in URL_NEGATIVE_WORDS):
        score -= 50
    if any(word in lower_url for word in URL_POSITIVE_WORDS):
        score += 15
        evidence.append(f"url looks relevant: {_url_path(url)}")

    for path, value in _iter_leaf_values(sample):
        path_lower = path.lower()
        text = str(value).strip()
        if not text:
            continue
        if any(word in path_lower for word in KEY_TITLE_WORDS) and _looks_like_title(text):
            score += 30
            evidence.append(f"title-like path: {array_path}[].{path} = {_preview(text)}")
        elif _looks_like_title(text):
            score += 12
            evidence.append(f"title-like value: {array_path}[].{path} = {_preview(text)}")

        if any(word in path_lower for word in KEY_STATUS_WORDS) and _looks_like_status(text):
            score += 30
            evidence.append(f"status-like path: {array_path}[].{path} = {_preview(text)}")
        elif _looks_like_status(text):
            score += 10
            evidence.append(f"status-like value: {array_path}[].{path} = {_preview(text)}")

        if any(word in path_lower for word in KEY_ID_WORDS) and len(text) >= 6:
            score += 8
            evidence.append(f"id-like path: {array_path}[].{path}")
        if any(word in path_lower for word in KEY_TIME_WORDS) and _looks_like_time(text):
            score += 10
            evidence.append(f"time-like path: {array_path}[].{path} = {_preview(text)}")

    return score, _dedupe(evidence)


def _iter_leaf_values(value: Any, path: str = "") -> list[tuple[str, object]]:
    leaves: list[tuple[str, object]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            leaves.extend(_iter_leaf_values(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value[:3]):
            child_path = f"{path}.{index}" if path else str(index)
            leaves.extend(_iter_leaf_values(child, child_path))
    else:
        leaves.append((path, value))
    return leaves


def _looks_like_title(text: str) -> bool:
    return 2 <= len(text) <= 80 and any(word.lower() in text.lower() for word in TITLE_WORDS)


def _looks_like_status(text: str) -> bool:
    return 1 <= len(text) <= 40 and any(word.lower() in text.lower() for word in STATUS_WORDS)


def _looks_like_time(text: str) -> bool:
    return any(char.isdigit() for char in text) and ("-" in text or "/" in text or ":" in text)


def _url_path(url: str) -> str:
    parsed = urlparse(url)
    return parsed.path + (f"?{parsed.query}" if parsed.query else "")


def _preview(text: str) -> str:
    compact = " ".join(text.split())
    return compact if len(compact) <= 60 else f"{compact[:57]}..."


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        result.append(value)
        seen.add(value)
    return result
