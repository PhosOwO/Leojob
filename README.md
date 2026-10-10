# Job Application Tracker

一个本地求职面板：管理岗位机会、投递进度、官网状态、JD 和简历方向。

`assets/applications.sqlite3` 是投递记录和 JD 的唯一数据源。旧进度表、JD 匹配结果和站点状态已迁入数据库；Excel 仅用于显式导出。

## 目录结构

```text
.
├── assets/                         # 本地数据文件，例如投递进度和机会表
├── config/                         # 本地配置、抓包结果和 JD 匹配结果
├── extensions/
│   └── job-application-tracker-capture/
│       ├── data/                   # 插件使用的公司目录数据
│       └── lib/                    # 插件公共脚本
├── src/
│   └── jat/
│       ├── capture/                # 官网进度抓包
│       ├── company/                # 公司识别与目录
│       ├── core/                   # 核心配置和数据模型
│       ├── dashboard/              # 本地 dashboard 页面
│       ├── jd/                     # JD 采集、匹配、分类和渲染
│       ├── progress/               # 各公司官网进度同步适配器
│       ├── resume/                 # 简历解析和方向建议
│       ├── sync/                   # 官网进度同步
│       ├── storage.py              # SQLite 统一数据存储
│       └── cli.py                  # 命令行入口
├── tests/                          # 自动化测试
├── pyproject.toml                  # Python 包配置
└── README.md
```

## 快速开始

安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

创建本地配置：

```powershell
Copy-Item config\sessions.example.toml config\sessions.toml
```

启动本地页面：

```powershell
.\.venv\Scripts\job-application-tracker.exe dashboard
```

行业机会面板默认读取 `assets/27秋招信息整理.xlsx`。如果机会表放在其他位置，可以用 `--opportunities-excel` 指定。

打开：

```text
http://127.0.0.1:8770
```


页面目前支持：

- 显示当前投递表
- 在「行业机会」tab 按行业浏览校招机会和投递链接
- 在「简历分析」tab 基于已有 JD 分类生成方向简历建议
- 点击「同步」
- 点击投递行左侧的「JD」展开对应官网 JD

行业面板只负责浏览机会和打开投递链接。Dashboard 的「同步」只使用当前站点已启用并配置的官网查询接口；没有可用查询配置时会显示「未接入」。浏览器插件可用于官网进度捕获和导入，不是 Dashboard 查询的必需条件。

Dashboard 从统一数据库读取和更新记录，默认展示：

```text
公司 | 岗位 | 官网进度 | 上次查询 | 同步状态
```

Dashboard 将原有「上次同步」列显示为「上次查询」。「同步状态」和最近查询时间与岗位投递记录一同保存在数据库中。当前投递表展示公司、岗位、官网进度和站点状态；没有城市或投递日期时不会补造这些字段。公司名称可直接编辑。

页面把「同步状态」和「上次查询」合并显示，最近查询时间作为状态下的辅助信息。行内每次只显示一个主要操作：「可查询」且查询配置可用时显示「查状态」，按记录 UUID 单条查询；其他状态显示「登录并更新」。登录操作会在运行 Tracker 的 Chrome 中打开官网，扩展采集请求/响应后交给 helper。helper 依次保存抓包、解析投递、保存会话配置、写入 SQLite 并刷新同步状态；只有数据库写入成功时插件才报告同步成功。插件会核对 helper 协议版本及 Dashboard/helper 实际数据库路径，旧 helper 或路径不一致时会明确提示。请在官网完成登录并进入个人投递记录页。Tracker 不内嵌浏览器；网站登录状态由当前 Chrome 配置环境管理，扩展不提供跨浏览器重启的持久会话托管。

顶部「同步已配置站点」查询所有已启用的主动查询接口。同步状态为「可查询」且当前仍有可用查询配置时，行内提供「查状态」，只查询并更新对应投递记录；其他情况显示「登录并更新」。「常驻登录」暂不展示，因为 Tracker 尚未管理跨重启持久浏览器会话。配置的 Cookie/认证头被拒绝时，现有状态会显示「查询失败」；可在官网重新登录并通过「登录并更新」重新捕获配置，或查看本地诊断日志。这不表示 Tracker 判断浏览器登录已失效。

## 捕获官网进度

启动 helper：

```powershell
.\.venv\Scripts\job-application-tracker.exe session-helper
```

helper 默认会在插件保存抓包后自动尝试解析投递记录并写入数据库。如果只想保存抓包和 session，不自动导入记录：

```powershell
.\.venv\Scripts\job-application-tracker.exe session-helper --no-auto-ingest
```

未知招聘网站会先走本地通用解析；如果无法解析且已配置 `config/llm.toml`，helper 会把本地粗筛后的少量候选交给大模型识别个人投递接口。识别结果通过本地验证后，写入投递进度规则库：

```text
src/jat/capture/rules.builtin.json
```

后续同一网站会优先使用内置规则，不需要再次调用模型。规则库只维护这一份。

捕获导入顺序是：已验证 builtin 规则 -> 当前通用解析 -> 从个人投递候选接口发现并验证规则 -> 验证通过后保存为 builtin。每一步的命中、字段路径、候选数量、解析/跳过数量和状态映射摘要会进入本机诊断日志；后续回退成功会将前序失败标为已恢复。候选冲突会保留证据并停止写入。有效空结果只由已验证 builtin 个人投递接口的空列表确认。builtin 规则只解析本次扩展捕获的数据，不会在没有抓包输入时独立查询招聘网站。

然后安装 Chrome 插件：

