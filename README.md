# 校招进度

本机求职管理工具：记录投递、跟踪进度、收藏岗位和分析简历。数据保存在本机 SQLite。

## 安装

需要 Windows、Python 3.11+。在项目目录运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

## Agent 一键安装

> 请帮我完成首次安装：配置项目运行环境、在 Chrome/Edge 安装本项目的捕获扩展，并启动工作台。遇到需要我操作浏览器的步骤时，告诉我怎么做。

## 启动

```powershell
.\.venv\Scripts\job-application-tracker.exe start
```

打开 <http://127.0.0.1:8770>。首次启动会创建本地数据库 `assets/applications.sqlite3`。

## 第一次使用

先从「行业机会」选择岗位并前往官网投递。要查看官网进度，请安装[Chrome 捕获扩展](docs/capture-extension.md)，登录招聘网站并进入个人投递记录页；捕获成功后，进度会显示在工作台中。

## API 配置

在工作台右下角打开「设置」，配置后点击「测试连接」和「保存」。

本地 Agent 使用项目 Python 环境中的 PydanticAI，不需要为 Agent 安装 Node.js。Agent 运行说明与隐私边界见[用户指南](docs/user-guide.md#本地-agent)。

- **模型服务：** 填写兼容 OpenAI Chat Completions API 的服务地址、模型名称和 API Key。配置保存在本机 `config/llm.toml`。
- **腾讯文档：** 从[授权页](https://docs.qq.com/open/auth/mcp.html)获取 Token 并填写。配置保存在本机 `config/job_catalog.toml`。

## 其他功能

- 官网进度查询需要 Chrome 和[捕获扩展](docs/capture-extension.md)。
- 体验虚构数据：

```powershell
.\.venv\Scripts\python.exe -m jat.cli dashboard --demo
```

更多说明见[用户指南](docs/user-guide.md)。
