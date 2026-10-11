# Chrome 扩展：官网进度捕获

这个扩展配合 Tracker 的本地 helper，把招聘网站个人投递页中的请求交给 Tracker 更新进度。它不会单独查询网站，也不负责岗位机会表同步。

## 一次性安装

先按项目根目录 [README 的启动步骤](../../../README.md#快速启动)安装依赖。

1. 打开 Chrome，访问 `chrome://extensions/`。
2. 打开右上角的 **开发者模式**。
3. 点击 **加载已解压的扩展程序**。
4. 选择本文件夹：`extensions/job-application-tracker-capture`。

Chrome 扩展页中看到 Tracker 图标后，安装完成。更新项目代码后，可在扩展页点击扩展卡片上的刷新按钮。

## 每次同步

保持两个终端窗口运行：

**窗口一：Dashboard**

```powershell
.\.venv\Scripts\job-application-tracker.exe dashboard
```

**窗口二：本地 helper**

```powershell
.\.venv\Scripts\job-application-tracker.exe session-helper
```

然后在 Chrome 打开 Tracker Dashboard：

1. 在目标公司这一行点击 **登录并更新**。
2. 在打开的招聘网站登录。
3. 进入官网的 **个人投递记录** 页面。
4. 回到 Dashboard 等待同步结果。

捕获和导入会自动进行。Dashboard 与 helper 必须使用同一个数据库；从同一个项目目录启动即可满足默认设置。成功提示表示投递记录已经写入数据库。

## 自动捕获没有生效时

在招聘网站的个人投递记录页打开扩展弹窗，点击 **开始捕获**，刷新页面或重新进入投递记录页，再点 **停止并保存**。这会把本次请求交给 helper 重新解析。

| 情况                             | 处理方法                                                                 |
| -------------------------------- | ------------------------------------------------------------------------ |
| 提示 helper 不可用               | 确认第二个终端仍在运行 `session-helper`。                                |
| 没有捕获到请求                   | 在个人投递记录页重新捕获；普通职位列表不会提供个人投递记录。             |
| 解析失败或只更新部分记录         | 重新登录并进入个人投递记录页；需要进一步排查时查看项目的 `.logs/` 目录。 |
| Dashboard 与 helper 数据库不一致 | 从同一项目目录重新启动两者，不要删除或替换数据库文件。                   |

## 本机数据安全

捕获文件可能包含 Cookie、手机号或 token，会保存在项目的 `config/captures/`；会话配置保存在 `config/sessions.toml`。只在本机使用，不要提交或分享这些文件。helper 默认只监听本机地址；不用时在 helper 窗口按 `Ctrl+C` 停止。

更多日常操作见项目[主 README](../../../README.md)。
