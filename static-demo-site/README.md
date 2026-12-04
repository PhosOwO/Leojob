# 静态演示站维护

静态演示站使用虚构数据。页面结构和样式以 `src/jat/dashboard/static/` 为基础，演示数据和交互适配位于本目录。

## 本地构建和预览

在仓库根目录运行：

```powershell
python static-demo-site/build.py
python -m http.server 8000 --directory static-demo-site
```

浏览器打开 <http://127.0.0.1:8000>。构建会更新 `static-demo-site/static/` 和 `static-demo-site/index.html`；提交前请检查生成差异。

## 发布

向 `main` 推送后，GitHub Actions 会构建并发布到 GitHub Pages。也可以在仓库 Actions 页面手动运行 “Deploy static demo to GitHub Pages” 工作流。

演示数据内容和一致性要求见[静态演示内容底稿](../docs/maintainers/static-demo-content-v1.md)。
