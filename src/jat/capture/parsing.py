from __future__ import annotations

import json
import hashlib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from jat.company import capture_filename
from jat.core.models import RawApplication
from jat.core.timestamps import normalize_timestamp
from jat.executor import DiagnosticError, record_issue, record_step
from jat.capture.diagnostics import ISSUES
from jat.capture.title_validation import is_valid_job_title
from jat.core.response import classify_response


APPLICATION_LIST_NAMES = {
    "applications",
    "applyList",
    "delivery_list",
    "recordList",
    "records",
    "list",
}
JOB_TITLE_NAMES = [
    "jobTitle",
    "applyPosition",
    "applyPositionName",
    "applyPositionVo.positionName",
    "secondPosition.positionName",
    "positionName",
    "job_post_info.title",
    "jobName",
    "title",
]
STATUS_NAMES = [
    "stage",
    "status",
    "current_stage.stage_id",
    "interviewStatus",
    "applyStatusValue",
    "applyStageCode",
    "progress",
]
ID_NAMES = ["application_id", "applicationId", "applyId", "applyCode", "recordId", "id"]
GENERIC_STATUS_MAP = {
    "0": "已投递",
}


@dataclass(frozen=True)
class CaptureCandidate:
    method: str
    url: str
    items_path: str
    job_title_path: str
    status_path: str
    id_path: str | None
    score: int
    kind: str = "list"
    request_index: int = -1

    @property
    def relative_url(self) -> str:
        parsed = urlparse(self.url)
        if not parsed.scheme:
            return self.url
        return parsed.path + (f"?{parsed.query}" if parsed.query else "")


def capture_path(captures_dir: Path, company: str) -> Path:
    return captures_dir / capture_filename(company)


