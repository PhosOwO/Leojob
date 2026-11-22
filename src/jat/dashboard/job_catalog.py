from __future__ import annotations

import hashlib
import base64
import difflib
import json
import re
import unicodedata
import urllib.error
import urllib.request
import os
import threading
from contextlib import contextmanager
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jat.dashboard.settings import read_tencent_docs_token

DOC_URL = "https://docs.qq.com/smartsheet/DUXJLSnZoTVFhVUVs?tab=tkaHEa&viewId=vKWCWH"
FIELDS = ["公司名称", "所在行业", "招聘类型", "招聘岗位", "工作地点", "内推链接", "内推码", "备注", "笔试时间表", "截止日期", "对接人"]
MCP_ENDPOINT = "https://docs.qq.com/openapi/mcp"
MCP_FILE_ID = "DUXJLSnZoTVFhVUVs"
MCP_SHEET_ID = "tkaHEa"
MCP_VIEW_ID = "vKWCWH"

_CATALOG_MUTATION_THREAD_LOCK = threading.RLock()
_CATALOG_MUTATION_LOCK_STATE = threading.local()


@contextmanager
def catalog_mutation_lock(*paths: Path):
    """Serialize catalog/mark file read-modify-write operations across threads and processes.

    Lock files contain no user data and are intentionally retained to avoid lock-file
    replacement races. Nested calls in the same thread reuse already-held locks.
    """
    with _CATALOG_MUTATION_THREAD_LOCK:
        held: set[str] = getattr(_CATALOG_MUTATION_LOCK_STATE, "paths", set())
        acquired: list[tuple[str, Any, str]] = []
        try:
            for target in sorted({str(Path(path).resolve()) for path in paths}):
                if target in held:
                    continue
                target_path = Path(target)
                lock_path = target_path.with_name(target_path.name + ".lock")
                lock_path.parent.mkdir(parents=True, exist_ok=True)
                handle = lock_path.open("a+b")
                try:
                    if os.name == "nt":
                        import msvcrt
                        handle.seek(0, os.SEEK_END)
                        if handle.tell() == 0:
                            handle.write(b"\0")
                            handle.flush()
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                        lock_kind = "windows"
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                        lock_kind = "posix"
                except BaseException:
                    handle.close()
                    raise
                held.add(target)
                _CATALOG_MUTATION_LOCK_STATE.paths = held
                acquired.append((target, handle, lock_kind))
            yield
        finally:
            for target, handle, lock_kind in reversed(acquired):
                try:
                    if lock_kind == "windows":
                        import msvcrt
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                finally:
                    handle.close()
                    held.discard(target)
            _CATALOG_MUTATION_LOCK_STATE.paths = held

_COMPANY_CAMPAIGN_MARKERS = ("秋季校招", "秋招", "春季校招", "春招", "校园招聘", "校招", "提前批", "北斗计划", "暑期实习", "实习招聘")
_COMPANY_SUFFIXES = ("股份有限公司", "有限责任公司", "集团有限公司", "有限公司", "集团", "控股", "招聘", "公司", "incorporated", "corporation", "limited", "ltd", "inc", "group", "holdings")
_NON_OPPORTUNITY_TEXT_PREFIXES = ("以下为", "以下是", "如下为", "如下是", "具体如下", "招聘信息如下", "岗位信息如下")


