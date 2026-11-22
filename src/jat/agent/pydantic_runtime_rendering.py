"""Internal pydantic runtime rendering module."""

from __future__ import annotations

import re

from typing import Any, AsyncGenerator, Literal

from urllib.parse import urlencode, urlsplit

from jat.agent.pydantic_runtime_models import RuntimeFault
from jat.progress.site_status import UI_STATUS

def _render_search_answer(result: dict[str, Any]) -> str:
    """Render user-facing facts from the validated business result only."""
    total = result["total"]
    records = result["records"][:8]
    history_mode = result.get("mode") == "history"
    if total == 0:
        return "小狸查过啦～暂时没有找到符合条件的历史投递记录 🦊" if history_mode else "小狸查过啦～暂时没有找到符合条件的最新投递记录 🦊"
    lines = [
        f"小狸查到了 **{total} 条历史投递记录**～🦊" if history_mode
        else f"小狸查到了 **{total} 条投递记录**～🦊"
    ]
    if len(records) < total:
        lines.append(f"先把目前显示的 {len(records)} 条按公司和进度整理给你：")
    elif history_mode:
        lines.append("我按公司和进度归好啦：")

    companies: dict[str, dict[str, Any]] = {}
    for record in records:
        company = record.get("company") or "公司未记录"
        title = record.get("job_title") or "岗位未记录"
        local_status = record.get("application_status") or "未记录"
        official_status = record.get("official_progress") or "未记录"
        sync_status = UI_STATUS.get(record.get("sync_status") or "", record.get("sync_status") or "")
        if official_status != "未记录":
            status = f"官网显示{official_status}"
            if local_status not in {"未记录", official_status}:
                status += f"（本地记录为{local_status}）"
        elif local_status != "未记录":
            status = f"本地记录为{local_status}，官网进度暂未记录"
        else:
            status = "本地和官网暂未记录进度"
        if sync_status == "需手动更新" and official_status == "未记录":
            status += "，需到官网手动查看"
        elif sync_status == "可查询" and official_status == "未记录":
            status += "，可尝试同步官网进度"
        company_entry = companies.setdefault(company, {"record_count": 0, "statuses": {}})
        company_entry["record_count"] += 1
        status_entry = company_entry["statuses"].setdefault(status, {"titles": {}})
        status_entry["titles"][title] = status_entry["titles"].get(title, 0) + 1

    for company, company_entry in companies.items():
        if len(companies) > 1 or company_entry["record_count"] > 1:
            lines.append(f"- **{company}**（{company_entry['record_count']} 条）")
            indent = "  "
        else:
            lines.append(f"- **{company}**")
            indent = "  "
        for status, status_entry in company_entry["statuses"].items():
            status_count = sum(status_entry["titles"].values())
            titles = [
                f"{title}（{count} 条）" if count > 1 else title
                for title, count in status_entry["titles"].items()
            ]
            title_summary = "、".join(titles)
            if len(company_entry["statuses"]) == 1 and company_entry["record_count"] == 1:
                lines[-1] += f"的{title_summary}：{status}。"
            else:
                lines.append(f"{indent}- {status}（{status_count} 条）：{title_summary}。")
    return "\n".join(lines)

def _requests_application_history(text: str) -> bool:
    """Enable all matching application records only for an explicit history request."""
    lowered = text.casefold()
    if "历史" in lowered and any(term in lowered for term in ("投递", "申请", "应聘")):
        return True
    return bool(re.search(
        r"(?:之前|以前|以往|曾经|过往|早先).{0,8}(?:投递|申请|应聘)|"
        r"(?:投递|申请|应聘).{0,8}(?:之前|以前|以往|曾经|过往|早先)",
        lowered,
    ))

def _is_capabilities_question(text: str) -> bool:
    normalized = re.sub(r"[\s，。！？!?、]+", "", text.casefold())
    return normalized in {
        "你可以做什么", "你能做什么", "你会做什么", "你可以帮我做什么", "你能帮我做什么",
        "你能帮我处理什么", "你能帮我什么", "小狸可以做什么", "小狸能做什么",
        "小狸可以帮我做什么", "有哪些功能", "你有哪些功能", "你有什么能力",
    }

def _render_capabilities_answer() -> str:
    return (
        "我可以帮你：\n"
        "- 查询每家公司的最新投递进度；你明确询问某家公司的历史投递时，也可以查看历史记录。\n"
        "- 搜索和推荐本地岗位，查看岗位详情与 JD。\n"
        "- 分析你在当前会话中提供的简历，给出求职建议。\n"
        "- 汇总本机同步诊断信息、查看官网同步任务状态。\n"
        "- 按你的明确要求更新投递跟踪状态、岗位标记、导入 JD、归档公司投递，或发起官网查询与同步。\n"
        "查询会依据本机业务数据返回；涉及写入或官网请求时，我会先说明目标并请你确认。"
    )