def load_capture(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def inspect_capture(capture: dict[str, object]) -> list[CaptureCandidate]:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return []

    candidates: list[CaptureCandidate] = []
    for request_index, request in enumerate(requests):
        if not isinstance(request, dict):
            continue
        if classify_response(request).get("kind") != "valid":
            continue
        response_json = request.get("responseJson")
        request_url = str(request.get("url") or "").lower()
        request_path = urlparse(request_url).path
        if any(word in request_path for word in ("recommend", "position/list", "job/list", "hotjob", "search/position", "search/job")):
            continue
        if not any(word in request_path for word in ("apply", "application", "deliver", "record", "my-apply", "myapply")):
            continue
        if not _personal_endpoint_evidence(request_path, str(capture.get("pageUrl") or "")):
            continue

        process_candidate = _inspect_tencent_apply_process(request, response_json)
        if process_candidate is not None:
            candidates.append(CaptureCandidate(**{**process_candidate.__dict__, "request_index": request_index}))
            continue

        found = _find_application_list(response_json)
        if found is None:
            continue

        items_path, items = found
        sample = next((item for item in items if isinstance(item, dict)), None)
        if sample is None:
            continue

        job_title_path = _first_present_path(sample, JOB_TITLE_NAMES)
        status_path = _first_present_path(sample, STATUS_NAMES)
        if job_title_path is None or status_path is None:
            record_issue(ISSUES["JOB_FIELD_MISSING" if job_title_path is None else "STATUS_FIELD_MISSING"],
                         evidence={"url": request.get("url"), "items_path": items_path},
                         action="继续检查其他候选接口")
            continue

        id_path = _first_present_path(sample, ID_NAMES)
        if id_path is None:
            record_issue(ISSUES["APPLICATION_ID_MISSING"], evidence={"url": request.get("url"), "items_path": items_path},
                         action="跳过该候选，继续检查其他个人投递接口")
            continue
        score = 50 + 20 + (15 if any(word in request_path for word in ("apply", "deliver", "record")) else 0)
        candidates.append(
            CaptureCandidate(
                method=str(request.get("method") or "GET").upper(),
                url=str(request.get("url") or ""),
                items_path=items_path,
                job_title_path=job_title_path,
                status_path=status_path,
                id_path=id_path,
                score=score,
                request_index=request_index,
            )
        )

    return sorted(candidates, key=lambda candidate: candidate.score, reverse=True)


def applications_from_capture(
    capture: dict[str, object],
    *,
    company: str,
    provider: str | None = None,
) -> list[RawApplication]:
    if company == "netease":
        netease_applications = _netease_applications_from_apply_find(capture, company=company)
        if netease_applications:
            return netease_applications

    if company == "jd" or provider == "dom":
        jd_applications = _jd_applications_from_dom_capture(capture, company=company)
        if jd_applications:
            return jd_applications

    candidates = inspect_capture(capture)
    if not candidates:
        from jat.capture.discovery import discover_candidates

        generic_candidates = discover_candidates(capture)
        requests = capture.get("requests")
        selected_applications: list[RawApplication] = []
        seen_records: dict[str, tuple[str, str, str]] = {}
        conflicted_ids: set[str] = set()
        for candidate in generic_candidates:
            if not isinstance(requests, list) or candidate.request_index >= len(requests):
                continue
            request = requests[candidate.request_index]
            response = request.get("responseJson") if isinstance(request, dict) else None
            if not candidate.id_path:
                record_issue(ISSUES["APPLICATION_ID_MISSING"], company=company,
                             evidence={"request_index": candidate.request_index, "array_path": candidate.array_path,
                                       "applied_at_path": candidate.applied_at_path or "",
                                       "local_identity_available": bool(candidate.applied_at_path)},
                             action="尝试用可验证的本地指纹匹配；无法唯一匹配时保留多条记录")
            if not candidate.status_path:
                record_issue(ISSUES["STATUS_FIELD_MISSING"], company=company,
                             evidence={"request_index": candidate.request_index, "array_path": candidate.array_path})
            items = _get_path(response, candidate.array_path)
            if not isinstance(items, list):
                continue
            applications = []
            skipped = 0
            for item_index, item in enumerate(items):
                if not isinstance(item, dict):
                    skipped += 1
                    continue
                title_paths = candidate.job_title_paths or ((candidate.job_title_path,) if candidate.job_title_path else ())
                status_paths = candidate.status_paths or ((candidate.status_path,) if candidate.status_path else ())
                id_paths = candidate.id_paths or ((candidate.id_path,) if candidate.id_path else ())
                applied_at_paths = candidate.applied_at_paths or ((candidate.applied_at_path,) if candidate.applied_at_path else ())
                title = next((_optional_string(_get_path(item, path)) for path in title_paths
                              if _optional_string(_get_path(item, path))), None)
                status_value = next((_get_path(item, path) for path in status_paths
                                     if _optional_string(_get_path(item, path))), None)
                identity = next((_optional_string(_get_path(item, path)) for path in id_paths
                                 if _optional_string(_get_path(item, path))), None)
                if not title:
                    skipped += 1
                    continue
                # Keep only normalized fields and structural provenance in the
                # database; the complete response remains in the local capture.
                extra: dict[str, object] = {}
                applied_at = next((normalize_timestamp(_get_path(item, path)) for path in applied_at_paths
                                   if normalize_timestamp(_get_path(item, path))), None)
                if applied_at:
                    extra["applied_at"] = applied_at
                # Keep only stable job identifiers needed to build a local
                # no-official-ID fingerprint. The full capture remains local.
                stable_job_keys = {
                    "jobid", "positionid", "jobadid", "jobcode", "positioncode",
                    "jobpostid", "applypositionid", "atspositionid",
                }
                for field_name, field_value in item.items():
                    normalized_name = "".join(char.lower() for char in str(field_name) if char.isalnum())
                    if (normalized_name in stable_job_keys
                            and isinstance(field_value, (str, int)) and not isinstance(field_value, bool)):
                        extra[str(field_name)] = field_value
                extra["_capture_evidence"] = {
                    "request_index": candidate.request_index, "item_index": item_index,
                    "array_path": candidate.array_path,
                    "job_title_path": candidate.job_title_path, "status_path": candidate.status_path,
                    "id_path": candidate.id_path, "applied_at_path": candidate.applied_at_path,
                    "job_title_paths": list(title_paths), "status_paths": list(status_paths),
                    "id_paths": list(id_paths), "applied_at_paths": list(applied_at_paths),
                    "pagination_fields": list(candidate.pagination_fields),
                }
                capture_uuid = str(capture.get("capture_uuid") or capture.get("captureUuid") or "").strip()
                if capture_uuid:
                    extra["capture_observation_id"] = hashlib.sha256(
                        f"{capture_uuid}:{candidate.request_index}:{candidate.array_path}:{item_index}".encode("utf-8")
                    ).hexdigest()
                if status_value is None:
                    status = "官网查看"
                else:
                    status_path = next((path for path in status_paths
                                        if _get_path(item, path) == status_value), candidate.status_path)
                    status = _generic_raw_status(status_value, status_path) or "UNKNOWN"
                applications.append(RawApplication(company=company, job_title=title, raw_status=status,
                    source_id=identity, source_url=str(capture.get("pageUrl") or request.get("url") or ""), extra=extra))
            if applications:
                for application in applications:
                    identity = application.source_id or ""
                    current = (application.job_title or "", application.raw_status, str(candidate.request_index))
                    previous = seen_records.get(identity) if identity else None
                    if previous and previous[:2] != current[:2]:
                        conflicted_ids.add(identity)
                        record_issue(ISSUES["ENDPOINT_CONFLICT"], company=company,
                                     evidence={"request_index": candidate.request_index,
                                               "candidate_count": len(generic_candidates)},
                                     action="跳过冲突身份，保留其他可靠记录")
                    if identity:
                        seen_records[identity] = current
                    if identity and (identity in conflicted_ids or any(
                        existing.source_id == identity for existing in selected_applications
                    )):
                        continue
                    selected_applications.append(application)
                if skipped:
                    record_issue(ISSUES["RECORDS_PARTIALLY_PARSED"], company=company,
                                 evidence={"skipped": skipped, "applications_found": len(applications), "items_path": candidate.array_path})
                record_step("通用证据解析识别个人投递记录", evidence={"request_index": candidate.request_index,
                    "array_path": candidate.array_path, "job_title_path": candidate.job_title_path,
                    "status_path": candidate.status_path, "id_path": candidate.id_path,
                    "applications_found": len(applications)})
        return [application for application in selected_applications
                if not application.source_id or application.source_id not in conflicted_ids]
    if not candidates:
        return []

    candidate = candidates[0]
    record_step("选择通用解析候选", evidence={"candidate_count": len(candidates), "url": candidate.url,
                "items_path": candidate.items_path, "job_title_path": candidate.job_title_path, "status_path": candidate.status_path})
    statuses: dict[str, tuple[str, str, int]] = {}
    conflicted_ids: set[str] = set()
    for other in candidates:
        other_request = _find_request(capture, other)
        if other.kind != "list" or other_request is None:
            continue
        other_items = _get_path(other_request.get("responseJson"), other.items_path)
        if not isinstance(other_items, list):
            continue
        for item in other_items:
            if not isinstance(item, dict):
                continue
            identity = _optional_string(_get_path(item, other.id_path)) if other.id_path else None
            title = _optional_string(_get_path(item, other.job_title_path))
            status = _optional_string(_get_path(item, other.status_path))
            if identity and title and status:
                previous = statuses.get(identity)
                if previous and previous[:2] != (title, status):
                    conflicted_ids.add(identity)
                statuses[identity] = (title, status, other.request_index)
    if conflicted_ids:
        record_issue(ISSUES["ENDPOINT_CONFLICT"], company=company,
                     evidence={"candidate_count": len(candidates),
                               "conflicted_identity_count": len(conflicted_ids)},
                     action="跳过冲突身份，保留其他可靠记录")

    applications: list[RawApplication] = []
    seen_ids: dict[str, tuple[str, str]] = {}
    skipped = 0
    capture_uuid = str(capture.get("capture_uuid") or capture.get("captureUuid") or "").strip()
    for candidate in candidates:
        request = _find_request(capture, candidate)
        if request is None:
            continue
        response_json = request.get("responseJson")
        if candidate.kind == "tencent_apply_process":
            process = _get_path(response_json, candidate.items_path)
            if isinstance(process, dict):
                application = tencent_application_from_process(
                    process, company=company, source_url=str(capture.get("pageUrl") or request.get("url") or ""))
                if application.job_title and application.source_id:
                    applications.append(application)
                elif application.job_title:
                    record_issue(ISSUES["APPLICATION_ID_MISSING"], company=company,
                                 evidence={"request_index": candidate.request_index})
            continue
        items = _get_path(response_json, candidate.items_path)
        if not isinstance(items, list):
            continue
        for item_index, item in enumerate(items):
            if not isinstance(item, dict):
                skipped += 1
                continue
            job_title = _optional_string(_get_path(item, candidate.job_title_path))
            status_value = _optional_string(_get_path(item, candidate.status_path))
            source_id = _optional_string(_get_path(item, candidate.id_path)) if candidate.id_path else None
            if source_id and source_id in conflicted_ids:
                continue
            if not job_title or not status_value or not source_id:
                skipped += 1
                continue
            raw_status = _generic_raw_status(status_value, candidate.status_path) or "UNKNOWN"
            if not is_valid_job_title(job_title, field_path=candidate.job_title_path, raw_status=raw_status):
                skipped += 1
                record_issue(ISSUES["JOB_FIELD_MISSING"], company=company,
                             evidence={"request_index": candidate.request_index,
                                       "job_title_path": candidate.job_title_path,
                                       "reason": "title_looks_like_status"},
                             action="跳过无效岗位名，不写入投递记录")
                continue
            current = (job_title, raw_status)
            previous = seen_ids.get(source_id)
            if previous and previous != current:
                record_issue(ISSUES["ENDPOINT_CONFLICT"], company=company,
                             evidence={"request_index": candidate.request_index,
                                       "candidate_count": len(candidates)},
                             action="跳过冲突身份，保留其他可靠记录")
                continue
            if previous:
                continue
            seen_ids[source_id] = current
            extra = {**item, "_capture_evidence": {
                "request_index": candidate.request_index, "item_index": item_index,
                "request_id": request.get("requestId") or request.get("captureId") or "",
                "array_path": candidate.items_path, "job_title_path": candidate.job_title_path,
                "status_path": candidate.status_path, "id_path": candidate.id_path or "", "applied_at_path": "",
            }}
            if capture_uuid:
                extra["capture_observation_id"] = hashlib.sha256(
                    f"{capture_uuid}:{candidate.request_index}:{candidate.items_path}:{item_index}".encode("utf-8")
                ).hexdigest()
            applications.append(RawApplication(
                company=company, job_title=job_title, raw_status=raw_status, source_id=source_id,
                source_url=str(capture.get("pageUrl") or request.get("url") or ""),
                extra=extra,
            ))

    if skipped:
        record_issue(ISSUES["RECORDS_PARTIALLY_PARSED"], company=company,
                     evidence={"skipped": skipped, "applications_found": len(applications), "items_path": candidate.items_path})

    return applications


def _netease_applications_from_apply_find(capture: dict[str, object], *, company: str) -> list[RawApplication]:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return []

    for request in requests:
        if not isinstance(request, dict):
            continue
        if classify_response(request).get("kind") != "valid":
            continue
        if "/api/campuspc/apply/find" not in str(request.get("url") or ""):
            continue
        response_json = request.get("responseJson")
        data = _get_path(response_json, "data")
        if not isinstance(data, dict):
            continue

        applications: list[RawApplication] = []
        for value in data.values():
            if not isinstance(value, list):
                continue
            for item in value:
                if not isinstance(item, dict):
                    continue
                title = _optional_string(item.get("applyPosition"))
                if not title:
                    continue
                applications.append(
                    RawApplication(
                        company=company,
                        job_title=title,
                        raw_status=_optional_string(item.get("applyStatusValue")) or "UNKNOWN",
                        source_id=_optional_string(item.get("id")),
                        source_url=str(capture.get("pageUrl") or request.get("url") or ""),
                        extra=item,
                    )
                )
        if applications:
            return applications
    return []


def tencent_application_from_process(
    process: dict[str, object],
    *,
    company: str = "tencent",
    source_url: str | None = None,
) -> RawApplication:
    return RawApplication(
        company=company,
        job_title=_optional_string(_get_path(process, "positionInfo.applyPositionTxt")),
        raw_status=_tencent_raw_status(process),
        source_id=_optional_string(process.get("resumeId")),
        source_url=source_url,
        extra=process,
    )


def _jd_applications_from_dom_capture(capture: dict[str, object], *, company: str) -> list[RawApplication]:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return []

    best: RawApplication | None = None
    for request in requests:
        if not isinstance(request, dict):
            continue
        if classify_response(request).get("kind") != "valid":
            continue
        response_json = request.get("responseJson")
        if not isinstance(response_json, dict) or response_json.get("domProbe") is not True:
            continue

        lines = _dom_probe_lines(response_json)
        job_title = _jd_job_title_from_lines(lines)
        raw_status = _jd_status_from_lines(lines)
        if not job_title or not raw_status:
            continue

        best = RawApplication(
            company=company,
            job_title=job_title,
            raw_status=raw_status,
            source_id=None,
            source_url=_optional_string(response_json.get("pageUrl")) or str(capture.get("pageUrl") or request.get("url") or ""),
            extra={"lines": lines, "source": "dom-probe"},
        )

    return [best] if best else []


def _find_request(capture: dict[str, object], candidate: CaptureCandidate) -> dict[str, object] | None:
    requests = capture.get("requests")
    if not isinstance(requests, list):
        return None
    if 0 <= candidate.request_index < len(requests):
        request = requests[candidate.request_index]
        return request if isinstance(request, dict) and classify_response(request).get("kind") == "valid" else None
    for request in requests:
        if not isinstance(request, dict):
            continue
        if (str(request.get("url") or "") == candidate.url
                and str(request.get("method") or "GET").upper() == candidate.method
                and classify_response(request).get("kind") == "valid"):
            return request
    return None


def _inspect_tencent_apply_process(request: dict[str, object], response_json: object) -> CaptureCandidate | None:
    url = str(request.get("url") or "")
    if "/api/v1/apply/getApplyProcess" not in url:
        return None
    data = _get_path(response_json, "data")
    if not isinstance(data, dict):
        return None
    if _optional_string(_get_path(data, "positionInfo.applyPositionTxt")) is None:
        return None

    return CaptureCandidate(
        method=str(request.get("method") or "GET").upper(),
        url=url,
        items_path="data",
        job_title_path="positionInfo.applyPositionTxt",
        status_path="currentStatus.status",
        id_path="resumeId",
        score=90,
        kind="tencent_apply_process",
        request_index=-1,
    )


def _dom_probe_lines(response_json: dict[str, object]) -> list[str]:
    raw_lines = response_json.get("lines")
    if not isinstance(raw_lines, list):
        return []

    lines: list[str] = []
    for item in raw_lines:
        if not isinstance(item, dict):
            continue
        text = _optional_string(item.get("text"))
        if text:
            lines.append(text)
    return lines


def _jd_job_title_from_lines(lines: list[str]) -> str | None:
    ignored = {
        "首页招聘职位招聘动态人才项目关于京东",
        "网申投递",
        "专场招聘会投递",
        "刷新活跃度",
        "投递详情",
        "更多",
    }
    for line in lines:
        if line in ignored or _jd_status_from_line(line):
            continue
        if any(word in line for word in ["工程师", "开发", "算法", "产品", "运营", "测试", "数据"]):
            return line
    return None


def _jd_status_from_lines(lines: list[str]) -> str | None:
    active = [line for line in lines if _jd_status_from_line(line) and ("中" in line or "通过" in line or "待" in line)]
    if active:
        return active[-1]

    statuses = [line for line in lines if _jd_status_from_line(line)]
    if not statuses:
        return None

    status_order = ["投递", "测评", "笔试", "AI面试", "简历筛选", "面试", "Offer", "入职"]
    ordered = [status for status in statuses if status in status_order]
    return ordered[-1] if ordered else statuses[-1]


def _jd_status_from_line(line: str) -> bool:
    return line in {
        "投递",
        "测评",
        "笔试",
        "AI面试",
        "简历筛选",
        "简历筛选中",
        "面试",
        "Offer",
        "入职",
    }


def _find_application_list(value: object, path: str = "") -> tuple[str, list[object]] | None:
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            if isinstance(child, list) and (key in APPLICATION_LIST_NAMES or _looks_like_application_list(child)):
                return child_path, child
            found = _find_application_list(child, child_path)
            if found is not None:
                return found
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found = _find_application_list(child, f"{path}.{index}" if path else str(index))
            if found is not None:
                return found
    return None


def _personal_endpoint_evidence(request_path: str, page_url: str) -> bool:
    path = request_path.lower()
    page = urlparse(page_url).path.lower()
    if any(marker in path for marker in ("deliver", "delivery", "record", "application", "my-apply", "myapply", "getapplyprocess")):
        return True
    personal_page = any(marker in page for marker in ("my", "personal", "account", "candidate", "application", "投递", "个人"))
    return personal_page and any(marker in path for marker in ("apply", "application"))


def _looks_like_application_list(value: list[object]) -> bool:
    sample = next((item for item in value if isinstance(item, dict)), None)
    if sample is None:
        return False
    return _first_present_path(sample, JOB_TITLE_NAMES) is not None and _first_present_path(sample, STATUS_NAMES) is not None


def _first_present_path(item: dict[str, object], names: list[str]) -> str | None:
    for name in names:
        if _get_path(item, name) is not None:
            return name
    return None


def _get_path(value: object, path: str | None) -> object:
    if not path:
        return value

    current = value
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            current = current[int(part)]
        else:
            return None
    return current


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _generic_raw_status(value: object, path: str | None = None) -> str | None:
    status = _optional_string(value)
    if not status:
        return None
    # Numeric stage IDs are opaque and should link to the personal progress page
    # instead of being interpreted as an application status.
    if status.isdigit():
        return "官网查看"
    return GENERIC_STATUS_MAP.get(status, status)


def _tencent_raw_status(process: dict[str, object]) -> str:
    assessment = _get_path(process, "assessmentInfo")
    if isinstance(assessment, dict) and _optional_string(assessment.get("testAddress")):
        return "测评"

    assessment_status = _optional_string(_get_path(process, "assessmentInfo.status"))
    if assessment_status and assessment_status != "0":
        return "测评"

    current_written_test = _get_path(process, "currentWrittenTest")
    if isinstance(current_written_test, dict) and any(_optional_string(value) for value in current_written_test.values()):
        return "笔试"

    written_test_status = _optional_string(_get_path(process, "writtenTestInfo.status"))
    if written_test_status and written_test_status != "0":
        return "笔试"

    current_status = _optional_string(_get_path(process, "currentStatus.status"))
    apply_process_type = _optional_string(_get_path(process, "currentStatus.applyProcessType"))
    if current_status or apply_process_type:
        parts = []
        if current_status:
            parts.append(f"currentStatus={current_status}")
        if apply_process_type:
            parts.append(f"applyProcessType={apply_process_type}")
        return " / ".join(parts)

    return "UNKNOWN"
