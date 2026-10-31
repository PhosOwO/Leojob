from __future__ import annotations

from datetime import datetime
from typing import Any

from jat.dashboard.job_catalog import company_group_key
from jat.resume.category_advice import build_resume_sections
from jat.resume.parse import parse_resume_text


DEMO_RESUME = """# 林予安｜AI 应用 / 全栈开发

## 实习经历
##### **云帆实验室 | AI 应用组**
**全栈开发实习生**
2025.06 - 2025.09
**智能知识助手｜课程项目**
- 使用 Python 与向量检索构建问答原型。
- 编写数据处理脚本并整理接口文档。

## 技能
Python、TypeScript、SQL、Git、向量检索、接口开发
"""


def _job_row(index: int, company: str, job: str, *, favorite: bool = False, applied: bool = False) -> dict[str, Any]:
    key = company_group_key(company)
    return {
        "id": f"demo-job-{index}", "company": company, "job": job,
        "industry": "互联网", "industry_source": "互联网", "industry_key": "互联网",
        "location": "多地", "referral": "", "type": "2027 校招", "note": "演示岗位",
        "open_date": "长期招聘", "apply_url": "", "active": True,
        "company_group_key": key, "company_display_name": company, "mark": "",
        "is_favorite": favorite, "applied": applied, "application_linked": False,
        "application_company_matches": [], "intent": None,
        "raw": {"recordId": f"demo-job-{index}"},
    }