def _requested_job_location(text: str) -> str | None:
    common_cities = (
        "北京", "上海", "广州", "深圳", "杭州", "南京", "成都", "武汉", "苏州", "西安",
        "天津", "重庆", "长沙", "郑州", "合肥", "青岛", "厦门", "宁波", "东莞", "佛山",
        "珠海", "济南", "大连", "沈阳", "无锡", "福州", "昆明", "南昌", "南宁", "贵阳",
        "海口", "石家庄", "哈尔滨", "长春", "兰州", "太原", "乌鲁木齐", "香港", "澳门",
    )
    city_pattern = "|".join(map(re.escape, common_cities))
    patterns = (
        r"(?:在|位于|地点(?:是|为)?)([\u4e00-\u9fff]{2,8}?)(?:的|岗位|职位|工作|招聘|有哪些|吗|$)",
        rf"(?:推荐|找|搜索|看看|查询)?({city_pattern})(?:的)?(?:岗位|职位|工作机会)",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    return None

def _safe_job_url(value: object) -> str | None:
    if not isinstance(value, str) or not value or any(char.isspace() for char in value):
        return None
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        return None
    return value.replace("(", "%28").replace(")", "%29")

def _job_apply_href(job: dict[str, Any]) -> str | None:
    job_id = str(job.get("id") or "")
    company = str(job.get("company") or "")
    title = str(job.get("job") or "")
    if not job_id or not company or not title:
        return None
    params = urlencode({
        "job_id": job_id,
        "company": company,
        "job": title,
    })
    return f"jat-apply://apply?{params}"

def _markdown_plain_text(value: object) -> str:
    return str(value or "").replace("[", "［").replace("]", "］")

def _render_read_answer(tool_name: str, result: dict[str, Any], *, current_request: str = "") -> str:
    if tool_name == "applications_search":
        return _render_search_answer(result)
    if tool_name in {"jobs_search", "jobs_recommend"}:
        jobs = result["jobs"][:10]
        if not result["total"]:
            if result.get("target_label"):
                return f"小狸暂时没找到符合「{result['target_label']}」求职意向的公司岗位～可以调整分析目标或地点再试试 🦊"
            if tool_name == "jobs_recommend":
                return "小狸暂时没找到符合你这次描述条件的公司岗位～换个关键词或地点再试试吧 🦊"
            return "小狸暂时没找到符合条件的岗位～换个关键词或地点再试试吧 🦊"
        target_label = _markdown_plain_text(result.get("target_label") or "")
        is_recommendation = tool_name == "jobs_recommend"
        if target_label:
            lines = [f"按「{target_label}」求职意向，找到 **{result.get('total_companies', 0)} 家公司**，共 **{result['total']} 个相关岗位**～🦊"]
        elif is_recommendation:
            lines = [f"未读取到分析目标分类，先按本次描述筛选：找到 **{result.get('total_companies', 0)} 家公司**，共 **{result['total']} 个岗位**～🦊"]
        else:
            lines = [f"小狸找到 **{result['total']} 个岗位**啦～🦊"]
        requested_location = _requested_job_location(current_request)
        companies: dict[str, dict[str, Any]] = {}
        for job in jobs:
            company = _markdown_plain_text(job.get("company") or "公司未记录")
            entry = companies.setdefault(company, {"jobs": [], "locations": []})
            title = _markdown_plain_text(job.get("job") or "岗位未记录")
            apply_url = _safe_job_url(job.get("apply_url"))
            job_entry = next((item for item in entry["jobs"] if item["title"] == title), None)
            if job_entry is None:
                job_entry = {"title": title, "actions": []}
                entry["jobs"].append(job_entry)
            action = {"job": job, "url": apply_url}
            if apply_url and not any(
                existing["url"] == apply_url
                for existing in job_entry["actions"]
            ):
                job_entry["actions"].append(action)
            location = _markdown_plain_text(job.get("location") or "")
            if location and location not in entry["locations"]:
                entry["locations"].append(location)
        if len(jobs) < result["total"]:
            if is_recommendation:
                lines.append(f"先展示前 {len(jobs)} 个岗位，归并为 {len(companies)} 家公司：")
            else:
                lines.append(f"先看前 {len(jobs)} 个岗位，涉及 {len(companies)} 家公司：")
        for company, entry in companies.items():
            categories = entry["jobs"]
            category_names = [item["title"] for item in categories]
            if is_recommendation and len(categories) > 3:
                category_text = f"有 {len(categories)} 个相关岗位，包括{'、'.join(category_names[:2])}等"
            elif is_recommendation:
                category_text = f"有相关岗位：{'、'.join(category_names)}"
            elif len(categories) > 4:
                category_text = f"{len(categories)} 个招聘类别，包括{'、'.join(category_names[:3])}等"
            else:
                category_text = "、".join(category_names)
            location_text = ""
            if requested_location:
                matched_count = sum(requested_location.casefold() in location.casefold() for location in entry["locations"])
                if entry["locations"] and matched_count == len(entry["locations"]):
                    location_text = f"；地点信息均包含{requested_location}"
                    if any(location.strip() != requested_location for location in entry["locations"]):
                        location_text += "，也覆盖其他城市"
                elif matched_count:
                    location_text = f"；其中部分地点信息包含{requested_location}"
                elif not entry["locations"]:
                    location_text = "；岗位地点暂未提供"
                else:
                    location_text = f"；返回的地点信息未能确认包含{requested_location}"
            elif entry["locations"]:
                location_text = f"；工作地点包括{ '、'.join(entry['locations'][:2]) }"
                if len(entry["locations"]) > 2:
                    location_text += "等"
            company_line = f"- **{company}**：{category_text}{location_text}。"
            company_apply_href = None
            for item in categories:
                for action in item["actions"]:
                    href = _job_apply_href(action["job"])
                    if not href:
                        continue
                    company_apply_href = href
                    break
                if company_apply_href:
                    break
            if company_apply_href:
                apply_title = next((
                    item["actions"][0]["job"].get("job")
                    for item in categories if item["actions"]
                ), "匹配岗位")
                action_label = f"去投递（{_markdown_plain_text(apply_title)}）" if is_recommendation else "去投递"
                company_line += f" [{action_label}]({company_apply_href})"
            lines.append(company_line)
        return "\n".join(lines)
    if tool_name == "job_detail":
        job = result["job"]
        lines = [f"小狸找到这个岗位啦～🦊\n**{job.get('company') or '公司未记录'}**的{job.get('job') or '岗位未记录'}"]
        apply_url = _safe_job_url(job.get("apply_url"))
        action_href = _job_apply_href(job) if apply_url else None
        if action_href:
            lines.append(f"[去投递]({action_href})")
        for label, key in (("地点", "location"), ("行业", "industry"), ("项目", "project"),
                           ("截止时间", "deadline"), ("岗位介绍", "description"),
                           ("工作内容", "responsibilities"), ("任职要求", "requirements"),
                           ("加分项", "bonus")):
            value = job.get(key)
            if value:
                lines.append(f"{label}：{value}")
        return "\n".join(lines)
    if tool_name == "diagnostics_summary":
        features = result["features"]
        if not features:
            return f"{result['since']} 内没有可汇总的诊断数据。"
        lines = [f"{result['since']} 诊断汇总（读取 {result['files_read']} 个日志文件）："]
        for feature, counts in list(features.items())[:20]:
            omitted = []
            if counts.get("omitted_stage_count"):
                omitted.append(f"省略阶段 {counts['omitted_stage_count']} 项")
            if counts.get("omitted_outcome_count"):
                omitted.append(f"省略业务结果 {counts['omitted_outcome_count']} 项")
            if counts.get("omitted_issue_count"):
                omitted.append(f"省略问题类别 {counts['omitted_issue_count']} 项")
            suffix = f"（{'；'.join(omitted)}）" if omitted else ""
            lines.append(f"- {feature}：{counts['operations']} 批，正常 {counts['normal_return']}，异常 {counts['exception_end']}{suffix}")
        if result.get("omitted_feature_count"):
            lines.append(f"另有 {result['omitted_feature_count']} 个诊断类别未展开。")
        return "\n".join(lines)
    if tool_name == "resume_analysis":
        decision = result["delivery_decision"]
        version = result["resume_version"]
        lines = ["简历分析完成（建议内容请结合你的真实经历核对）：", result["review_summary"]]
        lines.append(f"投递建议：{decision['label']}。{decision['reason']}")
        lines.append(f"建议版本：{version['suggested_name']}；定位：{version['positioning']}")
        for item in result["comments"]:
            line = f"- {item['title']}：{item['summary']}"
            if item["suggested"]:
                line += f" 建议表述：{item['suggested']}"
            lines.append(line)
        return "\n".join(lines)
    if tool_name == "job_mark_update":
        previous = result["previous_mark"] or "未标记"
        new = result["mark"] or "清除标记"
        return f"已将 {result['company']} 的公司级岗位标记从 {previous} 更新为 {new}，影响 {result['affected_job_count']} 个当前岗位。"
    if tool_name == "jd_import":
        return f"已将 {result['company']}｜{result['job_title']} 的 JD 保存到本机投递记录。"
    if tool_name == "archive_company_applications":
        return f"已归档 {result['company']} 的全部未归档投递记录，共 {result['archived_count']} 条。"
    if tool_name in {"start_batch_sync", "company_status_query", "sync_status"}:
        if result["state"] in {"running", "queued", "cancel_requested"}:
            if result["state"] == "cancel_requested" or result.get("cancel_requested"):
                verb = "官网同步正在停止"
            else:
                verb = "官网同步已启动" if tool_name != "sync_status" else "官网同步仍在运行"
            progress = f"当前进度 {result['completed_companies']}/{result['total_companies']} 家公司"
            suffix = "；已发出的官网请求会等待结果" if verb == "官网同步正在停止" else ""
            return f"{verb}，任务编号 {result['job_id']}；{progress}。本机记录更新 {result['rows_updated']} 条{suffix}。"
        progress = f"已处理 {result['completed_companies']}/{result['total_companies']} 家公司"
        labels = {
            "succeeded": "官网同步完成",
            "partial_failure": "官网同步部分完成，部分公司失败",
            "failed": "官网同步失败",
            "outcome_unknown": "同步结果未知；请先检查本机投递记录，不会自动重跑",
            "cancelled": "官网同步已取消",
        }
        return f"{labels[result['state']]}；{progress}，更新 {result['rows_updated']} 条，失败 {result['failure_count']} 项。"
    raise RuntimeFault("result_validation")

def _text_chunks(text: str, size: int = 48) -> list[str]:
    return [text[index:index + size] for index in range(0, len(text), size)]

def _requests_recommendation_then_details(prompt: str) -> bool:
    quoted = re.sub(
        r"“[^”]*”|‘[^’]*’|「[^」]*」|『[^』]*』|\"[^\"\n]*\"|'[^'\n]*'|`[^`]*`",
        " ", prompt,
    )
    if re.search(r"(?:不要|别|不需要|不想|无需|不用|先别|暂时不).{0,24}(?:推荐|读取|查看|打开|读|查阅|JD|详情)", quoted):
        return False
    if re.search(r"翻译|改写|引用|举例|示例|解释这句话", quoted):
        return False
    recommendation = re.search(r"推荐|帮我挑|适合我的", quoted)
    details = re.search(r"(?:读取|查看|看看|打开|读|查阅).{0,30}(?:JD|详情|职位描述|岗位描述|职责|任职要求)|(?:JD|职位描述|岗位描述|职责|任职要求).{0,20}(?:读取|查看|看看|打开|读|查阅)", quoted, re.IGNORECASE)
    side_effect = re.search(r"更新|修改|改成|改为|设为|删除|归档|同步|标记|已投|提交|导入|保存|写入", quoted)
    return bool(recommendation and details and not side_effect)

def _is_clear_clarification(text: str) -> bool:
    if len(text) > 500:
        return False
    if text.endswith(("?", "？")):
        return True
    return bool(re.search(
        r"(?:请问|你想(?:先|要)?|你希望|需要我|要我|哪家|哪一个|哪一条|什么信息|"
        r"请提供|请补充|请说明|能否告诉我|可以告诉我|告诉我.*(?:公司|岗位|目标))",
        text,
    ))

def _ambiguous_job_action_question(text: str) -> str | None:
    """Return a fixed clarification only for broad job-record requests without an action."""
    if not re.search(r"求职|投递|申请", text):
        return None
    if not re.search(r"处理|帮我弄|怎么做|做一下|安排一下", text):
        return None
    specific_action = re.search(
        r"查询|查一下|查查|看看|查看|搜索|找(?:一下|些|出)?|推荐|匹配|详情|JD|进度|"
        r"更新|修改|改成|改为|设为|归档|同步|标记|分析|导入|删除|提交|保存",
        text,
        re.IGNORECASE,
    )
    if specific_action:
        return None
    return "你希望我查询投递进度、修改投递跟踪状态、归档记录，还是做其他事？"

def _render_intent_update_answer(result: dict[str, Any]) -> str:
    return (
        f"已将 {result['company']}｜{result['job_title']} 的投递跟踪状态从 "
        f"{result['previous_status']} 更新为 {result['status']}。"
    )
