# 本地演示模式

本地演示会打开完整工作台，但使用的是虚构的临时数据。适合在自己的电脑上体验主要页面和操作；在线体验请打开[静态演示](https://phosowo.github.io/job-application-tracker/)。

## 启动演示

在项目目录运行：

```powershell
.\.venv\Scripts\python.exe -m jat.cli dashboard --demo
```

打开终端显示的本地地址，再选择「进入工作台」。如果尚未安装项目依赖，请先参考[快速开始](user-guide.md)。

## 演示数据说明

- 投递、岗位、助手回答和简历分析都使用预置样例，不连接模型或招聘网站。
- 你可以试用筛选、收藏和编辑；这些变化只保存在本次运行的临时数据中，重启后会恢复。
- 演示不能上传真实简历，也不会提交真实申请。
- 详细的演示数据设计仅供维护者参考，见[静态演示内容底稿](maintainers/static-demo-content-v1.md)。
