# Job Application Tracker

把求职过程放在一个本地面板里：记录投递、查看官网进度、收集岗位 JD，并按目标岗位提升简历。数据默认保存在本机 SQLite 数据库中。

> **第一次使用？** 从下面的「快速启动」开始。

## 快速启动

在 Windows PowerShell 中打开项目目录，依次运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item config\sessions.example.toml config\sessions.toml
```

启动面板和 Chrome 扩展所需的本地 helper：

```powershell
.\.venv\Scripts\job-application-tracker.exe start
```

浏览器打开 <http://127.0.0.1:8770>。面板、helper 和数据库都在本机运行；第一次启动会创建 `assets/applications.sqlite3`。保持启动窗口打开即可使用，结束时按 `Ctrl+C`。

如果项目根目录没有 `config/sessions.example.toml`，先跳过复制配置这一步；空配置不影响打开面板、查看和维护投递记录。

## 日常使用

### 记录一次投递

在 Dashboard 的投递表中添加或编辑公司、岗位。点击岗位左侧的 **JD** 可展开已有职位描述；没有匹配结果时，点击 **手动上传 JD** 并粘贴官网岗位信息或 JD 原文，Tracker 会用已配置的大模型结合当前公司和岗位识别并解析内容，然后按 JD 卡片样式展示并保存到本地。信息不完整时可以先保存，之后再补充。所有投递记录和 JD 都写入同一个本地数据库。

### 更新官网进度

对目标公司点击 **登录并更新**，在打开的 Chrome 页面登录并进入个人投递记录页。Tracker 会先尝试项目内置规则；没有可用规则时，再从本次请求和响应中寻找具有个人记录身份、岗位和状态证据的数据。职位搜索、推荐和招聘列表会被排除。捕获数据由本地 helper 处理，Dashboard 和 helper 必须使用同一个数据库；扩展会自动检查这一点。

已经有可用查询配置的公司可点击 **查状态**；也可以用顶部的 **同步已配置站点** 批量查询。官网要求重新登录时，再用「登录并更新」刷新本机配置。

### 更新岗位机会

打开 **行业机会**，点击 **同步岗位表** 获取共享岗位清单，再按行业、关键词和状态筛选。可收藏、标记不投或关联到已有投递。首次同步需要配置 `TENCENT_DOCS_TOKEN`；按[腾讯文档 MCP 指引](https://developer.cloud.tencent.com.cn/mcp/server/11803)申请令牌，并在 Windows 用户环境变量中设置。岗位表只读，令牌由本地服务读取，不会发送到浏览器或扩展。

点击 **去官网投递并确认** 会先在本地数据库保存该岗位的跟踪意图，再通过 Chrome 扩展打开官网并后台捕获个人投递接口。登录、跳转和刷新期间保持标签页打开；进入个人投递记录页后，Tracker 会验证并尝试写入记录。只有数据库中出现与公司及岗位匹配的记录才显示 **已记录**。通用解析成功写入后，Tracker 会用同一捕获样本回放一条严格限定接口路径和 JSON 字段路径的声明式规则。规则只保存在当前本机 SQLite 数据库，不修改共享 builtin 文件，也不包含 Cookie 或响应字段值；证据不足或回放失败时，本次记录仍保留。官网暂时返回已验证接口的空记录时显示 **待确认**，保留原有投递历史；扩展或写库失败时显示 **需要处理**，可重试或在个人记录页使用扩展弹窗手动捕获。

### 用已有 JD 评审简历

先收集 JD（见下方「可选：采集 JD 和简历分析」），再进入 **简历分析**。可上传 `.md`、`.txt`、`.json`（JSON Resume 标准）、`.doc` 或 `.docx` 简历，选择岗位分类并运行分析；逐条检查建议后再应用，必要时可撤销。完成后通过统一的 **导出** 菜单下载 `.md`、`.json`、`.doc`、`.docx` 或 `.pdf`；从 Word 导入时会在原排版中应用改写后再导出，JSON Resume 格式可导入 Reactive Resume 等标准工具。简历原文和当前编辑只保留在页面内存，刷新页面会清空。

**本地体检** 不调用大模型、不需要配置 `config/llm.toml`，点击后即时完成：联系方式、时间段、段落结构给出 0–100 的体检分（阻断性问题会限制总分封顶，文风建议只提示不扣分），并在已选岗位分类下统计 JD 关键词覆盖——哪些 JD 术语简历已覆盖、哪些缺失、哪些出现频率远高于 JD 本身。体检与评审共享同一份本地统计：分析时模型会拿到这份已验证的关键词事实作为依据。关键词覆盖数与体检分分开统计，覆盖不代表匹配度。

## 安装 Chrome 扩展

官网进度捕获需要 Chrome 扩展和本地 helper；只用投递表、岗位机会和简历分析时可以跳过。

1. 在一个 PowerShell 窗口同时启动面板和 helper：

   ```powershell
   .\.venv\Scripts\job-application-tracker.exe start
   ```

2. 在 Chrome 打开 `chrome://extensions/`，启用 **开发者模式**，选择 **加载已解压的扩展程序**，选中项目中的 `extensions/job-application-tracker-capture` 文件夹。

