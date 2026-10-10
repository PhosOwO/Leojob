# 统一执行与异常诊断

公共机制位于 `src/jat/executor/`，业务错误定义跟随业务模块。诊断收集器不负责网络重试或修改业务数据。当前接入捕获导入、官网查询和同步；简历分析尚未接入。

```python
from pathlib import Path
from jat.executor import IssueSpec, operation, record_issue, stage

TEXT_EMPTY = IssueSpec("resume.TEXT_EMPTY", "简历文本为空", "请提供简历文本")

with operation(feature="resume", name="analyze", directory=Path(".logs")) as run:
    with stage("input_validation"):
        record_issue(TEXT_EMPTY, action="暂停分析")
```

每个用户触发的顶层操作有一个批次 UUID；嵌套调用复用该批次，线程间上下文隔离。捕获导入、进度查询和Dashboard同步分别使用 `capture`、`progress`、`sync` feature 名称。每次操作落盘为一个 JSON Lines 文件：`<诊断根目录>/YYYY/MM/DD/<operation-uuid>.log`。日期按运行机器的本机日期生成。源码开发时默认根目录为项目根目录下的 `.logs/`，此目录已加入 `.gitignore`；打包运行且无法识别项目根目录时，使用操作系统用户数据目录（Windows 为 `%LOCALAPPDATA%/JobApplicationTracker/.logs`，其他系统为 `$XDG_STATE_HOME/job-application-tracker/.logs`，未设置时为 `~/.local/state/job-application-tracker/.logs`）。可通过 `JAT_DIAGNOSTICS_DIR` 配置绝对或相对路径。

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
| capture | SITE_STATUS_UPDATE_FAILED | 投递记录已更新，但Dashboard站点状态未刷新 |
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
| sync | FILE_ACCESS_DENIED | 临时同步工作簿无法保存，或数据库写入不可用 |
| sync | WRITE_FAILED | 投递数据库中的单条记录写入失败 |
| sync | SITE_STATUS_WRITE_FAILED | 投递记录已处理，但对应站点状态未写入 SQLite |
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

如果日志目录创建或文件写入失败，`diagnostics_saved=false`，调用方仍收到 `diagnostics_id`。这是诊断存储状态，与 SQLite 业务数据、会话和捕获文件的写入状态分开；保存失败不会覆盖原始业务异常、重试数据库更新或改变已完成的业务结果。由于诊断目标不可写，`sync.DIAGNOSTIC_SAVE_FAILED` 无法写入同一个目标，调用方应以 `diagnostics_saved=false` 识别。可检查 `JAT_DIAGNOSTICS_DIR`、目录权限和磁盘空间。诊断文件与业务文件不构成跨文件事务。

Dashboard 不存储或展示诊断详情，也没有 `/api/diagnostics` 读取接口；同步响应只包含批次 ID 和保存状态，不包含诊断事件。同步完成提示会附带最多三条去重后的安全错误摘要，不含诊断证据或异常原文。抓包检查页通过只读 `/api/capture-preview` 展示本地结构摘要：方法、URL 路径、HTTP 状态、JSON 顶层键、候选数组路径/条数、规则命中及字段覆盖/解析计数；不返回请求头、请求体、响应字段值或诊断事件，也不导入或保存解析结果。其他同步与导入调用方可读取 `diagnostics_id`、`diagnostics_saved` 状态，并按上述路径从本机查看日志。

Dashboard 的站点同步状态和最近查询时间与岗位投递记录一起存放在 `assets/applications.sqlite3` 的 `applications` 表。界面只显示「未接入」「可查询」「查询失败」：没有已启用的查询配置时为「未接入」；查询成功时为「可查询」；其他查询异常（包括认证拒绝、网络错误和解析失败）为「查询失败」。只有官网结构化响应明确表示登录或会话过期时，诊断分类才是 `SESSION_EXPIRED`；HTTP 401 / `AUTH_REJECTED` 不会被当作过期。旧数据库状态 `reauth_required` 在界面仍折叠显示为「查询失败」。底层错误码、脱敏证据和 `diagnostics_id` 留在本地诊断日志，不在 Dashboard 展开。

## 统一业务数据库

