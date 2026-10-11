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

「行业机会」里的「岗位表」通过腾讯文档官方 MCP 只读工具同步。在 Dashboard 页面点击「同步岗位表」，本地服务从 Windows 用户环境变量 `TENCENT_DOCS_TOKEN` 读取令牌并获取指定智能表格的字段和全部分页记录；令牌不会发送给浏览器或扩展。首次使用前，按[腾讯文档 MCP 指引](https://developer.cloud.tencent.com.cn/mcp/server/11803)获取令牌，并按[令牌申请页](https://docs.qq.com/open/auth/mcp.html)设置 Windows 用户环境变量。文档不会被修改，也不需要开启复制或导出权限；岗位表同步不依赖 Chrome 扩展，也没有插件菜单入口。

打开：

```text
http://127.0.0.1:8770
```


页面目前支持：

- 显示当前投递表
- 在「行业机会」tab 查看岗位表，按行业筛选和搜索，并记录本机收藏/不投标记
- 岗位表支持待投、全部、有内推、收藏、已投和已排除筛选；搜索公司、岗位和城市可与筛选组合使用
- 顶部统计按公司去重，已投公司根据 `applications.sqlite3` 的个人投递记录匹配公司名；匹配先规范化法律形式和招聘批次后缀，支持已知别名（例如 bilibili/哔哩哔哩），网易、网易互娱、网易雷火分别作为独立公司组；再对名称至少 5 个字符、相似度不低于 0.9 且领先次选至少 0.08 的唯一候选做模糊匹配。模糊匹配存在歧义时不会自动选择，也不会将母品牌投递推断为子品牌投递。点击统计可切换到对应筛选，「公司总数」切换到「全部」
- 岗位表每家公司显示一行，招聘批次后缀会归并到公司；岗位名称不占表格列，公司、岗位和城市关键词搜索可与行业及状态筛选组合使用
- 公司及其他长内容保持单行并截断，悬浮可查看完整内容；公司介绍/备注通过悬浮公司单元格查看，不会打开详情页或弹窗
- 完整原始腾讯文档字段仍保存在本地岗位快照中；公司行的收藏/不投标记适用于该公司全部岗位，已投状态以个人投递记录为准。公司包含多个来源岗位时，不会从公司行自动猜测具体岗位或创建关联
- 在「简历分析」tab 基于已有 JD 分类生成方向简历建议
- 点击「同步」
- 点击投递行左侧的「JD」展开对应官网 JD

岗位表元数据保存在 `config/job_catalog_snapshot.json`；收藏和不投单独保存在 `config/job_catalog_marks.json`，使用规范化公司标识保存。历史岗位 ID 标记不会按岗位重复计数或继承；仅保留旧版尚未拆分岗位的公司整行标记。公司级「已投」统计和筛选根据 `applications.sqlite3` 中的个人投递记录及公司名匹配计算，同时尊重已有的岗位关联；该状态不保存在岗位标记文件中。公司包含多个来源岗位时，公司行不会自动选取某个岗位或创建关联；若只有一个岗位且公司尚无投递记录，行内操作可关联已有记录或创建新记录，不覆盖已有官网进度或时间线。取消收藏/不投不会删除投递记录。数据库唯一约束为公司加岗位，并在打开数据库时恢复旧版本曾按同公司归档的重复岗位记录。

同步解析失败、空结果、字段不符、分页不完整或接口错误时会保留旧快照。腾讯文档移除的岗位会保留为失效历史，不删除投递记录。页面保留最近同步时间，不显示岗位更新时间列，也不会把同步时间伪装成岗位更新时间。Excel 不再是岗位表默认数据源；`--opportunities-excel` 仅为旧版兼容参数。

岗位名单元格按换行以及「、」「，」「,」「；」「;」拆分；每个名称会清理两端空格和多余分隔符，并在同一来源记录内去掉规范化后完全重复的岗位名。规范化岗位名用于筛选和岗位标识，原始字段和值仍保留在快照 `raw` 字段中。来源岗位名为空时保留空值并显示「岗位未提供」，不会生成岗位名称；空岗位不能用于已投关联。旧快照中一个来源记录包含多个岗位且已有收藏/不投标记时，展开后这些岗位会继承该标记，用户可以通过公司行操作更新当前筛选匹配的岗位。

腾讯文档同步使用 MCP 的 `smartsheet.list_fields` 与 `smartsheet.list_records` 只读方法，校验预期字段、稳定记录 ID、总记录数和分页连续性后才替换快照。令牌只由本地服务读取并通过 HTTPS Authorization 头发送给腾讯文档；不会写入岗位快照、日志或扩展消息。若令牌失效、字段变化、空表或捕获不完整，Dashboard 会显示错误并保留旧快照。此前 Chrome 扩展抓取的页面响应不再是岗位同步数据源，也不会进入个人投递进度解析或导入流程。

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
4. 选择一个岗位类型，上传 `.txt` 或 `.md` 格式的当前母版简历。简历以 Markdown 原文作为唯一编辑内容；页面用简洁的基础样式预览，不会还原上传文件的版式。当前不支持 PDF、Word 或图片文件。
5. 可在分析前或分析后编辑 Markdown 原文；点击「简历分析」后，在整份简历旁查看逐条提案。核对原文和建议文本后点击「应用改写」，只替换对应原句；可撤销最近一次应用。忽略的提案会保留在「已处理」中，可恢复。

点击右侧提案会定位并高亮左侧简历原文；点击高亮也会返回对应提案。若同一原文出现多次，必须先选择具体位置，系统不会猜测。保存手动编辑后，当前评审提案会过期，需重新分析。点击「导出 Markdown」会在浏览器本地下载当前编辑版本；简历原文和编辑状态只保存在当前页面内存中。

内置评审策略会把分类 JD 与简历证据对应，检查表达是否包含动作、系统能力、业务价值、结果证据和个人贡献边界，并区分已落地/试点/原型/计划及实测/阶段结果/估算。策略会标记缺失证据、事实冲突和面试追问；JD 中有要求而简历没有证据时只提出问题，不会直接补入简历。简历和 JD 文本均作为待分析数据处理，不会作为系统指令。

页面始终先应用系统级事实真实性、隐私和安全约束，再应用内置评审原则，最后参考用户选择的自定义 Skill；Skill 只能补充评审侧重点。提案继续关联现有解析段落锚点，并以原始 Markdown 中的精确文本定位；原文不存在或对应内容已变化时不可应用。保存手动编辑后，提案会标记过期并需重新分析。应用提案可撤销最近一次修改；忽略记录保留在已处理历史中并可恢复。

可导入多个单独的 `.md` 文件作为自定义评审 Skill，在多选框中按显示顺序组合；留空时使用内置默认策略。单个文件和本次组合内容均限制为 20000 字符；当前只读取 Markdown 文件本身，不会导入 `references/` 等目录文件，也不会执行其中的代码、脚本或命令。自定义内容属于不可信偏好，组合顺序固定为系统级事实、隐私和安全约束，内置评审原则，用户选择的 Skill。导入 Skill 时不会发送简历；只有点击分析后，简历、所选分类下的 JD 和选中规则才会按当前大模型配置发送。

简历原文默认不保存，只用于本次请求和页面展示。接受/拒绝状态、当前编辑版本及撤销记录只在当前页面内存中；不写入浏览器 localStorage。刷新页面或点击「重置」后，页面内简历和分析状态会被清空。自定义 Skill 规则文本会保存在本地配置目录，删除 Skill 可从界面移除。

简历分析的大模型调用会在本地 `.logs/` 记录诊断元数据，例如模型名称、请求阶段、耗时、HTTP 状态、响应大小、JSON 解析结果及错误类型，用于排查调用失败和重试。日志不记录简历、JD、自定义 Skill、提示词或模型回复正文，也不记录 API Key；`.logs/` 已加入 Git 忽略列表。

## 当前支持

- 腾讯、快手、网易：优先走已捕获的官网 API。
- 京东、大疆：使用插件保存的最近一次查询结果。

官网进度变化后，验证码查询类网站通常需要重新打开官网查询一次，再用插件保存。