```text
extensions/job-application-tracker-capture
```

推荐流程：在 Dashboard 对应行点击「登录并更新」，使用当前 Chrome 配置环境登录，然后进入个人投递记录页。扩展会在该标签页自动采集 Cookie 变化和页面请求/响应，helper 自动尝试解析和更新。扩展 popup 中的手动「开始捕获 / 停止并保存」保留为自动采集未覆盖到站点请求时的排查入口；日常操作不需要单独抓包。

保存后会更新：

```text
config/sessions.toml
config/captures/<company>-latest.json
assets/applications.sqlite3
```

项目内置公共公司目录：

```text
src/jat/company/catalog.json
```

这份目录维护公司域名、招聘系统 provider、个人进度 adapter 和 JD collector。插件使用生成后的同源目录：

```text
extensions/job-application-tracker-capture/data/catalog.generated.json
```

已维护的网址会由插件带上公司标识；目录里没有的新网址会使用当前 host 生成本地公司标识。插件只负责采集和上传，保存后的解析、写表和诊断都由本地 helper 处理。

插件显示简短结果，详细原因写入本机诊断日志（开发环境 `.logs/`，打包环境为用户数据目录）。未捕获请求、响应正文缺失、登录页/非 JSON、JSON 错误、接口未识别、字段路径失效、部分记录、规则发现、会话导入和数据库写入失败分别提供修复建议。失败或无法识别时保留已有记录。

原始抓包保存在本机 `config/captures/` 供复查，可能含 Cookie 等会话信息，不要提交或分享。会话凭据只保存在本机 `config/sessions.toml`；示例使用 `TODO` 占位值。诊断日志和普通 UI 不展示 Cookie、Authorization、CSRF token、密码或验证码。扩展无法连接 helper 时捕获/导入链路不可用，builtin 规则不能替代抓包查询。

本地 helper 默认绑定 `127.0.0.1`，仅接受回环地址连接；写入请求由 helper 随机令牌校验。浏览器 Origin 只处理 CORS，不再作为调用身份条件。不要将 helper 暴露到公网。

登录捕获在规则解析、会话配置导入和数据库写入都成功后，会把该公司的 Dashboard 站点状态刷新为「可查询」。

如果自动流程未找到可解析的投递接口，可用 popup 手动开始捕获，再从其他页面进入个人投递记录页并停止保存，以便排查本次请求响应。

## 命令行

不用页面也可以直接同步默认数据文件：

```powershell
.\.venv\Scripts\job-application-tracker.exe
```

试运行：

```powershell
.\.venv\Scripts\job-application-tracker.exe --dry-run
```

指定工作表：

```powershell
.\.venv\Scripts\job-application-tracker.exe --sheet "我的offer1"
```

分析最近一次抓包：

```powershell
.\.venv\Scripts\job-application-tracker.exe inspect-capture --company jd
```

对已保存抓包重新执行解析和写表：

```powershell
.\.venv\Scripts\job-application-tracker.exe ingest-capture --company pddglobalhr
```

如果要指定大模型配置：

```powershell
.\.venv\Scripts\job-application-tracker.exe ingest-capture --company pddglobalhr --llm-config config\llm.toml
```

补全已投递岗位的官网 JD：

```powershell
.\.venv\Scripts\job-application-tracker.exe collect-jds
```

该命令会将 JD 结果写入数据库，并生成 Markdown 摘要：

```text
assets/applications.sqlite3
config/jd/jd_matches.md
```

每条记录的 `jd_source` 只存储、不展示：`0` 表示手动录入，`1` 表示抓包解析，`3` 表示招聘接口获取；没有 JD 正文时为空。Dashboard 从数据库读取 JD 并在投递行展开后展示职责、要求、候选岗位和官网链接。可显式导出 Excel：

```powershell
.\.venv\Scripts\job-application-tracker.exe export-excel --output assets\applications-export.xlsx
```

## 简历分析

简历分析不是为每个 JD 生成一份新简历，而是先根据已有 JD 归纳岗位类型，再针对某一类 JD 生成方向简历建议。

先创建本地大模型配置：

```powershell
Copy-Item config\llm.example.toml config\llm.toml
```

然后编辑 `config/llm.toml`：

```toml
base_url = "https://api.openai.com/v1"
api_key = "..."
model = "gpt-4.1-mini"
timeout_seconds = 60
```

也可以使用环境变量临时覆盖配置文件：`JOB_APPLICATION_LLM_API_KEY`、`JOB_APPLICATION_LLM_BASE_URL`、`JOB_APPLICATION_LLM_MODEL`、`JOB_APPLICATION_LLM_TIMEOUT_SECONDS`。

使用流程：

1. 先运行 `collect-jds`，将 JD 数据采集并保存到统一数据库。
2. 启动 dashboard，打开「简历分析」tab。
3. 点击「刷新分类」，系统会从已有 JD 归纳岗位类型，并写入 `config/jd/jd_categories.json`。
4. 选择一个岗位类型，粘贴当前母版简历。
5. 点击「生成建议」，查看推荐投递 / 建议修改、建议简历版本、应突出经历和局部改写建议。

简历原文默认不保存，只用于本次请求和页面展示。分析结果只保存在当前页面内存中，不写入浏览器 localStorage；刷新页面或点击「重置」后，页面内输入和分析结果会被清空。

## 当前支持

- 腾讯、快手、网易：优先走已捕获的官网 API。
- 京东、大疆：使用插件保存的最近一次查询结果。

官网进度变化后，验证码查询类网站通常需要重新打开官网查询一次，再用插件保存。
