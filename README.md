# 介绍

Leo 求职助手(Job Application Tracker) 是一个本机求职管理工具，帮助你整理岗位、管理投递、跟踪招聘进度，并根据简历和 JD 提出合适的建议。

你可以先体验在线静态 Demo，也可以在 Windows 上运行完整的本地工作台。

## 在线 Demo

[打开 GitHub Pages 演示](https://phosowo.github.io/Leojob/)。页面使用虚构数据演示工作台、投递捕获和网申资料填写，不连接真实招聘网站或提交申请。构建与发布说明见[静态演示站指南](static-demo-site/README.md)。

![Leo 求职投递进度总览](assets/demo-dashboard.png)

## 完整本地工作台

投递记录、招聘进度和 JD 保存在本机 SQLite 数据库；官网进度捕获需要 Chrome/Edge 浏览器和本项目的捕获扩展。

### 安装与启动

需要 Python 3.11 或更高版本。在项目目录运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\job-application-tracker.exe start
```

打开 <http://127.0.0.1:8770>。首次启动会创建本机数据库 `assets/applications.sqlite3`。使用 `Ctrl+C` 结束服务。

### 用 Agent 安装和启动

```text
请在当前项目目录检查 Python 3.11+，创建 .venv，安装并启动 Leo 求职助手。启动后告诉我访问地址和如何停止；遇到问题时说明原因和解决办法。
```

按需启用其他功能：

- 模型服务及腾讯文档 Token：在工作台右下角「设置」中配置。
- Chrome/Edge 扩展：按[捕获扩展指南](docs/capture-extension.md)安装和使用。

### MCP

支持 Agent 查询本地岗位和投递（搜索、推荐、查看详情）

复制这段提示词：

```text
为当前项目配置 LeoJob MCP：使用 `.venv\Scripts\job-application-tracker.exe mcp --transport stdio`。若已配置则勿重复添加，完成后验证连接。
```



### 主要功能

- **岗位机会**：浏览和筛选岗位、查看 JD、收藏岗位，或关联已有投递。
- **我的投递**：维护公司、岗位、投递记录和进度时间线。
- **官网进度捕获**：在招聘网站的个人投递记录页使用浏览器扩展读取状态并同步到本地工作台。安装说明见[捕获扩展指南](docs/capture-extension.md)。
- **简历工坊**：查看岗位匹配建议，并编辑或导出简历材料。
- **网申资料**：从简历整理网申字段，供填写招聘网站表单时使用。
- **小狸助手**：查询本地投递和岗位信息；配置模型服务后可使用相关 AI 功能。

首次使用可以从「岗位机会」查看岗位并建立投递记录。要同步招聘网站的进度，请先安装扩展、登录招聘网站，再进入个人投递记录页。更多功能说明见[文档导航](docs/index.md)。


## 文档

- [文档导航](docs/index.md)：按使用场景查找操作说明和开发资料
- [快速开始](docs/user-guide.md)：安装和工作台基本操作
- [捕获扩展指南](docs/capture-extension.md)：安装和使用浏览器扩展
