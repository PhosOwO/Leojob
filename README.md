# 校招投递进度同步器

这是一个轻量脚本项目，用来读取你已有的校招 Excel，并把各公司官网里的投递进度同步回 Excel。

它不是完整求职系统，也不依赖 AI、MCP 或 Playwright 做每日运行。每日同步只应是普通 Python 脚本：

```text
progress.xlsx -> 公司 Adapter / 最近一次 Capture -> 官网原始进度 -> 写回 Excel
```

Playwright / DevTools 只用于后续第一次发现某家公司真实的「个人投递进度」接口。

## 当前状态

已搭好可运行骨架：

- 读取现有 Excel。
- 自动补齐这些列：`官网进度`、`上次同步`、`同步状态`。
- 提供 `RawApplication` 数据结构；`ApplicationStatus` 暂时保留，统一状态映射后置。
- 提供 `CompanyAdapter` 基类和 `AdapterRegistry`。
- 预留 Tencent / Kuaishou / NetEase / JD / DJI 五家公司 adapter。
- 腾讯、快手、网易已能消费已验证的官网投递记录接口。
- 京东、大疆走人工查询模式，消费插件保存的最近一次 capture。
- Session / Cookie 从本地 TOML 配置读取。

重要：项目不虚构接口。插件负责抓到登录必要信息和候选请求；adapter 只消费已经验证过的官网接口。当前只写官网原始进度，统一状态映射后续再单独加。

## 安装

在项目目录下执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

如果 PowerShell 提示 `running scripts is disabled on this system`，说明当前系统禁止执行本地 `.ps1` 脚本。可以只对当前终端临时放行后再激活：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

也可以不激活虚拟环境，直接使用虚拟环境里的 Python 安装：

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
```

## 配置 Session / Cookie

复制示例配置：

```powershell
Copy-Item config\sessions.example.toml config\sessions.toml
```

然后把后续抓到的 cookie / header 填进去。

示例：

```toml
[kuaishou]
enabled = true
base_url = "https://campus.kuaishou.cn"

[kuaishou.headers]
cookie = "TODO"
user-agent = "TODO"

[kuaishou.applications]
method = "GET"
url = "/recruit/campus/e/api/v1/apply/record/list?pageSize=0"
source_url = "https://campus.kuaishou.cn/recruit/campus/e/#/campus/my-apply"
```

也可以用 DevTools 的 `Copy as fetch` 自动导入接口配置。先把投递记录接口复制到文本文件，例如 `work/kuaishou-fetch.txt`，然后执行：

```powershell
job-excel-sync import-fetch --company kuaishou --fetch-file "work\kuaishou-fetch.txt"
```

导入会自动写入：

- `base_url`
- 请求 `headers`
- `[kuaishou.applications]` 里的 URL；已验证 adapter 会使用内置字段路径

注意：Chrome 的 `Copy as fetch` 通常不会包含 Cookie，因为浏览器用 `credentials: "include"` 自动带登录态。如果 `sessions.toml` 里还没有 Cookie，仍需要从该请求的 Request Headers 里复制完整 `Cookie`。

如果不想手动复制 Cookie，或需要处理大疆这类验证码查询页，可以加载本项目内置的本地 Chrome 扩展：

```text
extensions/job-excel-session-exporter
```

安装方式：打开 `chrome://extensions/`，开启「开发者模式」，点击「加载已解压的扩展程序」，选择上面的目录。

插件也支持通过本地 helper 一键写入配置。在项目根目录启动：

```powershell
.\.venv\Scripts\job-excel-sync.exe session-helper
```

终端会显示 helper 地址和 token。把 token 填进插件设置里。helper 只监听 `127.0.0.1`，不用时按 `Ctrl+C` 停止。

插件现在统一按“捕获器”使用。无论公司最终是自动同步还是人工查询，都走同一套操作：

