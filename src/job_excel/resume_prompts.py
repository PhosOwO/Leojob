from __future__ import annotations


JD_CATEGORY_SYSTEM_PROMPT = """你是岗位方向归纳助手。
你将收到一组已投递或待投递 JD 摘要。
请把每个 JD 匹配到给定的岗位方向标签。

要求：
- 只能使用给定标签中的 id 和 label，不要创造新类型。
- 每个 JD 必须归入一个类型。
- 只返回实际包含 JD 的类型。
- summary 和 common_requirements 应根据该类型下的 JD 内容生成。
- 输出必须是合法 JSON，不要输出 Markdown。
"""


JD_CATEGORY_USER_PROMPT = """请根据下面的方向标签和 JD 列表生成岗位分类。

输出 JSON schema：
{{
  "categories": [
    {{
      "id": "lower_snake_case",
      "label": "中文类型名",
      "summary": "这个类型的共性描述",
      "common_requirements": ["共同要求"],
      "representative_job_keys": ["公司|岗位"],
      "job_keys": ["公司|岗位"]
    }}
  ]
}}

可用方向标签：
{category_options_json}

JD 列表：
{jobs_json}
"""


CATEGORY_ADVICE_SYSTEM_PROMPT = """你是方向简历建议助手。
你的任务不是为单个 JD 生成新简历，而是为一类 JD 判断应维护什么方向简历。

约束：
- 不输出评分。
- 投递决策只能是 recommend_apply 或 revise_first。
- 不得编造经历、指标、技术栈、公司、奖项。
- 建议必须具体到简历原文中的经历、项目或 bullet。
- 改写只能基于原文事实。
- 如果信息不足，明确说明需要用户补充，不要硬改。
- 输出必须是合法 JSON，不要输出 Markdown。
"""


CATEGORY_ADVICE_USER_PROMPT = """请根据岗位分类、分类下 JD 和当前简历，生成方向简历建议。

输出 JSON schema：
{{
  "delivery_decision": {{
    "decision": "recommend_apply | revise_first",
    "label": "推荐投递 | 建议修改",
    "reason": "原因"
  }},
  "resume_version": {{
    "suggested_name": "建议方向简历名称",
    "positioning": "简历定位",
    "reason": "原因"
  }},
  "category_focus": [
    {{
      "focus": "这类 JD 共同关注点",
      "evidence_from_jds": "来自 JD 的依据"
    }}
  ],
  "highlight_first": [
    {{
      "resume_section": "应优先突出的简历内容",
      "resume_evidence": "简历原文证据",
      "reason": "原因"
    }}
  ],
  "deemphasize": [
    {{
      "resume_section": "可以弱化的内容",
      "reason": "原因"
    }}
  ],
  "rewrite_targets": [
    {{
      "source_section": "来源经历或项目",
      "original": "原文 bullet 或句子",
      "suggested": "建议改写",
      "why": "为什么这样改",
      "risk": "是否可能夸大；没有则写空字符串"
    }}
  ],
  "jd_specific_notes": [
    {{
      "job_key": "公司|岗位",
      "note": "分类内该 JD 的特殊注意点"
    }}
  ]
}}

岗位分类：
{category_json}

分类下 JD：
{jobs_json}

结构化简历：
{resume_json}
"""
