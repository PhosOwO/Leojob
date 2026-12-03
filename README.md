# 校招进度

**校招进度（Job Application Tracker）**是一个本机优先的求职管理工具，帮助你整理岗位、管理投递、跟踪招聘进度，并根据简历和 JD 准备求职材料。

你可以先体验在线静态 Demo，也可以在 Windows 上运行完整的本地工作台。

## 在线 Demo

[打开 GitHub Pages 演示](https://phosowo.github.io/job-application-tracker/)。页面使用虚构数据演示工作台、投递捕获和网申资料填写，不连接真实招聘网站或提交申请。构建与发布说明见[静态演示站指南](static-demo-site/README.md)。

## 完整本地工作台

完整版本适用于 Windows。投递记录、招聘进度和 JD 保存在本机 SQLite 数据库；官网进度捕获需要 Chrome/Edge 浏览器和本项目的捕获扩展。

### 安装与启动

需要 Python 3.11 或更高版本。在项目目录运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\job-application-tracker.exe start
```

打开 <http://127.0.0.1:8770>。首次启动会创建本机数据库 `assets/applications.sqlite3`。结束工作台时，在启动窗口按 `Ctrl+C`。

### 主要功能

- **岗位机会**：浏览和筛选岗位、查看 JD、收藏岗位，或关联已有投递。
- **我的投递**：维护公司、岗位、投递记录和进度时间线。
- **官网进度捕获**：在招聘网站的个人投递记录页使用浏览器扩展读取状态并同步到本地工作台。安装说明见[捕获扩展指南](docs/capture-extension.md)。
- **简历工坊**：查看岗位匹配建议，并编辑或导出简历材料。
- **网申资料**：从简历整理网申字段，供填写招聘网站表单时使用。
- **小狸助手**：查询本地投递和岗位信息；配置模型服务后可使用相关 AI 功能。

首次使用可以从「岗位机会」查看岗位并建立投递记录。要同步招聘网站的进度，请先安装扩展、登录招聘网站，再进入个人投递记录页。完整操作说明见[用户指南](docs/user-guide.md)。

## 数据与外部服务

投递数据库和工作台配置保存在本机。使用模型服务或腾讯文档同步时，需要你自行配置对应服务；相关内容会发送到你选择的服务。使用前请阅读[用户指南中的隐私说明](docs/user-guide.md#local-data-and-privacy)。不要提交 `config/` 中的密钥、个人捕获数据或本机数据库。

## 文档

- [用户指南](docs/user-guide.md)：安装、主要功能、配置和隐私说明
- [静态演示站指南](static-demo-site/README.md)：Demo 的构建、本地预览和发布
- [捕获扩展指南](docs/capture-extension.md)：安装和使用浏览器扩展
- [演示内容规划](docs/demo-content-v1.md)：静态 Demo 使用的虚构内容与数据关联
