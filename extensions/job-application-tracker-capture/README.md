# Job Application Tracker Capture

本目录是一个本地 Chrome Manifest V3 扩展，用来捕获招聘官网查询投递进度时产生的请求和响应，并上传给本地 helper 处理。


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
Token: ...
Writing: config\sessions.toml
Auto ingest: assets\progress.xlsx
```

然后：

1. 打开招聘官网并登录。
2. 点击插件图标。
3. 在「设置」里填写 helper token。
4. 点击「开始捕获」。
5. 从首页、职位页或个人中心入口进入投递进度页。
6. 页面出现查询结果后，点击「停止并保存」。

捕获状态会跟随当前标签页保存。即使查询过程中页面跳转、popup 关闭，也不需要重新点击「开始捕获」；在结果页重新打开插件，直接点击「停止并保存」即可。

插件会把本次 capture 上传给 helper。helper 会写入：

```text
config/captures/<company>-latest.json
config/sessions.toml
assets/progress.xlsx
```

例如大疆：

```text
config/captures/dji-latest.json
```

插件只负责采集和上传，不在浏览器里判断哪个请求是投递列表。解析、诊断和写表都由本地 helper 完成。

如果提示「保存失败，请确认本地助手已启动后重试」，本次记录会保留在 popup 里；启动 helper 后点击「重新保存」即可。如果提示「解析失败，请重试」，请重新开始捕获并从其他页面进入投递进度页。

如果遇到未配置的网站，helper 会先尝试本地通用解析；配置了 `config\llm.toml` 时，还会用大模型从少量候选响应证据里识别个人投递接口，并把验证通过的规则沉淀到 `src\jat\capture\rules.builtin.json` 供下次复用。

## 安全提醒

- Capture 可能包含 Cookie、手机号、验证码或 token。
- Capture 只应保存在本机。
- 不要提交 `config/sessions.toml` 或 `config/captures/*.json`。
- helper 只监听 `127.0.0.1`，并要求 token；不用时按 `Ctrl+C` 停止。