运行时投递与 JD 数据以启动参数 `--database` 指定的 SQLite 文件为准；默认路径是相对于启动目录的 `assets/applications.sqlite3`。Dashboard、抓包导入、进度同步和 JD 采集均读写此库；Dashboard 的 `/api/config` 和 helper 的 `/health` 返回各自实际解析后的数据库路径。扩展在上传前比对两条路径；路径不同或 helper 协议版本不兼容时会明确报错，不会提交抓包。进度查询内部仍使用临时目录中的工作簿作为现有公司适配器的转换格式，但只从数据库导出、在数据库回写；不会读写旧 `assets/progress.xlsx`。`config/captures/*-latest.json` 是供后续规则和 JD 提取使用的本地抓包输入，不是投递台账；旧站点状态 JSON 不再作为运行时来源。可用 `export-excel` 显式生成工作簿备份；SQLite 文件应随本机数据一起备份。

### 同步入口与成功条件

| 入口 | 读取 | 写入 | 结果判定 |
| --- | --- | --- | --- |
| Dashboard「同步已配置站点」`POST /api/sync` | 指定 SQLite、`sessions.toml`、已保存抓包 | 每条投递和站点状态写回同一 SQLite | `success` 表示本批数据库提交完成且无未恢复失败；`partial` 表示有失败也有成功提交；`failed` 表示没有成功提交。HTTP 500 表示数据库/操作级错误。 |
| Dashboard 行内「查状态」`POST /api/table/query` | 指定 SQLite 中的记录 UUID、会话配置、抓包 | 查询记录和所属公司的状态写回同一 SQLite | 先以 UUID 确认记录；接口失败保留旧投递进度，状态失败写为「查询失败」；数据库写入失败返回 HTTP 500。 |
| CLI 默认同步命令 | 同上 | 同一 SQLite | `UPDATED / PARTIAL / FAILED` 与批次诊断状态一致；`--dry-run` 不写业务数据库。 |
| 扩展 + helper 自动导入，或 CLI `ingest-capture` | 本次抓包、已验证解析规则、现有 SQLite 记录 | 原始抓包 JSON、会话配置，以及按公司 key + 岗位名 upsert 的 SQLite 记录 | 插件成功要求 `status=synced`、至少一条数据库记录确实写入、诊断批次没有失败。部分岗位失败会保留其它成功岗位并报告部分结果。 |
| `session-helper --no-auto-ingest` | 本次抓包 | 抓包文件和可选会话配置 | 只代表抓包/会话保存成功；明确标示数据库未更新，插件不会显示同步成功。 |
| `collect-jds` | 招聘网站数据和数据库现有岗位 | 同一 SQLite 中的 JD 字段 | 这是 JD 采集而非官网进度同步；只更新匹配岗位，不通过旧 JD JSON 文件作为台账。 |

命令行和 Dashboard 都以事务提交后实际写入的数据库行数计入成功结果。若 SQLite 最终提交失败，底层操作报错，不会因为解析或网络查询成功而显示整体成功。成功写入数据库后如果日志写入失败，只提示诊断日志未保存，不重试或回滚业务写入。

Dashboard 的「登录并更新」通过 Chrome 扩展在当前 Chrome 配置环境打开招聘站点。调用链是：插件收集请求/响应 → helper 检查协议和数据库 → 保存本机抓包 → 解析投递记录 → 单独保存会话配置 → 以公司 key + 岗位名更新 SQLite → 单独刷新 SQLite 站点状态 → 返回各阶段结果 → Dashboard 重新读取同一个 SQLite 文件。插件只在响应明确为 `synced` 且数据库写入成功、诊断结果没有失败时显示成功。解析、会话、数据库或同步状态任一失败均会显示失败/部分状态；抓包已接收不代表业务数据库已更新。`empty` 只在已验证个人接口确认无记录时保留旧记录，不清空数据库。`session-helper --no-auto-ingest` 只保存抓包和会话，不更新投递数据库，因此会提示未同步。

Cookie/认证配置写入本地 `sessions.toml`，但这是 Tracker 的查询配置，不是由 Tracker 管理的浏览器会话；当前没有跨浏览器重启的持久会话托管。helper 协议版本为 2。若扩展报告旧版 helper，请关闭仍占用 8765 端口的旧辅助进程，再从当前工作区启动 `session-helper`；旧版 `/health` 没有协议和数据库信息，插件会拒绝把它当作当前 helper。若提示数据库不一致，使用相同的 `--database` 绝对路径分别启动 Dashboard 和 helper，然后重新加载扩展。不要通过删除/替换数据库来“修复”路径差异。