3. 回到 Dashboard，对公司点击 **登录并更新**。登录后进入官网的个人投递记录页，等待同步提示。

日常流程会自动捕获，不需要打开扩展弹窗。更完整的安装细节和手动捕获方式见[扩展使用说明](extensions/job-application-tracker-capture/README.md)。抓包和会话文件可能包含登录凭据，只保留在本机，不要提交或分享。

## 可选：采集 JD 和简历分析

要从官网补全已投岗位的 JD，在 PowerShell 中运行：

```powershell
.\.venv\Scripts\job-application-tracker.exe collect-jds
```

要使用简历分析，需要配置一个兼容 OpenAI API 的模型服务（本地体检、简历导入导出和 JD 关键词覆盖统计不需要模型服务）：

```powershell
New-Item config\llm.toml -ItemType File
```

在 `config/llm.toml` 中填写 `base_url`、`api_key`、`model` 和 `timeout_seconds`，然后重启 Dashboard，在「简历分析」中点击 **刷新分类**。只有点击分析时，当前简历、该分类的 JD、本地关键词统计和评审规则才会发送给配置的模型服务。不要提交 `config/llm.toml`。

## 数据和隐私

- 投递记录、官网进度和 JD 保存在 `assets/applications.sqlite3`。建议定期备份这个文件。
- 岗位机会快照和本机标记保存在 `config/`。
- 官网捕获文件保存在 `config/captures/`，会话配置保存在 `config/sessions.toml`；两者可能包含敏感信息。
- `.logs/` 保存本机诊断信息，不记录简历、JD 正文或 API 密钥。

## 常见情况

| 看到的情况         | 可以怎么做                                                                   |
| ------------------ | ---------------------------------------------------------------------------- |
| 页面打不开         | 确认启动窗口仍在运行，再打开 `http://127.0.0.1:8770`。                       |
| 提示 helper 不可用 | 确认 `start` 窗口仍在运行；若单独启动服务，Dashboard 与 helper 要使用同一数据库路径。 |
| 官网没有更新记录   | 登录后进入个人投递记录页再等一会；仍未更新时，从该页重新执行「登录并更新」。 |
| 岗位表同步不可用   | 检查 `TENCENT_DOCS_TOKEN` 是否已设置；设置后重新打开启动窗口。               |
| 简历分析失败       | 检查 `config/llm.toml` 的地址、模型和密钥，并确认账户可访问该模型。          |

需要查看错误分类、诊断日志位置或数据库同步细节时，参见[诊断与开发参考](docs/diagnostics.md)。

指标定义与评估流程见[技术指标与评估口径](docs/evaluation-metrics.md)。
