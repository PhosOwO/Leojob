# 简历资料字段映射清单

本清单以 `parse_resume_profile` 的结构化路径为稳定身份；重复记录用 `section[index].key` 标识。数据库保存完整 JSON 到 `resume_fill_profiles.profile_json`，API 的 `profile` 保持这些路径不变，前端编辑按点路径读写，扩展自动填充再按字段别名映射到网页表单。数据库没有逐字段列，不能把显示标签当作存储 key。

## 记录类型与字段

除非标明，字段值均按原文保留的字符串保存；空字符串表示缺失。项目的 `bullets`、`links` 是字符串数组；其余记录属性是字符串。列表记录按数组下标独立归属，不能跨条合并。`basic` 与 `job_intent` 为单例对象；`self_evaluation`、`hobbies` 为单例字符串。

| 稳定路径前缀 / key | 显示名称与常见别名（前端/自动填充） | 类型及归属 | 保存/API/前端路径 |
|---|---|---|---|
| `basic.*` | 基本信息：姓名、姓名拼音、曾用名、性别、出生日期、民族、政治面貌、婚姻状况、证件类型/号码、身高、体重、健康状况、重大疾病史、技能特长、邮箱、手机、所在地、主页、籍贯（省/市/县）、户籍/户口性质、户口所在地（省/市/县）、生源地、高考生源地（省/市）、家庭/现居/通信地址、紧急联系人姓名/关系/电话 | 单例对象；文本为主，身高/体重/年龄为数字语义，出生日期为日期语义，性别/证件类型为枚举语义 | `profile_json.basic[key]`; `basic.key` |
| `job_intent.*` | 求职意向：目标/意向岗位、工作年限、求职/雇佣类型、当前薪资、预计入职/到岗时间、期望工作地点/城市、期望薪资、是否服从调剂、专项招聘类别 | 单例对象；字符串，时间/薪资/枚举按语义解释 | `profile_json.job_intent[key]`; `job_intent.key` |
| `education[i].*` | 教育经历：开始/入学时间、结束/毕业时间、就读时间、学历、学位、学校名称、学院/院系、专业、学习形式、专业课程、研究方向、毕业论文、GPA/成绩、专业排名、海外教育经历、辅修/双学位、导师、描述 | 重复对象；日期/月份、布尔语义（海外）、文本；`time_range` 是原文范围文本，不应覆盖开始/结束字段 | `profile_json.education[i][key]`; `education.i.key` |
| `experience[i].*` | 工作经历：开始/结束/起止时间、工作类型、公司、部门、薪资、职位、地点、工作内容/职责/成果、证明人及联系方式、离职原因、下属人数 | 重复对象；日期/月份、数字语义、文本；职责和成果为长文本 | `profile_json.experience[i][key]`; `experience.i.key` |
| `internships[i].*` | 实习经历：开始/结束/起止时间、实习类型、公司、部门、薪资、职位、地点、实习内容/职责/成果、证明人及联系方式、离职原因、下属人数 | 重复对象；日期/月份、数字语义、文本；实习内容和成果为长文本 | `profile_json.internships[i][key]`; `internships.i.key` |
| `projects[i].*` | 项目经历：开始/结束/起止时间、角色、项目名称、项目描述、本人职责、项目成果、项目链接、要点、链接列表 | 重复对象；日期/月份、文本、URL；`bullets`/`links` 数组 | `profile_json.projects[i][key]`; `projects.i.key` |
| `campus_experience[i].*` | 在校经历：开始/结束时间、经历类型、职位、工作内容 | 重复对象；日期/月份、文本 | `profile_json.campus_experience[i][key]`; 同路径 |
| `awards[i].*` | 获奖时间、奖励名称、等级、描述 | 重复对象；日期、文本/枚举 | `profile_json.awards[i][key]`; 同路径 |
| `language_skills[i].*` | 语言类型、证书、语言水平、成绩、掌握程度、听说能力、读写能力 | 重复对象；文本/枚举 | `profile_json.language_skills[i][key]`; 同路径 |
| `computer_skills[i].*` | 技能类型、掌握程度、技能详情 | 重复对象；文本 | `profile_json.computer_skills[i][key]`; 同路径 |
| `certificates[i].*` | 获得时间、证书名称、证书编号、说明 | 重复对象；日期/文本 | `profile_json.certificates[i][key]`; 同路径 |
| `family_members[i].*` | 姓名、关系、出生日期、电话、公司、职位、政治面貌 | 重复对象；日期/文本 | `profile_json.family_members[i][key]`; 同路径 |
| `publications[i].*` | 发表时间、刊物、层级、论文名称、描述、作者身份、影响因子、链接 | 重复对象；日期、文本/数字语义、URL | `profile_json.publications[i][key]`; 同路径 |
| `patents[i].*` | 日期、专利名称/编号/类型、成果 | 重复对象；日期、文本 | `profile_json.patents[i][key]`; 同路径 |
| `portfolio[i].*` | 作品名称、链接、描述 | 重复对象；文本、URL | `profile_json.portfolio[i][key]`; 同路径 |
| `competitions[i].*` | 竞赛名称、参与时间、详情 | 重复对象；文本/日期语义 | `profile_json.competitions[i][key]`; 同路径 |
| `skills[i].*` | 技能类别、技能内容 | 重复对象；文本；内容可含多项原文 | `profile_json.skills[i][key]`; 同路径 |
| `self_evaluation`, `hobbies` | 自我评价、兴趣爱好 | 单例长文本 | `profile_json[key]`; 同路径 |
| `application_extra.custom_fields[id]` | 用户自定义标签与值 | 动态 key；值为字符串或按记录保存的 `values[index]`；`module`/`scope`/`record_index` 决定模块及记录归属 | `profile_json.application_extra.custom_fields[id]`; 扩展按 ID 和模块约束 |

