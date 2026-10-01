# Job Excel Capture

本目录是一个本地 Chrome Manifest V3 扩展，用来捕获招聘官网查询投递进度时产生的请求和响应。

它不负责自动登录，也不绕过验证码。你在官网正常完成查询，插件把结果保存到本机，供 `job-excel` 写回 Excel。

## 安装

1. 打开 Chrome。
2. 进入 `chrome://extensions/`。
3. 开启右上角「开发者模式」。
4. 点击「加载已解压的扩展程序」。
5. 选择本目录：

```text
extensions/job-excel-session-exporter
```

## 使用

先在项目根目录启动本地 helper：

```powershell
.\.venv\Scripts\job-excel-sync.exe session-helper
```

终端会显示：

```text
URL: http://127.0.0.1:8765
Token: ...
Writing: config\sessions.toml
```

然后：

1. 打开招聘官网查询页。
2. 点击插件图标。
3. 在「设置」里填写 helper token。
4. 点击「开始捕获」。
5. 在官网完成登录、验证码或投递进度查询。
6. 页面出现查询结果后，点击「停止并保存」。

捕获状态会跟随当前标签页保存。即使查询过程中页面跳转、popup 关闭，也不需要重新点击「开始捕获」；在结果页重新打开插件，直接点击「停止并保存」即可。

插件会写入：

```text
config/captures/<company>-latest.json
```

例如大疆：

```text
config/captures/dji-latest.json
```

## 当前识别

- `campus.kuaishou.cn` -> 快手，自动同步
- `campus.163.com` / `hr.163.com` -> 网易，自动同步
- `apply.careers.dji.com` / `we.dji.com` -> 大疆，人工查询
- `campus.jd.com` / `*.jd.com` -> 京东，人工查询 DOM capture
- `join.qq.com` -> 腾讯，自动同步候选

## 安全提醒

- Capture 可能包含 Cookie、手机号、验证码或 token。
- Capture 只应保存在本机。
- 不要提交 `config/sessions.toml` 或 `config/captures/*.json`。
- helper 只监听 `127.0.0.1`，并要求 token；不用时按 `Ctrl+C` 停止。
