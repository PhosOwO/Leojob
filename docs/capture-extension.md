# Chrome Capture Extension

扩展将招聘网站个人投递页的请求交给 Tracker 本地助手，用于更新进度。扩展不单独查询网站，也不负责岗位机会表同步。

## Install

- 按 [User Guide](user-guide.md) 安装项目并启动一次。
- 在 Chrome 打开 `chrome://extensions/`，启用「开发者模式」。
- 选择「加载已解压的扩展程序」，并选中 `extensions/job-application-tracker-capture` 文件夹。
- 更新项目代码后，在扩展管理页刷新扩展。
- 版本更新要求 Cookie 权限时，在 Chrome 扩展提示中允许；否则捕获器无法读取当前招聘网站的登录 Cookie。

## Automatic Capture

- 在项目目录运行 `.\.venv\Scripts\job-application-tracker.exe start`，保持窗口运行。
- 在面板中从「行业机会」选择「去官网投递并确认」，或在公司行选择「登录并更新」。
- 在打开的招聘网站登录并进入个人投递记录页，随后回到面板查看结果。
- 只有本地数据库出现匹配记录时才显示「已记录」。有效空列表显示「待确认」，不会清除历史。
- 面板和本地助手必须使用同一数据库；从同一项目目录启动可使用默认配置。

## Manual Capture

- 在个人投递记录页打开扩展弹窗，选择「开始捕获」。
- 刷新页面或重新进入个人投递记录页，再选择「停止并保存」。
- 本地助手会重新解析请求，并更新对应机会的跟踪状态。

## Troubleshooting

| 情况 | 处理方法 |
| --- | --- |
| 本地助手不可用 | 确认启动窗口仍在运行，并查看 `.logs/`。 |
| 没有捕获到请求 | 在个人投递记录页重新捕获；普通职位列表不含个人投递记录。 |
| 接口无法识别或结构变化 | 刷新或重新进入个人投递记录页，再停止并保存捕获。 |
| 部分记录或数据库写入失败 | 原请求会保留；修复配置后重新保存，并查看 `.logs/`。 |
| 面板与助手数据库不一致 | 从同一项目目录重新启动两者，不要删除或替换数据库。 |

## Local Data and Security

- 捕获保存在 `config/captures/`，会话配置保存在 `config/sessions.toml`；这些文件可能含敏感信息，不要提交或分享。
- 扩展仅在捕获结束时，为与当前页面同主机的 HTTPS 个人投递 JSON 请求查询 Chrome Cookie；凭据只经本地助手写入 `config/sessions.toml`，不会放入捕获 JSON。捕获诊断仅包含 Cookie 名称、数量和读取状态，不含值。
- 新捕获中，`webRequest` 记录包含 `requestListenerDiagnostics`：只标记监听器是否观察到 Cookie/Authorization 请求头，以及请求域名是否与捕获页面域名相同；不会保存或导出这些凭据值。`captureSource: page_hook+webRequest` 表示两种来源已关联。
- 新版捕获会脱敏明显属于密码、验证码、令牌或会话标识的值；旧版或手动导入的文件仍可能含敏感字段。
- 本地助手默认只监听本机地址。不再使用时，在启动窗口按 `Ctrl+C` 停止。
