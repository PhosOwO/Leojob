# 浏览器端到端测试

开发者使用本指南运行浏览器端到端测试。普通使用无需安装 Playwright，见[快速开始](../user-guide.md)。

## 测试范围

- Playwright 启动独立 Chromium，访问本机合成表单，并使用临时数据库。
- 默认使用虚构简历资料。
- 不连接招聘网站、不读取日常浏览器登录状态，也不提交申请。
- 覆盖字段匹配、重复经历、日期控件、受控输入、Shadow DOM、资料收集和扩展消息。
- 不能替代真实招聘平台的兼容性验证。

## 安装并运行

在仓库根目录运行：

```powershell
.\.venv\Scripts\python.exe -m pip install "playwright>=1.50,<2"
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest tests/browser_e2e -m browser -q
```

运行相关 Python 回归测试：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_resume_form_matching.py tests/test_extension_diagnostics.py tests/test_resume_profile_collection.py -q
```

## 使用本机资料

- 默认不读取个人资料。
- 只有显式设置环境变量时，才读取指定资料。

优先使用脱敏 JSON：

```powershell
$env:JAT_BROWSER_TEST_PROFILE = (Resolve-Path ".pytest\fixtures\profile.json").Path
.\.venv\Scripts\python.exe -m pytest tests/browser_e2e -m browser -q
Remove-Item Env:JAT_BROWSER_TEST_PROFILE
```

也可指定本机数据库：

- 只读提取已确认的活动简历资料。
- 使用临时数据库，结果不会写回原数据库。

```powershell
$env:JAT_BROWSER_TEST_DATABASE = (Resolve-Path "assets\applications.sqlite3").Path
.\.venv\Scripts\python.exe -m pytest tests/browser_e2e -m browser -q
Remove-Item Env:JAT_BROWSER_TEST_DATABASE
```

注意：

- 不要提交个人简历、数据库、凭据或测试数据。
- 测试结束会清理浏览器配置和临时数据库。
- 断言和日志不得输出资料字段值。
