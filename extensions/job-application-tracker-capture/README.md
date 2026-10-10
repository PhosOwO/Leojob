# Job Application Tracker Capture

本目录是一个本地 Chrome Manifest V3 扩展，用来捕获招聘官网查询投递进度时产生的请求和响应，并上传给本地 helper 处理。

岗位表同步由 Dashboard「行业机会」中的「同步岗位表」按钮发起，并由本地服务通过腾讯文档只读 MCP 接口完成。扩展不参与岗位表同步，也没有相关菜单入口或岗位数据消息。扩展只处理招聘官网的投递进度捕获，并继续使用独立的官网进度/helper 链路。


## 安装

1. 打开 Chrome。
2. 进入 `chrome://extensions/`。
3. 开启右上角「开发者模式」。
4. 点击「加载已解压的扩展程序」。
5. 选择本目录：

```text
extensions/job-application-tracker-capture
```

## 使用

先在项目根目录启动本地 helper：

```powershell
.\.venv\Scripts\job-application-tracker.exe session-helper
```

终端会显示：

```text
URL: http://127.0.0.1:8765
Writing: config\sessions.toml
Auto ingest: assets\applications.sqlite3
```

提交捕获前请保持 Tracker Dashboard 打开。Dashboard 和 helper 必须使用同一个数据库文件。若使用自定义路径，请在启动两者时传入相同的 `--database` 绝对路径。插件会比较实际路径和 helper 协议版本；Dashboard 未打开、旧版仍在运行或数据库不一致时会拒绝导入，并显示恢复提示。

在 Tracker Dashboard 点击「登录并更新」，扩展会在当前 Chrome 配置环境打开招聘官网并自动开始采集。登录后进入个人投递记录页，helper 会尝试解析并更新进度。Popup 的手动「开始捕获 / 停止并保存」仅用于自动采集未覆盖到站点请求时排查。扩展在内部连接固定的本机地址 `http://127.0.0.1:8765`，无需填写 helper 地址或 token。

自动导入会等待个人投递接口返回成功的 JSON 响应后再启动，并等待捕获短暂静默，避免登录页、普通职位列表或响应尚未收齐时过早解析。解析失败会保留本次请求，后续捕获到新响应时再合并重试；手动停止也会先等待在途响应回传。

导入完成后，扩展会通知已关联的 Dashboard；手动 popup 导入时会通知当前打开的本地 Dashboard，刷新投递表和站点状态。

自动流程只对由 Dashboard 按钮打开的招聘标签页生效；独立手动捕获状态跟随当前标签页保存。即使查询过程中页面跳转、popup 关闭，也不需要重新点击「开始捕获」；在结果页重新打开插件，直接点击「停止并保存」即可。

插件会把本次 capture 上传给 helper。helper 分别处理抓包保存、记录解析、会话保存、SQLite 写入和同步状态更新；插件只有在数据库写入成功后才报告同步成功。单条记录写入失败时会保留其它成功记录并报告部分失败。

helper 会写入：

```text
config/captures/<company>-latest.json
config/sessions.toml
assets/applications.sqlite3
```

例如大疆：

```text
config/captures/dji-latest.json
```

插件只负责捕获当前页面请求/响应并提交本地 helper，不会在没有捕获数据时查询网站。helper 先应用已验证 builtin 规则，再尝试通用解析，最后从高证据个人投递接口候选发现并验证规则；职位搜索、推荐和职位列表不作为投递记录。候选冲突时保留诊断证据并停止写入；只有已验证空列表才会作为空结果并保留历史台账。解析、会话配置导入和数据库写入成功后，helper 也会刷新 Dashboard 的站点状态，避免旧查询失败状态残留。

如果自动流程未识别到投递接口，可用 popup 手动捕获并保存请求/响应，作为后续解析和排查材料。

如果遇到未配置的网站，helper 会先尝试本地通用解析；配置了 `config\llm.toml` 时，还会用大模型从少量候选响应证据里识别个人投递接口，并把验证通过的规则沉淀到 `src\jat\capture\rules.builtin.json` 供下次复用。

详细处理记录保存在本机诊断日志目录（开发环境 `.logs/`，打包环境为用户数据目录）。日志记录请求计数、脱敏接口路径、规则/字段路径、命中和跳过数量及状态映射摘要，不记录 Cookie、Authorization、CSRF token、密码或验证码。原始抓包保存在 `config/captures/` 供本机排查，可能含会话信息，不要提交或分享。`config/sessions.toml` 也仅供本机使用，示例凭据使用 `TODO` 占位。

没有请求时进入个人投递页重新捕获；正文缺失时重新查询；HTML/非 JSON 通常需要先登录；JSON 格式错误需检查响应；字段路径失效或部分记录需核对对应规则字段；规则发现失败需检查模型配置；会话导入失败需检查本地文件权限；数据库写入失败需检查本地存储权限和磁盘空间。扩展无法连接 helper 时，捕获/导入链路不可用，builtin 规则无法替代抓包查询。

## 安全提醒

- Capture 可能包含 Cookie、手机号、验证码或 token。
- Capture 只应保存在本机。
- 不要提交 `config/sessions.toml` 或 `config/captures/*.json`。
- helper 默认只监听 `127.0.0.1`，并且仅接受本机回环连接；写入请求仍需 helper 启动时生成的随机令牌，扩展自动获取。浏览器 Origin 只用于 CORS，不参与身份校验。不要把 helper 改为监听公网地址。不用时按 `Ctrl+C` 停止。