def _is_opportunity_record(row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    company = _clean(row.get("company"))
    job = _clean(row.get("job"))
    if not company or not job:
        return False
    return not any(
        unicodedata.normalize("NFKC", value).lstrip().startswith(_NON_OPPORTUNITY_TEXT_PREFIXES)
        for value in (company, job)
    )


def company_group_key(value: Any) -> str:
    name = unicodedata.normalize("NFKC", _clean(value)).casefold().strip()
    marker_pattern = "|".join(re.escape(marker) for marker in _COMPANY_CAMPAIGN_MARKERS)
    if marker_pattern:
        name = re.sub(r"[-_—|｜][^-_—|｜]*(?:" + marker_pattern + r").*$", "", name)
    key = re.sub(r"[\s\W_]+", "", name)
    changed = True
    while changed:
        changed = False
        for suffix in _COMPANY_SUFFIXES:
            if key.endswith(suffix):
                key = key[:-len(suffix)]
                changed = True
                break
    if key.startswith("dji") and re.search(r"[\u3400-\u9fff]", key[3:]):
        key = key[3:]
    if key.startswith("网易互娱"):
        return "网易互娱"
    if key.startswith("网易雷火"):
        return "网易雷火"
    if key.startswith("网易"):
        return "网易"
    return key


def company_group_display_name(value: Any) -> str:
    name = unicodedata.normalize("NFKC", _clean(value)).strip()
    marker_pattern = "|".join(re.escape(marker) for marker in _COMPANY_CAMPAIGN_MARKERS)
    if marker_pattern:
        name = re.sub(r"[-_—|｜][^-_—|｜]*(?:" + marker_pattern + r").*$", "", name).strip()
    key = company_group_key(name)
    if key in {"网易", "网易互娱", "网易雷火"}:
        return key
    return name or _clean(value)


def industry_key(value: Any) -> str:
    text = unicodedata.normalize("NFKC", _clean(value)).casefold()
    parts = [re.sub(r"\s+", "", part) for part in re.split(r"[,，、/|]+", text)]
    return "、".join(sorted({part for part in parts if part}))


_APPLICATION_COMPANY_ALIASES = {"bilibili": "哔哩哔哩"}


def _application_company_matches(application_companies: set[str], catalog_keys: set[str]) -> dict[str, set[str]]:
    """Map catalog company groups to the source application company names that match them."""
    matches: dict[str, set[str]] = {}
    for company in application_companies:
        source_key = company_group_key(_APPLICATION_COMPANY_ALIASES.get(company_group_key(company), company))
        if not source_key:
            continue
        exact = {source_key} if source_key in catalog_keys else set()
        # Match only the same normalized company group. A parent brand such as
        # 网易 must not imply an application to 网易互娱 or 网易雷火.
        candidates = exact
        if not candidates and len(source_key) >= 4:
            # Short distinctive identifiers (for example, numeric company
            # brands) are too short for fuzzy matching. Allow a unique catalog
            # name that extends the full application company key, while leaving
            # ambiguous prefixes unmatched.
            prefix_matches = {key for key in catalog_keys if key.startswith(source_key)}
            if len(prefix_matches) == 1:
                candidates = prefix_matches
        if not candidates and len(source_key) >= 5:
            ranked = sorted(
                ((difflib.SequenceMatcher(None, source_key, candidate).ratio(), candidate) for candidate in catalog_keys),
                reverse=True,
            )
            if ranked:
                best_score, best_key = ranked[0]
                second_score = ranked[1][0] if len(ranked) > 1 else 0.0
                if best_score >= 0.9 and best_score - second_score >= 0.08:
                    candidates = {best_key}
        for key in candidates:
            matches.setdefault(key, set()).add(company)
    return matches

def sync_tencent_docs(snapshot_path: Path, token_config_path: Path | None = None) -> dict[str, Any]:
    """Read the configured SmartSheet through Tencent's read-only MCP tools."""
    token = read_tencent_docs_token(token_config_path)
    if not token:
        raise ValueError("请先在设置中配置腾讯文档令牌。")

    def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            MCP_ENDPOINT,
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}).encode("utf-8"),
            headers={"Authorization": token, "Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                envelope = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise ValueError(f"腾讯文档只读接口请求失败（{type(exc).__name__}）；本机岗位快照已保留。") from None
        if not isinstance(envelope, dict) or envelope.get("error"):
            raise ValueError("腾讯文档只读接口返回错误；本机岗位快照已保留。")
        result = envelope.get("result")
        if not isinstance(result, dict) or result.get("isError"):
            raise ValueError(f"腾讯文档读取 {name} 失败；本机岗位快照已保留。")
        for content in result.get("content", []):
            if isinstance(content, dict) and isinstance(content.get("text"), str):
                try:
                    parsed = json.loads(content["text"])
                except ValueError:
                    continue
                if isinstance(parsed, dict):
                    if parsed.get("error"):
                        raise ValueError(f"腾讯文档读取失败：{parsed['error']}；本机岗位快照已保留。")
                    return parsed
        raise ValueError(f"腾讯文档 {name} 响应无法识别；本机岗位快照已保留。")

    base_args = {"file_id": MCP_FILE_ID, "sheet_id": MCP_SHEET_ID}
    field_result = call_tool("smartsheet.list_fields", {**base_args, "view_id": MCP_VIEW_ID})
    source_titles = []
    for field in field_result.get("fields", []):
        if isinstance(field, dict):
            title = _clean(field.get("title") or field.get("field_title") or field.get("name"))
            if title:
                source_titles.append(title)
    aliases = {"内推码（注意区分大小写）": "内推码", "截止投递日期": "截止日期"}
    normalized_titles = {aliases.get(title, title) for title in source_titles}
    missing = set(FIELDS) - normalized_titles
    if missing:
        raise ValueError("腾讯文档字段与预期不符，缺少：" + "、".join(sorted(missing)) + "；本机岗位快照已保留。")

    records: list[dict[str, Any]] = []
    offset = 0
    expected_total: int | None = None
    seen_ids: set[str] = set()
    while True:
        page = call_tool("smartsheet.list_records", {**base_args, "view_id": MCP_VIEW_ID, "offset": offset, "limit": 100})
        page_records = page.get("records")
        total = page.get("total")
        if not isinstance(page_records, list) or not isinstance(total, int) or total < 1:
            raise ValueError("腾讯文档返回空表或记录结构不完整；本机岗位快照已保留。")
        if expected_total is None:
            expected_total = total
        elif total != expected_total:
            raise ValueError("同步期间腾讯文档记录总数发生变化；请重试，本机岗位快照已保留。")
        if not page_records or offset + len(page_records) > expected_total:
            raise ValueError("腾讯文档分页数据不完整；本机岗位快照已保留。")
        for record in page_records:
            if not isinstance(record, dict) or not record.get("record_id") or not isinstance(record.get("field_values"), list):
                raise ValueError("腾讯文档记录缺少稳定 ID 或字段数据；本机岗位快照已保留。")
            record_id = str(record["record_id"])
            if record_id in seen_ids:
                raise ValueError("腾讯文档分页返回重复记录，无法确认完整性；本机岗位快照已保留。")
            seen_ids.add(record_id)
            raw: dict[str, str] = {title: "" for title in source_titles}
            for cell in record["field_values"]:
                if not isinstance(cell, dict) or not cell.get("field"):
                    continue
                title = str(cell["field"])
                typed = next((value for key, value in cell.items() if key.endswith("_value") and isinstance(value, dict)), {})
                items = typed.get("items", [])
                if not isinstance(items, list):
                    items = []
                if "url_value" in cell:
                    value = "、".join(_raw_text(item.get("link") or item.get("text")) for item in items if isinstance(item, dict))
                else:
                    value = "、".join(_raw_text(item.get("text") or item.get("name") or item.get("value")) for item in items if isinstance(item, dict))
                raw[title] = value
            normalized = {aliases.get(title, title): value for title, value in raw.items()}
            if not normalized.get("公司名称"):
                raise ValueError("腾讯文档有记录缺少公司名称；为避免保存不完整结果，原岗位快照已保留。")
            source_raw = dict(raw)
            source_raw.update({key: normalized[key] for key in FIELDS if key not in source_raw and key in normalized})
            records.append({"recordId": record_id, **normalized, **source_raw})
        offset = page.get("next", offset + len(page_records))
        if not page.get("has_more"):
            break
        if not isinstance(offset, int) or offset <= len(records) - len(page_records) or len(records) >= expected_total:
            raise ValueError("腾讯文档分页游标异常；本机岗位快照已保留。")
    if len(records) != expected_total:
        raise ValueError(f"腾讯文档只返回 {len(records)}/{expected_total} 条记录；本机岗位快照已保留。")
    return import_capture({"requests": [{"responseJson": {"jobCatalogGrid": True, "complete": True, "headers": FIELDS, "rows": records}}]}, snapshot_path)


def test_tencent_docs_connection(config_path: Path, token_override: str = "") -> None:
    """Verify read access to the configured document without downloading records."""
    token = token_override or read_tencent_docs_token(config_path)
    if not token:
        raise ValueError("请先配置腾讯文档令牌。")
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "smartsheet.list_fields",
            "arguments": {"file_id": MCP_FILE_ID, "sheet_id": MCP_SHEET_ID, "view_id": MCP_VIEW_ID},
        },
    }
    req = urllib.request.Request(
        MCP_ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": token, "Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            envelope = json.loads(response.read(256_000).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        message = "令牌无效或没有文档访问权限。" if exc.code in {401, 403} else f"腾讯文档服务返回 HTTP {exc.code}。"
        raise ValueError(message) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ValueError("无法连接腾讯文档服务，请检查网络。") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("腾讯文档服务响应格式无效。") from None
    if not isinstance(envelope, dict) or envelope.get("error"):
        raise ValueError("腾讯文档接口拒绝了请求，请检查令牌和文档权限。")
    result = envelope.get("result")
    if not isinstance(result, dict) or result.get("isError"):
        raise ValueError("无法读取目标腾讯文档，请检查文档权限。")
    fields: object = result.get("fields")
    for item in result.get("content", []):
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            continue
        try:
            parsed = json.loads(item["text"])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            if parsed.get("error"):
                raise ValueError("无法读取目标腾讯文档，请检查文档权限。")
            fields = parsed.get("fields", fields)
            break
    if not isinstance(fields, list) or not fields:
        raise ValueError("令牌有效，但无法读取目标腾讯文档字段。")


def read_catalog(
    path: Path,
    marks_path: Path,
    application_links: dict[str, str] | None = None,
    application_companies: set[str] | None = None,
    intent_states: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    snapshot = _read_json(path, {"rows": [], "synced_at": "", "sync_count": 0})
    marks = _read_json(marks_path, {})
    industry_mappings = {key.removeprefix("industry:"): value for key, value in marks.items() if key.startswith("industry:") and isinstance(value, str)}
    links = application_links or {}
    applied_companies = application_companies or set()
    active_company_keys = {
        key
        for row in snapshot.get("rows", [])
        if _is_opportunity_record(row) and row.get("active") is not False
        if (key := company_group_key(row.get("company")))
    }
    company_matches = _application_company_matches(applied_companies, active_company_keys)
    # Keep a mark only when it came from the old unsplit company row; marks on
    # individual job IDs are intentionally ignored by the company-level model.
    legacy_company_marks: dict[str, str] = {}
    for old_row in snapshot.get("rows", []):
        if not _is_opportunity_record(old_row) or old_row.get("active") is not False:
            continue
        old_mark = marks.get(old_row.get("id"))
        if old_mark in {"收藏", "不投"} and len(_split_jobs(str(old_row.get("job") or ""))) > 1:
            old_company_key = company_group_key(old_row.get("company"))
            if old_company_key:
                legacy_company_marks[old_company_key] = old_mark
    rows = []
    for row in snapshot.get("rows", []):
        if not _is_opportunity_record(row):
            continue
        item = dict(row)
        normalized_name = _split_jobs(str(item.get("job") or ""))
        if len(normalized_name) == 1:
            item["job"] = normalized_name[0]
        source_industry = _clean(item.get("industry"))
        source_industry_key = industry_key(source_industry)
        mapped_industry = industry_mappings.get(source_industry_key, "")
        item["industry_source"] = source_industry
        item["industry_mapping"] = mapped_industry
        item["industry"] = mapped_industry or source_industry
        item["industry_key"] = industry_key(item["industry"])
        source_id = _clean((item.get("raw") or {}).get("recordId") or (item.get("raw") or {}).get("record_id"))
        group_key = company_group_key(item.get("company"))
        mark = marks.get(f"company:{group_key}", legacy_company_marks.get(group_key, ""))
        favorite_key = f"favorite:company:{group_key}"
        if isinstance(marks.get(favorite_key), bool):
            favorite = marks[favorite_key]
        else:
            favorite = mark == "收藏" or legacy_company_marks.get(group_key) == "收藏"
        if mark == "收藏":
            mark = ""
        linked = item["id"] in links
        company_applied = group_key in company_matches
        item.update({
            "company_group_key": group_key,
            "company_display_name": company_group_display_name(item.get("company")),
            "mark": mark,
            "is_favorite": favorite,
            "mark_inherited": False,
            "applied": linked or company_applied or mark == "已投",
            "application_linked": linked,
            "application_company_matches": sorted(company_matches.get(group_key, set())),
            "application_id": links.get(item["id"]),
            "intent": (intent_states or {}).get(str(item["id"])),
        })
        rows.append(item)
    return {**snapshot, "rows": rows, "configured": True}


def update_mark(marks_path: Path, keys: str | list[str], mark: str) -> None:
    with catalog_mutation_lock(marks_path):
        _update_mark_unlocked(marks_path, keys, mark)


def _update_mark_unlocked(marks_path: Path, keys: str | list[str], mark: str) -> None:
    if mark == "收藏":
        update_favorite(marks_path, keys, True)
        return
    if mark not in {"", "已投", "不投"}:
        raise ValueError("无效的岗位标记")
    item_keys = [keys] if isinstance(keys, str) else keys
    item_keys = list(dict.fromkeys(key.strip() for key in item_keys if isinstance(key, str) and key.strip()))
    if not item_keys:
        raise ValueError("没有可更新的公司")
    if len(item_keys) > 5000:
        raise ValueError("单次更新公司数量过多")
    marks = _read_json(marks_path, {})
    for key in item_keys:
        marks[f"company:{key}"] = mark
    _atomic_json(marks_path, marks)


def update_favorite(marks_path: Path, keys: str | list[str], favorite: bool) -> None:
    with catalog_mutation_lock(marks_path):
        _update_favorite_unlocked(marks_path, keys, favorite)


def _update_favorite_unlocked(marks_path: Path, keys: str | list[str], favorite: bool) -> None:
    if not isinstance(favorite, bool):
        raise ValueError("收藏状态格式无效")
    item_keys = [keys] if isinstance(keys, str) else keys
    item_keys = list(dict.fromkeys(key.strip() for key in item_keys if isinstance(key, str) and key.strip()))
    if not item_keys:
        raise ValueError("没有可更新的公司")
    if len(item_keys) > 5000:
        raise ValueError("单次更新公司数量过多")
    marks = _read_json(marks_path, {})
    for key in item_keys:
        marks[f"favorite:company:{key}"] = favorite
        if marks.get(f"company:{key}") == "收藏":
            marks[f"company:{key}"] = ""
    _atomic_json(marks_path, marks)


def update_industry_mappings(marks_path: Path, mappings: list[dict[str, Any]]) -> None:
    with catalog_mutation_lock(marks_path):
        _update_industry_mappings_unlocked(marks_path, mappings)


def _update_industry_mappings_unlocked(marks_path: Path, mappings: list[dict[str, Any]]) -> None:
    if len(mappings) > 500:
        raise ValueError("一次最多整理 500 个行业分类")
    marks = _read_json(marks_path, {})
    for item in mappings:
        if not isinstance(item, dict):
            raise ValueError("行业分类格式无效")
        source = _clean(item.get("source"))
        target = _clean(item.get("target"))
        source_key = industry_key(source)
        if not source_key or len(target) > 80:
            raise ValueError("行业名称不能为空且不能超过 80 个字符")
        map_key = f"industry:{source_key}"
        if target and industry_key(target) != source_key:
            marks[map_key] = target
        else:
            marks.pop(map_key, None)
    _atomic_json(marks_path, marks)


def import_capture(payload: dict[str, Any], snapshot_path: Path) -> dict[str, Any]:
    requests = payload.get("requests")
    if not isinstance(requests, list):
        raise ValueError("扩展未提供页面响应；请在腾讯文档表格完成加载后重试。")
    candidates: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    for request in requests:
        if not isinstance(request, dict):
            continue
        data = request.get("responseJson")
        if isinstance(data, dict) and data.get("jobCatalogGrid") is True and data.get("complete") is True:
            headers = [_clean(value) for value in data.get("headers", [])] if isinstance(data.get("headers"), list) else []
            records = data.get("rows") if isinstance(data.get("rows"), list) else []
            if {"公司名称", "招聘岗位"}.issubset(headers) and records and all(isinstance(row, dict) for row in records):
                candidates.append(({"source": "visible-grid", "headers": headers}, records))
        for recordset in _find_recordsets(data):
            candidates.append((recordset[0], recordset))
    if not candidates:
        report = _capture_report_data(requests)
        _atomic_json(snapshot_path.with_name("job_catalog_capture_report.json"), report)
        raise ValueError("捕获响应中未识别到包含“公司名称”和“招聘岗位”列的数据；原快照已保留。捕获概览（不含请求头、认证信息或响应值）：" + _format_capture_report(report))
    headers, records = max(candidates, key=lambda item: len(item[1]))
    rows: list[dict[str, Any]] = []
    previous = _read_json(snapshot_path, {})
    old_rows = {row.get("id"): row for row in previous.get("rows", []) if isinstance(row, dict)}
    for record in records:
        source_values = record if isinstance(record, dict) else {}
        raw = {str(field): _raw_text(value) for field, value in source_values.items()}
        company, jobs = _clean(raw.get("公司名称", "")), raw.get("招聘岗位", "")
        if not company or not _is_opportunity_record({"company": company, "job": jobs or "岗位"}):
            continue
        stable = next((str(record[k]) for k in ("recordId", "record_id", "rowId", "row_id", "id") if record.get(k) not in (None, "")), "")
        source_updated_at = next((
            _raw_text(record[key]) for key in (
                "updated_at", "updatedAt", "updated_time", "update_time", "updateTime",
                "created_at", "createdAt", "created_time", "modified_time", "last_modified_time",
                "lastModifiedTime", "创建时间", "更新时间", "发布时间", "发布日期", "更新日期",
            ) if record.get(key) not in (None, "")
        ), "")
        if not source_updated_at:
            source_updated_at = next((
                _clean(raw[key]) for key in ("更新时间", "更新日期", "发布时间", "发布日期", "创建时间")
                if _clean(raw.get(key))
            ), "")
        unique_jobs: dict[str, str] = {}
        for job in _split_jobs(jobs):
            if not _is_opportunity_record({"company": company, "job": job}):
                continue
            unique_jobs.setdefault(_norm(job), job)
        job_names = list(unique_jobs.values())
        for offset, job in enumerate(job_names):
            normalized = "\0".join((_norm(company), _norm(job), _norm(raw.get("工作地点", ""))))
            identity = f"{stable}:{hashlib.sha256(_norm(job).encode()).hexdigest()[:12]}" if stable else hashlib.sha256(normalized.encode()).hexdigest()
            if stable:
                prior_matches = []
                for old_id, old in old_rows.items():
                    old_raw = old.get("raw") if isinstance(old.get("raw"), dict) else {}
                    prior_stable = _clean(old_raw.get("recordId") or old_raw.get("record_id"))
                    if not prior_stable and str(old_id).startswith(stable + ":"):
                        prior_stable = stable
                    if prior_stable == stable and _split_jobs(str(old.get("job") or "")) == [job]:
                        prior_matches.append(str(old_id))
                if len(prior_matches) == 1:
                    identity = prior_matches[0]
            rows.append({"id": identity, "company": company, "industry": _clean(raw.get("所在行业", "")), "type": _clean(raw.get("招聘类型", "")), "job": job, "location": _clean(raw.get("工作地点", "")), "apply_url": _clean(raw.get("内推链接", "")), "referral": _clean(raw.get("内推码", "")), "note": _clean(raw.get("备注", "")), "written_test": _clean(raw.get("笔试时间表", "")), "deadline": _clean(raw.get("截止日期", "")), "contact": _clean(raw.get("对接人", "")), "source_updated_at": source_updated_at, "raw": raw})
    if not rows:
        report = _capture_report_data(requests)
        _atomic_json(snapshot_path.with_name("job_catalog_capture_report.json"), report)
        raise ValueError("响应中没有包含公司和岗位名称的有效记录；原快照已保留。捕获概览：" + _format_capture_report(report))
    if len({row["id"] for row in rows}) != len(rows):
        report = _capture_report_data(requests)
        _atomic_json(snapshot_path.with_name("job_catalog_capture_report.json"), report)
        raise ValueError("捕获数据中有无法区分的重复公司/岗位记录；原快照已保留。捕获概览：" + _format_capture_report(report))
    active_ids = {row["id"] for row in rows}
    for row in rows:
        row["active"] = True
    for old_id, old in old_rows.items():
        if old_id not in active_ids:
            rows.append({**old, "active": False})
    added = len(active_ids - old_rows.keys())
    updated = sum(1 for row in rows if row.get("active") and row["id"] in old_rows and {**row, "active": True} != {**old_rows[row["id"]], "active": True})
    invalidated = sum(1 for old_id, old in old_rows.items() if old_id not in active_ids and old.get("active", True))
    snapshot = {"rows": rows, "synced_at": datetime.now(timezone.utc).isoformat(), "sync_count": len(active_ids), "source": "腾讯文档智能表格"}
    _atomic_json(snapshot_path, snapshot)
    return {"count": len(active_ids), "added": added, "updated": updated, "invalidated": invalidated, "synced_at": snapshot["synced_at"]}


def _find_recordsets(value: Any, depth: int = 0):
    if depth > 12:
        return
    if isinstance(value, list):
        if value and all(isinstance(item, dict) for item in value):
            for item in value:
                yield from _records_from_object(item)
            yield value
        for item in value:
            yield from _find_recordsets(item, depth + 1)
    elif isinstance(value, dict):
        if value.get("jobCatalogGrid") is True:
            return
        yield from _records_from_object(value)
        for item in value.values():
            yield from _find_recordsets(item, depth + 1)


def _capture_report_data(requests: list[Any]) -> dict[str, Any]:
    responses = [item for item in requests if isinstance(item, dict) and (item.get("responseStatus") is not None or item.get("responseJson") is not None or item.get("responseText"))]
    details = []
    found_fields: set[str] = set()
    grid_probes = []
    for request in responses[:60]:
        parsed = urlsplit(str(request.get("url") or ""))
        path = re.sub(r"(?<=/)[^/]{24,}(?=/|$)", "{segment}", parsed.path)[:100]
        value = request.get("responseJson")
        if isinstance(value, dict) and (value.get("jobCatalogGrid") is True or value.get("jobCatalogGridProbe") is True):
            grid_probes.append({"complete": value.get("complete") is True, "row_count": value.get("rowCount", 0), "diagnostic": value.get("diagnostic") if isinstance(value.get("diagnostic"), dict) else {}})
        keys = _json_shape_keys(value)
        found_fields.update(_find_field_labels(value))
        embedded_sheet = _find_embedded_smartsheet(value) if parsed.path.endswith("/dop-api/get/sheet") else []
        for embedded in embedded_sheet:
            found_fields.update(_find_field_labels(embedded))
        inspect_structure = parsed.path.endswith(("/dop-api/get/sheet", "/dop-api/opendoc"))
        details.append({"host": parsed.netloc[:80], "path": path, "status": request.get("responseStatus"), "content_type": str(request.get("responseContentType") or "")[:80], "json_keys": keys[:15], "json_kind": type(value).__name__ if value is not None else "none", "array_shapes": _json_array_shapes(value), "structure": _json_structure(value) if inspect_structure else [], "embedded_sheet_summary": [_decoded_summary(item) for item in embedded_sheet]})
    return {"captured_at": datetime.now(timezone.utc).isoformat(), "request_count": len(requests), "response_count": len(responses), "inspected_responses": details, "other_response_count": max(0, len(responses) - len(details)), "expected_column_labels_found": sorted(found_fields), "grid_probes": grid_probes[:10]}


def _format_capture_report(report: dict[str, Any]) -> str:
    if not report["response_count"]:
        return f"共收到 {report['request_count']} 条请求，但没有可检查的响应正文。请确认腾讯文档表格已在该标签页加载完成。"
    fields = "、".join(report["expected_column_labels_found"]) or "未在JSON字段名或文本值中发现预期列名"
    details = [_format_response_detail(item) for item in report["inspected_responses"]]
    extra = report["other_response_count"]
    grid_probes = report.get("grid_probes") or []
    probe_summary = ""
    if grid_probes:
        last = grid_probes[-1]
        diagnostic = last.get("diagnostic") or {}
        probe_summary = f"；页面网格探测：grid={diagnostic.get('grid_count', '?')}、行元素={diagnostic.get('row_element_count', '?')}、Canvas={diagnostic.get('canvas_count', '?')}、公司表头={diagnostic.get('has_company_header', '?')}、岗位表头={diagnostic.get('has_job_header', '?')}、完整={last.get('complete', False)}"
    return f"共 {report['response_count']} 条响应；检查 {len(details)} 条{f'（另有 {extra} 条未展开）' if extra else ''}。列名线索：{fields}{probe_summary}。" + "；".join(details)


def _format_response_detail(item: dict[str, Any]) -> str:
    arrays = ",".join(f"{entry['path']}({entry['count']})" for entry in item["array_shapes"][:3]) or "无"
    return f"{item['status'] or '?'} {item['content_type'] or '类型未知'} {item['host']}{item['path']} JSON字段={','.join(item['json_keys']) or '无'} 数组={arrays}"


def _json_shape_keys(value: Any, depth: int = 0) -> list[str]:
    if depth > 2:
        return []
    found: list[str] = []
    if isinstance(value, dict):
        found.extend(str(key)[:40] for key in list(value)[:20] if not re.fullmatch(r"[0-9a-fA-F-]{16,}|\d{8,}", str(key)))
        for child in list(value.values())[:8]:
            found.extend(_json_shape_keys(child, depth + 1))
    elif isinstance(value, list):
        for child in value[:5]:
            found.extend(_json_shape_keys(child, depth + 1))
    return list(dict.fromkeys(found))


def _json_array_shapes(value: Any, path: str = "$", depth: int = 0) -> list[dict[str, Any]]:
    if depth > 8:
        return []
    shapes: list[dict[str, Any]] = []
    if isinstance(value, dict):
        for key, child in list(value.items())[:40]:
            child_path = f"{path}.{key}"[:120]
            if isinstance(child, list):
                row = next((item for item in child if isinstance(item, dict)), None)
                shapes.append({"path": child_path, "count": len(child), "row_keys": _json_shape_keys(row)[:12] if row else []})
            else:
                shapes.extend(_json_array_shapes(child, child_path, depth + 1))
            if len(shapes) >= 8:
                return shapes[:8]
    elif isinstance(value, list):
        for index, child in enumerate(value[:5]):
            shapes.extend(_json_array_shapes(child, f"{path}[{index}]", depth + 1))
            if len(shapes) >= 8:
                break
    return shapes[:8]


def _json_structure(value: Any, path: str = "$", depth: int = 0, budget: list[int] | None = None) -> list[dict[str, Any]]:
    budget = budget if budget is not None else [120]
    if budget[0] <= 0 or depth > 12:
        return []
    budget[0] -= 1
    node = {"path": path[:160], "type": type(value).__name__}
    output = [node]
    if isinstance(value, dict):
        node["keys"] = [str(key)[:60] for key in list(value)[:30]]
        for key, child in list(value.items())[:30]:
            output.extend(_json_structure(child, f"{path}.{key}", depth + 1, budget))
            if budget[0] <= 0:
                break
    elif isinstance(value, list):
        node["count"] = len(value)
        if value:
            output.extend(_json_structure(value[0], f"{path}[0]", depth + 1, budget))
    elif isinstance(value, str):
        node["length"] = len(value)
        stripped = value.lstrip()
        try:
            nested = json.loads(value)
        except (ValueError, TypeError):
            nested = None
        if isinstance(nested, (dict, list)):
            node["encoding"] = "json-text"
            output.extend(_json_structure(nested, f"{path}<json>", depth + 1, budget))
        elif path.endswith(".smartsheet"):
            decoded, hint = _decode_embedded_payload(value)
            node["encoding"] = hint
            if decoded is not None:
                output.extend(_json_structure(decoded, f"{path}<decoded>", depth + 1, budget))
        elif stripped.startswith(("{", "[")):
            # Keep malformed JSON as metadata only; do not include the source string.
            node["encoding"] = "json-like-text-unparsed"
    return output


def _decode_embedded_payload(value: str) -> tuple[Any | None, str]:
    compact = re.sub(r"\s+", "", value)
    if not compact or len(compact) > 2_000_000:
        return None, "text-or-unknown (decode limit)"
    if re.fullmatch(r"[A-Za-z0-9_+/=-]+", compact):
        try:
            binary = base64.b64decode(compact + "=" * (-len(compact) % 4), altchars=b"-_", validate=True)
        except (ValueError, base64.binascii.Error):
            return None, "text-or-unknown"
        candidates = [(binary, "base64")]
        for window_bits, label in ((zlib.MAX_WBITS, "zlib"), (zlib.MAX_WBITS | 16, "gzip"), (-zlib.MAX_WBITS, "deflate")):
            try:
                inflater = zlib.decompressobj(window_bits)
                decoded = inflater.decompress(binary, 5_000_001)
                if len(decoded) <= 5_000_000 and inflater.eof:
                    candidates.append((decoded, f"base64+{label}"))
            except zlib.error:
                pass
        for decoded, label in candidates:
            if len(decoded) > 5_000_000:
                continue
            try:
                text_value = decoded.decode("utf-8")
                parsed = json.loads(text_value)
            except (UnicodeDecodeError, ValueError):
                continue
            if isinstance(parsed, (dict, list)):
                return parsed, f"{label}+json"
        return None, "base64 (decoded content is not JSON text)"
    return None, "text-or-unknown"


def _find_embedded_smartsheet(value: Any, depth: int = 0) -> list[Any]:
    if depth > 12:
        return []
    found: list[Any] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).casefold() == "smartsheet" and isinstance(child, str):
                decoded, _ = _decode_embedded_payload(child)
                if decoded is not None:
                    found.append(decoded)
            elif isinstance(child, (dict, list)):
                found.extend(_find_embedded_smartsheet(child, depth + 1))
    elif isinstance(value, list):
        for child in value[:100]:
            found.extend(_find_embedded_smartsheet(child, depth + 1))
    return found


def _decoded_summary(value: Any) -> dict[str, Any]:
    counts = {"dicts": 0, "lists": 0, "strings": 0, "scalars": 0}
    cell_like = 0
    def visit(item: Any, depth: int = 0) -> None:
        nonlocal cell_like
        if depth > 16:
            return
        if isinstance(item, dict):
            counts["dicts"] += 1
            if "t" in item and "v" in item:
                cell_like += 1
            for child in item.values():
                visit(child, depth + 1)
        elif isinstance(item, list):
            counts["lists"] += 1
            for child in item[:10000]:
                visit(child, depth + 1)
        elif isinstance(item, str):
            counts["strings"] += 1
        else:
            counts["scalars"] += 1
    visit(value)
    return {"root_type": type(value).__name__, "node_counts": counts, "cell_like_objects": cell_like, "canonical_labels_found": sorted(_find_field_labels(value))}


def _find_field_labels(value: Any, depth: int = 0) -> set[str]:
    if depth > 8:
        return set()
    labels = set(FIELDS)
    found: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key) in labels:
                found.add(str(key))
            found.update(_find_field_labels(child, depth + 1))
    elif isinstance(value, list):
        for child in value[:200]:
            found.update(_find_field_labels(child, depth + 1))
    elif isinstance(value, str):
        found.update(label for label in labels if label in value)
    return found
def _records_from_object(value: dict[str, Any]):
    fields = value.get("fields") or value.get("columns")
    records = value.get("records") or value.get("rows")
    if isinstance(fields, list) and isinstance(records, list):
        headers = [_clean(item.get("name") if isinstance(item, dict) else item) for item in fields]
        if "公司名称" in headers and "招聘岗位" in headers:
            output = []
            for item in records:
                if isinstance(item, dict):
                    cells = item.get("fields") or item.get("values") or item
                    if isinstance(cells, dict): output.append({**cells, **({"recordId": item.get("id")} if item.get("id") else {})})
                    elif isinstance(cells, list): output.append(dict(zip(headers, cells)))
                elif isinstance(item, list): output.append(dict(zip(headers, item)))
            if output: yield output


def _clean(value: Any) -> str:
    if value is None: return ""
    if isinstance(value, (int, float)): return str(value)
    if isinstance(value, list): return "、".join(filter(None, (_clean(v) for v in value)))
    if isinstance(value, dict):
        return _clean(value.get("text") or value.get("value") or value.get("name") or "")
    return str(value).strip()


def _raw_text(value: Any) -> str:
    if value is None: return ""
    if isinstance(value, (int, float)): return str(value)
    if isinstance(value, list): return "、".join(filter(None, (_raw_text(item) for item in value)))
    if isinstance(value, dict):
        for key in ("text", "value", "name", "link"):
            if value.get(key) is not None:
                return _raw_text(value[key])
        return ""
    return str(value)


def _split_jobs(value: str) -> list[str]:
    source = value.strip()
    separators = r"[、，,；;|｜\r\n]+"
    parts = []
    for part in re.split(separators, source):
        cleaned = re.sub(r"^[、，,；;\s]+|[、，,；;\s]+$", "", part).strip()
        if cleaned:
            parts.append(cleaned)

    if not parts:
        return [""]
    if len(parts) == 1:
        return parts

    # Only split compact lists of plausible job names. Category descriptions,
    # numbered sections, salary notes and prose are not reliable job records;
    # keep those source rows as a single overview instead of inventing choices.
    category_or_summary = re.search(
        r"(?:类|类别|方向|领域|职能)\s*[:：]|涵盖.{0,24}(?:方向|类别|岗位)|共\s*\d+\s*个(?:细分)?(?:职位|岗位)",
        source,
    )
    prose_markers = re.search(r"(?:……|\.\.\.|[。！？!?]|\b\d+[.、)])", source)
    too_many_parts = len(parts) > 12
    too_long = any(len(part) > 48 for part in parts)
    has_salary_or_description = re.search(r"\d\s*(?:万|k|K|w|W|元)|等[。；;]?$", source)
    if category_or_summary or prose_markers or too_many_parts or too_long or has_salary_or_description:
        return ["概览"]
    return parts


def _norm(value: str) -> str:
    return re.sub(r"\s+", "", value).casefold()


def _read_json(path: Path, default: Any) -> Any:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def _atomic_json(path: Path, value: Any) -> None:
    with catalog_mutation_lock(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)
