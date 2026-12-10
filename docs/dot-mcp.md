# ChatGPT、Grok 等 Agent 接入 LeoJob MCP

LeoJob 使用标准 MCP，并提供两种传输方式。当前工具为 `jobs_search`、`jobs_recommend`、`job_detail`、`applications_search`，均为只读；不读取简历资料，也不修改/提交投递。

## 本机 Agent：stdio（推荐）

ChatGPT 桌面端/Codex 主机和 Grok Build 支持通过命令启动本机 stdio MCP 服务。先在项目根目录安装依赖：

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
```

配置 MCP 命令：

```text
命令：<项目目录>\.venv\Scripts\job-application-tracker.exe
参数：mcp --transport stdio
```

也可以用 Codex CLI 注册：

```powershell
codex mcp add leojob -- <项目目录>\.venv\Scripts\job-application-tracker.exe mcp --transport stdio
```

ChatGPT 桌面端可在 Settings → MCP servers 添加 STDIO 服务；Grok Build 可按其 MCP 配置说明添加 command server。桌面端启动子进程后不需要另开服务终端。stdio 的 stdout 专用于 MCP 协议，LeoJob 不会往该通道打印启动提示。

## HTTP：本机客户端或远程客户端

启动 Streamable HTTP 服务：

```powershell
.\.venv\Scripts\job-application-tracker.exe mcp --transport streamable-http
```

默认地址为 `http://127.0.0.1:8766/mcp`。Ctrl+C 停止。可通过 `--port`、`--database`、`--catalog` 和 `--marks` 调整监听端口或数据路径。服务默认只监听本机地址。

本机 Agent 可连接本地 HTTP 地址。云端 Agent 无法直接访问你的 `127.0.0.1`：ChatGPT 云端自定义连接需要可访问的 HTTPS MCP 地址或受支持的 Secure MCP Tunnel；Grok Build 云端/API 的 Remote MCP 需要远程 Streamable HTTP 或 SSE 地址。不要把服务直接改为监听 `0.0.0.0` 来绕过网络隔离。

## 数据与后续扩展

岗位结果复用 LeoJob 已有的只读适配器、字段白名单和隐私检查。MCP 暂不提供读取简历资料、创建求职材料、保存状态、上传简历或提交网申的工具。后续扩展这些写入能力时，仍遵循“已有 LeoJob 资料则复用；缺失或不明确时询问确认”，并让关键投递提交经过用户确认。
