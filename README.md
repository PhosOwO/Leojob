# 校招进度

一个在本机运行的求职管理工具：记录投递、跟踪进度、收藏岗位，并按目标岗位分析简历。投递记录保存在本机 SQLite 数据库中。

## 安装

需要 Windows 和 Python 3.11 或更新版本。在项目目录打开 PowerShell，运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

## 开始使用

```powershell
.\.venv\Scripts\job-application-tracker.exe start
```

打开 <http://127.0.0.1:8770>。首次启动会创建 `assets/applications.sqlite3`。在工作台中添加公司和岗位，之后可以记录投递进展、筛选或收藏岗位。

保持终端窗口运行即可使用；投递记录和岗位描述保存在本机，建议定期备份 `assets/applications.sqlite3`。

## 其他功能

- **简历分析：** 在 `config/llm.toml` 配置模型服务后，在工作台的「简历分析」中选择岗位并开始分析。修改建议可以逐条应用或撤销。简历内容会发送到所配置的模型服务。
- **官网进度查询：** 使用 Chrome 和项目提供的捕获扩展。具体步骤见[扩展指南](docs/capture-extension.md)。
- **岗位机会同步：** 配置 `TENCENT_DOCS_TOKEN` 后，可同步岗位表并筛选机会。

详细说明见[用户指南](docs/user-guide.md)。想先体验虚构数据，可运行：

```powershell
.\.venv\Scripts\python.exe -m jat.cli dashboard --demo
```