## 身份、归属与值策略

- 规范路径（含记录类型和数组下标）优先于显示标签；别名只用于网页表单字段发现/填充，不改变资料 key。
- 工作经历和实习经历是完全独立的记录集合，分别使用 `experience` 与 `internships`；在校经历继续使用 `campus_experience`。编辑器、API 和扩展按各自模块路径读写，不交叉合并或自动关联。
- 重新识别以当前资料为底稿：非空识别字段形成新增/更新预览，空字段与本次未识别的旧内容保留；重复记录仅在身份字段足以明确匹配时更新，否则作为新增记录保留旧记录。用户检查预览并点击“确认并保存”后提交，删除仍在资料编辑中手动操作。
- 兼容旧档案时，仅迁移 `experience` 中 `work_type` 明确含“实习”或 `intern` 的记录到 `internships`；分类不明确的记录保留在 `experience`。已存在的 `internships` 记录与迁移记录并存，迁移后从 `experience` 移除源记录，避免重复迁移和覆盖。
- 重复条目保留输入顺序，记录 `i` 只能由同类型片段的 `record_index=i` 支持。简历解析要求每个非空字段有可核对出处；未知路径、没有唯一所属片段或记录下标不一致时拒绝该解析结果并提示重试，不按名称猜测。
- 解析/确认接口白名单会把属性规范化为字符串（`projects.bullets/links` 保持数组），最多保留 30 条记录；基础字段最多 300 字符、意向 1000 字符、经历字段 8000 字符。缺失属性填空字符串/空数组。JSON 存储与 API 不做字段改名。
- 表单编辑按路径更新；保存完整 profile JSON。页面补充字段另存 `application_extra`，自定义字段以稳定 ID 保存，重复记录值用 index 保存。扩展候选匹配必须受模块限制。

## 已知重复定义与待收敛项

- 解析器 schema、服务器 `_validated_resume_fill_profile`、一键申请 `groups`/标签及扩展 `FIELD_MAPPINGS` 是并行定义，尚未由单一机器可读注册表生成。显示名称存在模块内重复（例如“开始时间”“证书名称”“掌握程度”），仅在对应 section 下安全。
- 服务器保留 `basic.age`、`basic.recent_company` 和 `job_intent.employment_type/current_salary`。解析 schema 已与服务器白名单对齐这些路径；年龄只接受原文明确值，不推算。
- `basic.native_place`、`basic.hukou`、`basic.mailing_address`、`job_intent.current_salary`、`employment_type`、`experience.location`、`projects.role/bullets/links` 等部分字段在编辑表单或解析 schema 中覆盖不一致。当前落库校验会保留服务端白名单字段；前端未配置控件的字段可能无法手工编辑，需后续统一 schema 与表单清单。
- 扩展中“最近公司”“最高学历”“证书名称”等方便字段可能取自经历/教育首条记录，属于明确的摘要回退；它们不等同于重复记录编辑，不得反向写入首条记录以外的记录。
- 自由文本（如日期范围、薪资范围、GPA、等级）不强制转为日期/数字，避免信息损失；自动填充目标控件类型不兼容时应跳过。