## 当前边界

统一机制已用于捕获、查询和同步操作，但没有重写全部公司的解析器。登录过期只由结构化业务响应明确包含“登录/会话过期、失效”或 `session expired` 时标为 `SESSION_EXPIRED`；HTTP 401、普通 `unauthorized`、无响应正文、超时、JSON/接口形状变化和扩展/helper 未连接分别保留为认证拒绝、响应缺失、请求超时、解析/接口错误或连接错误，不推断为登录过期。Dashboard 面向用户只呈现归一化状态和建议；字段路径、结构证据、异常类型及代码位置留在本地日志。错误堆栈与响应正文不会写入诊断。

站点查询异常在单站点范围内捕获，后续站点继续处理；SQLite 回写对每条投递和站点状态使用独立保存点，单条失败不会回滚已成功的其它写入。最终 SQLite 提交失败仍会使整体请求失败，不报告成功。数据库写入完成但诊断日志无法落盘时，业务结果不重试或回滚，响应会分别标示日志未保存。

## 本次只读诊断记录（2026-10-09 至 2026-10-10）

检查了 `.logs/` 下 30 个批次和 `assets/applications.sqlite3`。数据库 `quick_check` 结果为 `ok`，当前 10 条投递记录没有重复的公司 key + 岗位名组合；本次排查没有修改或迁移数据库记录。

日志记录的是事件而非唯一公司数，阶段事件可能重复。近期主要情况：

- 配置/接口未接入：`ENDPOINT_UNCONFIGURED` 20 次，`ENDPOINT_UNAVAILABLE` 7 次。这是当前没有对应查询配置或接口不可用。
- 认证和会话：`AUTH_REJECTED` 13 次，`SESSION_MISSING` 1 次。401/普通 unauthorized 只能说明官网拒绝当前认证信息，不能据此认定登录过期。
- 网络：`CONNECTION_FAILED` 5 次，`REQUEST_TIMEOUT` 1 次。
- 捕获/解析：响应正文缺失 10 次、未找到个人投递接口 6 次、接口列表路径不匹配 8 次、没有请求 2 次、申请 ID 缺失 3 次、部分记录未解析 3 次；另有 helper 不可达 1 次。
- 程序/解析异常：11 次 `UNEXPECTED_ERROR` 中有 5 次 `NameError`，属于程序缺陷类；6 次 `ValueError` 的位置在 DJI 响应路径处理，属于接口形状/数据解析类。日志不含原始异常文本，不能确定 NameError 的具体变量，也没有证据将这些事件归为会话过期。当前同步入口已显式导入并调用 `sync_workbook`，并增加了 SQLite 逐条保存与诊断；旧批次日志不足以证明它们与历史 NameError 一一对应。DJI 列表路径失配现记录为 `ITEMS_PATH_MISMATCH`。

11 个进度同步批次都记录了查询阶段失败；其中 6 个批次还记录了其它站点/记录更新以及临时工作簿保存成功，属于“部分查询成功”。这些旧日志没有 SQLite 提交阶段事件，因此不能确认这些部分结果当时是否已写入业务数据库。另 5 个批次在 `official_sync` 外层以 `NameError` 结束，只记录到配置阶段成功。当前数据库有 5 条 `query_failed`、1 条历史 `reauth_required`、3 条 `not_integrated` 和 1 条 `queryable` 记录；这些是当前状态快照，不能仅凭状态倒推旧批次的写库结果。需要补齐时可从 Dashboard 对应站点重新同步；成功查询会按记录 UUID 回写，查询失败保留原进度。

恢复时先按日志里的 `diagnostics_id` 找到 `.logs/YYYY/MM/DD/<id>.log`，然后按错误类别处理：缺少配置时配置查询接口；认证拒绝时检查官网响应与本地会话配置；网络失败时确认网络后重试；正文/字段问题时进入个人投递页重新捕获并核对接口解析规则。数据库写入失败先检查路径、权限、磁盘空间和数据库锁；成功记录会保留，可重新触发同步/导入来补齐，按公司 key + 岗位名更新已有记录。不要删除数据库、抓包或日志来清理失败状态。
