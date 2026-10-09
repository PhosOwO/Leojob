# 统一执行与异常诊断

公共机制位于 `src/jat/executor/`，业务错误定义跟随业务模块。诊断收集器不负责网络重试或修改Excel。当前接入捕获导入、官网查询和Excel同步；简历分析尚未接入。

```python
from pathlib import Path
from jat.executor import IssueSpec, operation, record_issue, stage

TEXT_EMPTY = IssueSpec("resume.TEXT_EMPTY", "简历文本为空", "请提供简历文本")

with operation(feature="resume", name="analyze", directory=Path("logs")) as run:
    with stage("input_validation"):
        record_issue(TEXT_EMPTY, action="暂停分析")
```

每个用户触发的顶层操作有一个批次 UUID；嵌套调用复用该批次，线程间上下文隔离。捕获导入、进度查询和Dashboard同步分别使用 `capture`、`progress`、`sync` feature 名称。每次操作落盘为一个 JSON Lines 文件：`<诊断根目录>/YYYY/MM/DD/<operation-uuid>.log`。日期按运行机器的本机日期生成。源码开发时默认根目录为项目根目录下的 `logs/`，此目录已加入 `.gitignore`；打包运行且无法识别项目根目录时，使用操作系统用户数据目录（Windows 为 `%LOCALAPPDATA%/JobApplicationTracker/logs`，其他系统为 `$XDG_STATE_HOME/job-application-tracker/logs`，未设置时为 `~/.local/state/job-application-tracker/logs`）。可通过 `JAT_DIAGNOSTICS_DIR` 配置绝对或相对路径。

文件中每行是一个 JSON 事件，至少包含批次 UUID、带本机时区的时间、feature、operation、stage、severity、error_code、脱敏 evidence、suggestion 和 recovery_status；还可能包含确定程度、事件摘要、处理动作、公司 key、记录 UUID 和代码位置。顶层操作与显式阶段记录开始、成功或失败；跳过和恢复也记录为独立生命周期事件。失败阶段会同时记录归一化业务分类或 `executor.UNEXPECTED_ERROR`，不会把错误堆栈展示给用户。解析回退成功时，已由回退解决的前序问题标记为 recovered。调用方通过 `diagnostics_id` 和 `diagnostics_saved` 获取批次及落盘状态。

诊断继续沿用结构化证据白名单、异常分类、嵌套 operation 合并和 ContextVar 隔离。不会把异常原文、请求/响应正文或源码片段写入日志。Cookie、Authorization/Bearer、CSRF token、密码、验证码、邮箱和手机号等敏感值会被过滤或隐藏；URL 查询参数和片段也不会保存。新增证据应先经过白名单和脱敏处理，禁止在 Issue 文案、建议或 action 中拼入凭据或用户内容。

## 当前异常映射

| 命名空间 | 错误码 | 场景 |
| --- | --- | --- |
| capture | LISTENER_FAILED | 插件监听安装失败 |
| capture | NO_REQUESTS | 没有捕获请求 |
| capture | RESPONSE_BODY_MISSING | 相关请求缺少正文 |
| capture | BUFFER_TRUNCATED | 捕获缓存达到上限 |
| capture | HELPER_UNREACHABLE | 本地助手连接失败 |
| capture | HELPER_AUTH_REJECTED | 本地助手拒绝凭据 |
| capture | RESPONSE_NOT_JSON | 正文不是 JSON |
| capture | JSON_INVALID | JSON 格式无效，记录行列位置 |
| capture | APPLICATION_ENDPOINT_NOT_FOUND | 未识别个人投递接口 |
| capture | ENDPOINT_CONFLICT | 通用候选中同一申请 ID 的状态相互矛盾 |
| capture | ITEMS_PATH_MISMATCH | 已知规则列表路径失效 |
| capture | BUILTIN_RULES_INVALID | 本地规则文件无法读取；通用解析仍会继续尝试 |
| capture | JOB_FIELD_MISSING | 岗位字段不可识别 |
| capture | APPLICATION_ID_MISSING | 个人申请 ID 不可验证 |
| capture | STATUS_FIELD_MISSING | 状态字段缺失 |
| capture | STATUS_UNMAPPED | 状态无法解释，使用文字兜底 |
| capture | COMPANY_UNCERTAIN | 显示名称仍为域名等待确认标识 |
| capture | RECORDS_PARTIALLY_PARSED | 部分记录被跳过 |
| capture | RULE_DISCOVERY_FAILED | 模型规则发现失败，记录配置/请求/输出等类别 |
| capture | RULE_VALIDATION_FAILED | 新规则未通过本地验证 |
| capture | RULE_SAVE_FAILED | 规则未保存，但本次解析结果仍继续导入 |
| capture | SESSION_IMPORT_FAILED | 会话配置未写入本机 |
| capture | SITE_STATUS_UPDATE_FAILED | Excel已更新，但Dashboard站点状态未刷新 |
| progress | SESSION_MISSING | 缺少可用登录凭据 |
| progress | AUTH_REJECTED | 401 或明确未登录业务响应 |
| progress | SESSION_EXPIRED | 业务响应明确说明登录过期 |
| progress | ACCESS_DENIED | 403，具体原因未确认 |
| progress | ENDPOINT_UNCONFIGURED | 没有已验证的主动查询接口 |
| progress | ENDPOINT_UNAVAILABLE | 404/405/410 |
| progress | RATE_LIMITED | 429 |
| progress | REQUEST_TIMEOUT | 查询超时 |
| progress | CONNECTION_FAILED | 网络连接失败 |
| progress | RESPONSE_REJECTED | HTTP 异常或明确业务失败 |
| sync | WORKBOOK_INVALID | 工作簿或工作表读取/初始化失败 |
| sync | FILE_ACCESS_DENIED | 工作簿保存因权限/占用失败 |
| sync | WRITE_FAILED | 捕获导入过程的其他工作簿写入失败 |
| sync | SITE_STATUS_WRITE_FAILED | 工作簿已保存，但 Dashboard 站点状态文件未刷新 |
| sync | DIAGNOSTIC_SAVE_FAILED | 保留的错误码；目前诊断文件自身写入失败通过 `diagnostics_saved=false` 单独返回，因为故障日志目标不可用 |
| sync | RECORD_IDENTITY_CONFLICT / FIELD_VALUE_INVALID | 已定义但当前没有对应的身份/列约束校验接入 |
| executor | STAGE_STARTED / STAGE_SUCCEEDED / STAGE_SKIPPED / STAGE_RECOVERED / STAGE_FAILED | 阶段生命周期；失败事件只在本地诊断文件中 |
| executor | UNEXPECTED_ERROR | 未分类异常，记录异常类型与代码位置 |

