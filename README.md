# Job Application Tracker

一个本地求职面板：管理岗位机会、投递进度、官网状态、JD 和简历方向。

默认使用 `assets/progress.xlsx` 保存投递进度；推荐通过本地 dashboard 查看和同步。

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
│       ├── sync/                   # Excel 同步逻辑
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

如果默认数据文件 `assets/progress.xlsx` 不存在，第一次同步会自动创建进度表；Dashboard 默认展示：

```text
公司 | 岗位 | 官网进度 | 上次查询 | 同步状态
```

Dashboard 将原有「上次同步」列显示为「上次查询」。「同步状态」和最近查询时间按招聘站点共享，保存在 Excel 旁的 `assets/progress.site_status.json`；投递行只保存各自的官网进度。界面状态统一为「未接入」「可查询」「需重新登录」「查询失败」。

## 捕获官网进度

启动 helper：

```powershell
.\.venv\Scripts\job-application-tracker.exe session-helper
```

helper 默认会在插件保存抓包后自动尝试解析最近一次投递记录，并写入 `assets/progress.xlsx`。如果只想保存抓包和 session，不自动写 Excel：

```powershell
.\.venv\Scripts\job-application-tracker.exe session-helper --no-auto-ingest
```

未知招聘网站会先走本地通用解析；如果无法解析且已配置 `config/llm.toml`，helper 会把本地粗筛后的少量候选交给大模型识别个人投递接口。识别结果通过本地验证后，写入投递进度规则库：

```text
src/jat/capture/rules.builtin.json
```

后续同一网站会优先使用内置规则，不需要再次调用模型。规则库只维护这一份。

捕获导入的解析顺序是：内置规则 -> 通用解析 -> LLM 识别并写入内置规则。内置规则用于解析已捕获的数据，不代表站点已配置主动查询接口。

然后安装 Chrome 插件：

```text
extensions/job-application-tracker-capture
```

插件使用流程：

1. 打开招聘官网并登录。
2. 先停留在首页、职位页或个人中心入口。
3. 在插件里填入 helper token。
4. 点击「开始捕获」。
5. 从当前页面进入投递进度页。
6. 页面显示进度后，点击「停止并保存」。

保存后会更新：

```text
config/sessions.toml
config/captures/<company>-latest.json
assets/progress.xlsx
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

插件提示会保持简短：成功时显示「解析成功」或「保存成功」；失败时显示「解析失败，请重试」「解析失败，请检查配置」或「保存失败，请确认本地助手已启动后重试」。

如果是保存失败，本次记录会保留在 popup 里；启动 helper 后点击「重新保存」即可。如果是解析失败，请重新开始捕获并从其他页面进入投递进度页。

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

该命令会生成：

```text
config/jd/jd_matches.json
config/jd/jd_matches.md
```

dashboard 默认读取 `config/jd/jd_matches.json`，并在投递行展开后展示职责、要求、候选岗位和官网链接。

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

1. 先运行 `collect-jds`，确保已有 `config/jd/jd_matches.json`。
2. 启动 dashboard，打开「简历分析」tab。
3. 点击「刷新分类」，系统会从已有 JD 归纳岗位类型，并写入 `config/jd/jd_categories.json`。
4. 选择一个岗位类型，粘贴当前母版简历。
5. 点击「生成建议」，查看推荐投递 / 建议修改、建议简历版本、应突出经历和局部改写建议。

简历原文默认不保存，只用于本次请求和页面展示。分析结果只保存在当前页面内存中，不写入浏览器 localStorage；刷新页面或点击「重置」后，页面内输入和分析结果会被清空。

## 当前支持

- 腾讯、快手、网易：优先走已捕获的官网 API。
- 京东、大疆：使用插件保存的最近一次查询结果。

官网进度变化后，验证码查询类网站通常需要重新打开官网查询一次，再用插件保存。