```text
打开招聘官网查询页
点击插件：开始捕获
在官网完成登录/验证码/查询
点击插件：停止并保存
helper 写入 config/captures/<company>-latest.json
helper 同时尝试更新 config/sessions.toml
```

京东、大疆这类 `mode = "manual_query"` 的公司不会在日常同步时主动请求验证码/加密接口，而是消费最近一次成功查询的 capture。
快手、网易这类自动同步公司则可以从同一次 capture 中更新 Cookie/Header 和接口配置，后续日常同步仍然自动运行。

不同招聘站点的登录态形式不完全一样。快手主要依赖 Cookie；网易这类站点还会在 API 请求里带 `csrftoken`。插件和 helper 会接受 Cookie、Authorization、`csrftoken`、`x-csrf-token`、`x-xsrf-token` 任意一种作为登录态信号。

抓包文件可能包含 Cookie、手机号、验证码或 token，默认写在 `config/captures/`，不要提交到 Git。

## 运行

默认读取项目根目录下的 `progress.xlsx`。建议先试运行，确认会写哪些列和哪些公司还缺 capture：

```powershell
job-excel-sync --dry-run
```

实际写回：

```powershell
job-excel-sync
```

默认读取第一个工作表。可以指定工作表：

```powershell
job-excel-sync --sheet "Sheet1"
```

默认认为 Excel 中公司列叫 `公司`，岗位列叫 `岗位`。如果你的表头不同：

```powershell
job-excel-sync --company-column "投递公司" --job-column "岗位"
```

如果要同步另一个文件，可以显式指定：

```powershell
job-excel-sync --excel "other.xlsx"
```

同步状态会显示用户可读的处理结果，例如：

- `已同步`：已从官网匹配到投递记录，并写回进度。
- `已同步（来自最近一次人工查询）`：该公司结果来自插件保存的 capture，例如京东 DOM 文本或大疆查询结果。
- `需要先在官网完成一次查询并保存抓包结果`：该公司是人工查询型，还没有可用 capture。
- `未登录或 Session 未启用`：需要先在 `config/sessions.toml` 中配置并启用该公司的 Cookie/Header。
- `Cookie/Header 仍是 TODO，请替换为登录后的真实值`：配置文件还没有填入真实登录信息。
- `快手个人投递进度接口尚未配置...`：Session 已配置，但快手真实个人投递进度接口还没有填入配置。
- `官网记录中未找到匹配岗位`：官网返回了记录，但没有匹配到当前行的岗位。
- `暂不支持同步：... 还没有适配器`：该公司还没有 adapter。

## 目录结构

```text
job-excel/
  config/
    sessions.example.toml
    captures/
  src/job_excel/
    adapters/
      base.py
      registry.py
      tencent.py
      kuaishou.py
      netease.py
      jd.py
      dji.py
    cli.py
    config.py
    excel_sync.py
    models.py
  tests/
    test_excel_sync.py
  README.md
  pyproject.toml
```

## 如何新增 Adapter

1. 在 `src/job_excel/adapters/` 下新增公司文件。
2. 继承 `CompanyAdapter`。
3. 实现 `fetch_applications()`，一次性拉取该公司所有投递记录。
4. 先保留公司 JSON 里的官网原始状态，不急着映射统一枚举。
5. 在 `src/job_excel/adapters/__init__.py` 注册 adapter。

Adapter 返回统一结构：

```python
RawApplication(
    company="kuaishou",
    job_title="后端开发工程师",
    normalized_status=ApplicationStatus.UNKNOWN,
    raw_status="面试中",
    source_id="官网返回的投递 ID",
    source_url="个人投递记录页面或接口来源",
)
```

## 分析 Capture

保存抓包后，可以让 CLI 分析候选投递记录接口：

```powershell
job-excel-sync inspect-capture --company dji
```

它会输出候选接口和字段路径，例如：

```text
Candidate 1:
  method = POST
  url = /api/deliver-query
  items_path = data.data.applications
  job_title_path = jobTitle
  status_path = stage
  id_path = id
```