class DemoBackend:
    """In-memory API fixtures for the shared Dashboard frontend."""

    def __init__(self) -> None:
        self.applications = [
            {"id": "demo-qimu", "company_uuid": "demo-company-qimu", "company_key": "qimu", "company": "栖木科技", "job": "后端开发工程师-Java", "progress": "官网查看", "last_query": "2026-10-30 19:21", "applied_at": "2026-10-21", "queryable": True},
            {"id": "demo-xingqiao", "company_uuid": "demo-company-xingqiao", "company_key": "xingqiao", "company": "星桥互动", "job": "AI全栈开发工程师", "progress": "HR初筛", "last_query": "2026-10-30 19:17", "applied_at": "2026-10-20", "queryable": True},
            {"id": "demo-yunfan", "company_uuid": "demo-company-yunfan", "company_key": "yunfan", "company": "云帆实验室", "job": "AI全栈工程师", "progress": "测评", "last_query": "2026-10-30 13:45", "applied_at": "2026-10-19", "queryable": True},
        ]
        self.rows = [
            _job_row(1, "栖木科技", "后端开发工程师-Java", applied=True),
            _job_row(2, "星桥互动", "AI全栈开发工程师", applied=True),
            _job_row(3, "云帆实验室", "AI全栈工程师", applied=True),
            _job_row(4, "青屿科技", "校园招聘岗位", favorite=True),
            _job_row(5, "星河智造", "机器学习平台工程师"),
            _job_row(6, "云杉科技", "数据开发工程师"),
            _job_row(7, "北辰出行", "客户端开发工程师"),
            _job_row(8, "青禾医疗", "数据分析师"),
            _job_row(9, "山海支付", "测试开发工程师"),
            _job_row(10, "木棉网络", "产品运营（校招）"),
            _job_row(11, "远帆能源", "后端研发工程师"),
            _job_row(12, "白露机器人", "嵌入式软件工程师"),
        ]
        self.categories = [
            {"id": "ai_full_stack", "label": "AI 全栈", "summary": "AI 应用与全栈研发岗位", "common_requirements": ["Python", "AI 应用", "工程交付"], "representative_job_keys": ["xingqiao|AI全栈开发工程师"], "job_keys": ["xingqiao|AI全栈开发工程师", "yunfan|AI全栈工程师"]},
            {"id": "backend", "label": "后端开发", "summary": "后端服务与系统开发岗位", "common_requirements": ["Java", "接口开发", "数据库"], "representative_job_keys": ["qimu|后端开发工程师-Java"], "job_keys": ["qimu|后端开发工程师-Java"]},
        ]
        self.skills: list[dict[str, str]] = []
        self.industry_mappings: dict[str, str] = {}
        self.sync_job = "demo-sync"

    def table(self) -> dict[str, Any]:
        headers = ["公司", "岗位", "官网进度", "上次查询", "同步状态"]
        histories = {
            item["company_uuid"]: [{
                "company": item["company"], "job_title": item["job"],
                "official_progress": item["progress"], "applied_at": item["applied_at"],
                "record_uuid": item["id"], "company_key": item["company_key"],
            }]
            for item in self.applications
        }
        return {
            "exists": True, "sheet": "applications", "headers": headers,
            "rows": [[item["company"], item["job"], item["progress"], item["last_query"], "可查询"] for item in self.applications],
            "site_urls": [""] * len(self.applications),
            "company_keys": [item["company_key"] for item in self.applications],
            "company_uuids": [item["company_uuid"] for item in self.applications],
            "row_uuids": [item["id"] for item in self.applications],
            "applied_dates": [item["applied_at"] for item in self.applications],
            "query_enabled": [item["queryable"] for item in self.applications],
            "history_counts": [1] * len(self.applications), "histories": histories,
        }

    def jd_matches(self) -> list[dict[str, Any]]:
        return [
            {
                "status": "matched_exact", "company": item["company_key"],
                "company_label": item["company"], "applied_title": item["job"],
                "matched_title": item["job"],
                "description": "参与业务系统与 AI 应用研发，协助完成需求分析、功能实现和交付。",
                "responsibilities": "参与功能设计与开发；维护服务接口；与产品和测试协作完成迭代。",
                "requirements": "熟悉至少一种开发语言；了解常见数据结构、接口设计和软件开发流程。",
                "bonus": "有相关课程项目或开源实践者优先。", "location": "多地",
                "project": "2027 校园招聘", "job_url": "",
            }
            for item in self.applications
        ]

    def table_response(self) -> dict[str, Any]:
        return {"ok": True, "table": self.table(), "jd_matches": {"exists": True, "matches": self.jd_matches()}}

    def catalog(self) -> dict[str, Any]:
        return {"configured": True, "exists": True, "rows": self.rows, "synced_at": "2026-10-30T08:00:00Z", "sync_count": 1}

    def get(self, route: str) -> tuple[int, dict[str, Any]]:
        if route == "/api/table":
            return 200, self.table_response()
        if route == "/api/job-catalog":
            return 200, {"ok": True, "catalog": self.catalog(), "event_cursor": 0}
        if route == "/api/opportunities":
            return 200, {"ok": True, "opportunities": {"configured": True, "exists": True, "rows": []}}
        if route == "/api/jd/categories":
            return 200, {"ok": True, "categories": self.categories}
        if route == "/api/resume/skills":
            return 200, {"ok": True, "skills": self.skills}
        if route == "/api/capture-preview":
            return 200, {"ok": True, "captures": []}
        if route == "/api/config":
            return 200, {"ok": True, "database": "演示数据（仅内存）"}
        if route == f"/api/sync/jobs/{self.sync_job}":
            return 200, {"ok": True, "job": {"state": "completed", "result": {
                **self.table_response(), "summary": {"result_status": "success", "rows_updated": len(self.applications), "diagnostics_saved": True, "messages": [], "failure_details": []},
            }}}
        return 404, {"ok": False, "error": "此操作在演示模式中不可用。"}

    def post(self, route: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if route == "/api/resume/import":
            return 200, {"ok": True, "markdown": DEMO_RESUME, "source_format": "md", "source_docx_base64": ""}
        if route == "/api/resume/category-advice":
            return 200, {"ok": True, "advice": self.advice(str(payload.get("resume_text") or DEMO_RESUME), str(payload.get("category_id") or "ai_full_stack"))}
        if route == "/api/resume/skills":
            skill = {"id": f"demo-skill-{len(self.skills) + 1}", "name": str(payload.get("name") or "演示偏好"), "content": str(payload.get("content") or "")}
            self.skills.append(skill)
            return 200, {"ok": True, "skill": skill, "skills": self.skills}
        if route == "/api/resume/skills/delete":
            self.skills = [item for item in self.skills if item["id"] != str(payload.get("id") or "")]
            return 200, {"ok": True, "skills": self.skills}
        if route == "/api/jd/categories/regenerate":
            return 200, {"ok": True, "categories": self.categories}
        if route == "/api/job-catalog/sync":
            return 200, {"ok": True, "synced_at": datetime.now().isoformat(timespec="seconds"), "rows": len(self.rows)}
        if route == "/api/job-catalog/favorite":
            keys = payload.get("company_keys", payload.get("company_key", ""))
            keys = keys if isinstance(keys, list) else [keys]
            for item in self.rows:
                if item["company_group_key"] in keys:
                    item["is_favorite"] = bool(payload.get("favorite"))
            return 200, {"ok": True}
        if route == "/api/job-catalog/mark":
            keys = payload.get("company_keys", payload.get("company_key", ""))
            keys = keys if isinstance(keys, list) else [keys]
            for item in self.rows:
                if item["company_group_key"] in keys:
                    item["mark"] = str(payload.get("mark") or "")
            return 200, {"ok": True}
        if route == "/api/job-catalog/applied":
            for item in self.rows:
                if item["id"] == payload.get("id"):
                    item["applied"] = True
            return 200, {"ok": True}
        if route in {"/api/job-catalog/industry-mappings", "/api/job-catalog/intents/update"}:
            if route == "/api/job-catalog/industry-mappings":
                mappings = payload.get("mappings", [])
                if isinstance(mappings, list):
                    for mapping in mappings:
                        if not isinstance(mapping, dict):
                            continue
                        source = str(mapping.get("source") or "").strip()
                        target = str(mapping.get("target") or "").strip()
                        if source:
                            if target and target != source:
                                self.industry_mappings[source] = target
                            else:
                                self.industry_mappings.pop(source, None)
                    for item in self.rows:
                        source = str(item.get("industry_source") or item.get("industry") or "").strip()
                        item["industry_mapping"] = self.industry_mappings.get(source, "")
                        item["industry"] = self.industry_mappings.get(source, source)
                        item["industry_key"] = item["industry"]
            return 200, {"ok": True}
        if route in {"/api/job-catalog/intents", "/api/job-catalog/import", "/api/jd/manual-upload", "/api/resume/export", "/api/resume/export-docx"}:
            return 403, {"ok": False, "error": "此操作在演示模式中不可用。"}
        if route == "/api/table/company":
            for item in self.applications:
                if item["id"] == payload.get("record_uuid") and payload.get("company_label"):
                    item["company"] = str(payload["company_label"])
            return 200, self.table_response()
        if route == "/api/table/delete":
            self.applications = [item for item in self.applications if item["id"] != payload.get("record_uuid")]
            return 200, {"ok": True, "record_uuid": payload.get("record_uuid"), **self.table_response()}
        if route == "/api/table/query":
            for item in self.applications:
                if item["id"] == payload.get("record_uuid"):
                    item["progress"] = "官网进度已确认"
                    item["last_query"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            return 200, {**self.table_response(), "summary": {"rows_updated": 1}}
        if route == "/api/sync":
            return 202, {"ok": True, "job_id": self.sync_job, "state": "running"}
        return 404, {"ok": False, "error": "此操作在演示模式中不可用。"}

    def advice(self, resume_text: str, category_id: str) -> dict[str, Any]:
        parsed = parse_resume_text(resume_text).to_dict()
        sections = build_resume_sections(parsed)
        anchor_section = next((item for item in sections if item["kind"] == "internship_project"), None)
        anchor_section = anchor_section or next(iter(sections), None)
        anchor = anchor_section["anchor_id"] if anchor_section else ""
        source_lines = [line.strip() for line in resume_text.splitlines() if line.strip()]
        section_text = str(anchor_section.get("raw_text", "")) if anchor_section else ""
        section_lines = [line.strip() for line in section_text.splitlines() if line.strip()]
        quote = next((line for line in section_lines if line.startswith(("- ", "* "))), "")
        if quote:
            quote = quote[2:].strip()
        if not quote:
            quote = next((line for line in source_lines if len(line) >= 8 and not line.startswith("#")), "")
        quote = quote.strip()
        if quote.startswith(("- ", "* ")):
            quote = quote[2:].strip()
        quote = quote.removeprefix("**").removesuffix("**")
        suggested = f"{quote.rstrip('。')}，并补充实际负责内容与验证结果。" if quote else "请补充一条可核实的项目成果。"
        comment = {
            "id": "demo-comment-1", "anchor_id": anchor, "target_quote": quote,
            "type": "edit", "priority": "must", "status": "pending",
            "title": "补充项目实现与验证", "summary": "说明个人负责的环节，并补上验证方式。",
            "reason": "岗位关注 AI 应用落地，具体过程能更清楚地呈现你的贡献。",
            "actions": ["写明负责模块", "补充验证过程"],
            "rewrite": {"original": quote, "suggested": suggested},
            "details": {"jd_evidence": ["参与 AI 应用研发"], "resume_evidence": ["已有问答原型项目"], "risk": "仅保留真实完成的内容。"},
        }
        for item in sections:
            item["comment_count"] = 1 if item["anchor_id"] == anchor else 0
        category = next((item for item in self.categories if item["id"] == category_id), self.categories[0])
        return {
            "category_id": category["id"], "category_label": category["label"],
            "review_summary": "项目经历与岗位方向相关。补充个人贡献和效果验证，让经历更容易判断。",
            "delivery_decision": {"decision": "recommend_apply", "label": "建议投递", "reason": "已有相关项目实践。"},
            "resume_version": {"suggested_name": f"{category['label']}简历", "positioning": "AI 应用开发", "reason": "已有可迁移的项目经历，适合进一步突出实现细节。"},
            "sections": sections, "comments": [comment], "source_markdown": resume_text,
        }