## 结果与恢复

- 成功：本次操作完成；已确认个人接口返回空列表也是有效结果，保留历史记录。
- 警告：采用文字兜底或有部分记录无法提取。
- 部分失败：部分记录已更新，同时存在未恢复的错误。批量同步的站点查询失败会保留该站点旧值并继续其他站点/记录；捕获解析会跳过不可解析的记录并保留成功解析项。
- 失败：没有有效更新，或操作异常终止。

候选失败后其他解析方式成功时，相关事件可标为已恢复，保留排查轨迹。未知 JSON 的空数组不能直接证明没有投递；只有已知个人接口规则可确认空结果。

如果日志目录创建或文件写入失败，`diagnostics_saved=false`，调用方仍收到 `diagnostics_id`。这是诊断存储状态，与Excel、会话和捕获文件的写入状态分开；保存失败不会覆盖原始业务异常、重试Excel更新或改变已完成的业务结果。由于诊断目标不可写，`sync.DIAGNOSTIC_SAVE_FAILED` 无法写入同一个目标，调用方应以 `diagnostics_saved=false` 识别。可检查 `JAT_DIAGNOSTICS_DIR`、目录权限和磁盘空间。诊断文件与业务文件不构成跨文件事务。

Dashboard 不存储或展示诊断详情，也没有 `/api/diagnostics` 读取接口；同步响应只包含批次 ID 和保存状态，不包含诊断事件。其他同步与导入调用方可读取 `diagnostics_id`、`diagnostics_saved` 状态，并按上述路径从本机查看日志。不得将诊断事件内容复制到 Dashboard 响应或展示中。

Dashboard 的站点同步状态由 `assets/progress.site_status.json` 按公司 key 保存，与 Excel 中每条投递的官网进度分开。界面只显示「未接入」「可查询」「查询失败」：没有已启用的查询配置时为「未接入」；查询成功时为「可查询」；其他查询异常（包括认证头被拒绝、网络错误和解析失败）为「查询失败」。旧状态文件中的 `reauth_required` 也会显示为「查询失败」，避免把本地配置凭据问题呈现成浏览器会话提示。底层错误码、脱敏证据和 `diagnostics_id` 留在本地诊断日志，不在 Dashboard 展开。

Dashboard 的「登录并更新」通过 Chrome 扩展在当前 Chrome 配置环境打开招聘站点。该标签页由扩展自动采集 Cookie 变化和页面请求/响应，并交由 helper 尝试解析和更新；需要用户登录并进入个人投递记录页。Cookie/认证配置写入本地 `sessions.toml`，但这是 Tracker 的查询配置，不是由 Tracker 管理的浏览器会话；当前没有跨浏览器重启的持久会话托管。扩展或 helper 不可用时，Dashboard 会说明未自动采集。站点状态与最近查询时间合并展示；「可查询」且当前查询配置可用的记录可用「查状态」按记录 UUID 单条查询，全局「同步已配置站点」仍查询所有已启用配置。配置凭据失效按「查询失败」展示，可重新登录官网并触发采集更新；这不代表 Tracker 已检测到浏览器会话过期。

## 当前边界

统一机制已用于捕获、查询和同步操作，但没有重写全部公司的解析器。登录过期只由结构化业务响应明确包含“登录/会话过期、失效”或 `session expired` 时标为 `SESSION_EXPIRED`；HTTP 401、普通 `unauthorized`、无响应正文、超时、JSON/接口形状变化和扩展/helper 未连接分别保留为认证拒绝、响应缺失、请求超时、解析/接口错误或连接错误，不推断为登录过期。Dashboard 面向用户只呈现归一化状态和建议；字段路径、结构证据、异常类型及代码位置留在本地日志。错误堆栈与响应正文不会写入诊断。

站点查询异常已在单站点范围内捕获，后续站点和记录继续处理，且保存成功的记录照常写入工作簿。尚未覆盖的边界包括：同步期间工作簿单个单元格赋值若抛出异常会中止本次最终保存；部分站点业务错误码/登录失效文案仍需按官方响应逐站补充。记录身份冲突和完整列约束错误码已定义，但目前没有对应校验。插件离线摘要在下次提交时补交，不是实时上报。
