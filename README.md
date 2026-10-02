# 校招投递进度面板

一个本地小工具，用来查看和更新校招官网里的投递进度。

默认使用 `progress.xlsx` 保存数据；推荐通过本地 dashboard 查看和同步。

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
.\.venv\Scripts\job-excel-sync.exe dashboard
```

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

如果要启用行业机会面板，启动时传入机会表：

```powershell
.\.venv\Scripts\job-excel-sync.exe dashboard --opportunities-excel "D:\桌面\27秋招信息整理.xlsx"
```

行业面板只负责浏览机会和打开投递链接。投递后的进度仍需要通过浏览器插件捕获。

如果默认数据文件 `progress.xlsx` 不存在，第一次同步会自动创建：

```text
公司 | 岗位 | 官网进度 | 上次同步 | 同步状态
```

## 捕获官网进度

启动 helper：

```powershell
.\.venv\Scripts\job-excel-sync.exe session-helper
```

然后安装 Chrome 插件：

```text
extensions/job-excel-session-exporter
```

插件使用流程：

1. 打开招聘官网并登录。
2. 进入能看到投递进度的页面。
3. 在插件里填入 helper token。
4. 点击「开始捕获」。
5. 刷新页面或重新进入投递进度页。
6. 页面显示进度后，点击「停止并保存」。

保存后会更新：

```text
config/sessions.toml
config/captures/<company>-latest.json
```

## 命令行

不用页面也可以直接同步默认数据文件：

```powershell
.\.venv\Scripts\job-excel-sync.exe
```

试运行：

```powershell
.\.venv\Scripts\job-excel-sync.exe --dry-run
```

指定工作表：

```powershell
.\.venv\Scripts\job-excel-sync.exe --sheet "我的offer1"
```

分析最近一次抓包：

```powershell
.\.venv\Scripts\job-excel-sync.exe inspect-capture --company jd
```

补全已投递岗位的官网 JD：

```powershell
.\.venv\Scripts\job-excel-sync.exe collect-jds
```

该命令会生成：

```text
config/jd_matches.json
config/jd_matches.md
```

dashboard 默认读取 `config/jd_matches.json`，并在投递行展开后展示职责、要求、候选岗位和官网链接。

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

也可以使用环境变量临时覆盖配置文件：`JOB_EXCEL_LLM_API_KEY`、`JOB_EXCEL_LLM_BASE_URL`、`JOB_EXCEL_LLM_MODEL`、`JOB_EXCEL_LLM_TIMEOUT_SECONDS`。

使用流程：

1. 先运行 `collect-jds`，确保已有 `config/jd_matches.json`。
2. 启动 dashboard，打开「简历分析」tab。
3. 点击「刷新分类」，系统会从已有 JD 归纳岗位类型，并写入 `config/jd_categories.json`。
4. 选择一个岗位类型，粘贴当前母版简历。
5. 点击「生成建议」，查看推荐投递 / 建议修改、建议简历版本、应突出经历和局部改写建议。

简历原文默认不保存，只用于本次请求和页面展示。刷新页面或点击「清除」后，页面内输入和分析结果会被清空。

## 当前支持

- 腾讯、快手、网易：优先走已捕获的官网 API。
- 京东、大疆：使用插件保存的最近一次查询结果。

官网进度变化后，验证码查询类网站通常需要重新打开官网查询一次，再用插件保存。

## 本地文件

这些文件包含个人信息，不要提交：

```text
progress.xlsx
config/sessions.toml
config/captures/*.json
config/llm.toml
config/jd_matches.json
config/jd_matches.md
config/jd_categories.json
```

## 边界

- 不自动登录。
- 不绕过验证码。
- 不做完整求职系统。
- 只写官网原始进度，不做统一状态映射。
