# User Guide

## Requirements

- Windows PowerShell and Python.
- Chrome is needed only for website progress capture.
- Optional features may require a Tencent Docs token or an OpenAI-compatible model service.

## Install and Start

在项目目录运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

如需官网进度捕获，且项目包含会话模板，再复制配置：

```powershell
Copy-Item config\sessions.example.toml config\sessions.toml
```

启动面板和本地助手：

```powershell
.\.venv\Scripts\job-application-tracker.exe start
```

打开 <http://127.0.0.1:8770>。首次启动会创建 `assets/applications.sqlite3`。保持窗口运行；结束时按 `Ctrl+C`。

## Track Applications

- 在面板投递表中添加或编辑公司和岗位。
- 点击岗位旁的「JD」查看已有职位描述；也可手动粘贴 JD 并保存。
- 投递信息和 JD 保存在本机数据库，可稍后补充。

## Update Website Progress

- 点击公司行的「登录并更新」，登录招聘网站并进入个人投递记录页。
- 已配置查询规则的公司可使用「查状态」，也可批量同步已配置站点。
- 安装和手动捕获步骤见 [Chrome Capture Extension](capture-extension.md)。

## Browse Job Opportunities

- 打开「行业机会」，同步岗位表后按行业、关键词和状态筛选。
- 可收藏、标记不投，或关联到已有投递。
- 在[腾讯文档 MCP 授权页](https://docs.qq.com/open/auth/mcp.html)获取个人 Token，然后在工作台右下角「设置」的「腾讯文档」中粘贴；先点「测试连接」，通过后点「保存」。
- Token 保存在 `config/job_catalog.toml`。若配置了 `TENCENT_DOCS_TOKEN` 环境变量，则优先使用环境变量中的值。
- 「去官网投递并确认」会先保存本地跟踪意图，再打开官网。只有数据库出现匹配投递才显示「已记录」。

## Review a Resume

- 在「简历分析」上传 `.md`、`.txt`、`.doc` 或 `.docx` 文件，选择岗位分类并运行分析。
- 检查建议后再应用；需要时可撤销。
- 使用「导出」菜单保存为 `.md`、`.doc`、`.docx` 或 `.pdf`。
- 简历原文和编辑内容只保留在页面内存中，刷新页面会清除。
- 使用兼容 OpenAI Chat Completions API 的模型服务时，在工作台右下角「设置」的「模型服务」中填写服务地址、模型名称和 API Key；先点「测试连接」，通过后点「保存」。配置保存在本机 `config/llm.toml`。也可设置 `JOB_APPLICATION_LLM_BASE_URL`、`JOB_APPLICATION_LLM_MODEL`、`JOB_APPLICATION_LLM_API_KEY`、`JOB_APPLICATION_LLM_TIMEOUT_SECONDS` 环境变量，对应环境变量优先于文件配置。简历、对应 JD 和评审规则仅在点击分析时发送给模型服务。

## Local Data and Privacy

- `assets/applications.sqlite3`：投递记录、进度和 JD；建议定期备份。
- `config/`：岗位机会快照、本机标记及可选配置。
- `config/llm.toml` 和 `config/job_catalog.toml`：模型与腾讯文档配置，只保存在本机。
- `config/captures/` 和 `config/sessions.toml` 可能含敏感信息，只留在本机，不要提交或分享。
- `.logs/`：本机诊断日志，不记录简历、JD 正文或 API 密钥。

## Troubleshooting

| 情况 | 处理方法 |
| --- | --- |
| 面板打不开 | 确认启动窗口仍在运行，再打开 `http://127.0.0.1:8770`。 |
| 本地助手不可用 | 确认启动窗口仍在运行；面板与助手须使用同一数据库。 |
| 官网进度未更新 | 登录后进入个人投递记录页；仍无结果时重新执行「登录并更新」。 |
| 岗位表无法同步 | 在右下角「设置」中测试腾讯文档连接；若设置了 `TENCENT_DOCS_TOKEN`，请检查该环境变量，因为它优先于本地配置。 |
| 简历分析失败 | 检查右上角「设置」中的模型服务地址、模型和密钥。 |
| 诊断或数据库问题 | 查看 [Diagnostics](diagnostics.md) 和 [Data and Sync](data-and-sync.md)。 |
