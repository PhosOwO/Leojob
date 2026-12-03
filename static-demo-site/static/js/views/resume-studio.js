    /* 简历工坊：本地渲染、真实 A4 分页、三列条目、排版设置与模板画廊。
       数据保存在浏览器；纸张由前端测量分页，服务端 studio.py 保留同语法渲染接口。 */
    const studioPanel = document.querySelector("#resumeWorkshopPanel");
    const studioDocName = document.querySelector("#studioDocName");
    const studioDocToggle = document.querySelector("#studioDocToggle");
    const studioDocMenu = document.querySelector("#studioDocMenu");
    const studioDocMenuCount = document.querySelector("#studioDocMenuCount");
    const studioDocList = document.querySelector("#studioDocList");
    const studioNewButton = document.querySelector("#studioNewButton");
    const studioSavedState = document.querySelector("#studioSavedState");
    const studioUndoButton = document.querySelector("#studioUndoButton");
    const studioRedoButton = document.querySelector("#studioRedoButton");
    const studioEditorToggle = document.querySelector("#studioEditorToggle");
    const studioLibraryToggle = document.querySelector("#studioLibraryToggle");
    const studioLibraryHeadingToggle = document.querySelector("#studioLibraryHeadingToggle");
    const studioLibraryExpand = document.querySelector("#studioLibraryExpand");
    const studioFileMenuButton = document.querySelector("#studioFileMenuButton");
    const studioFileMenu = document.querySelector("#studioFileMenu");
    const studioBackupButton = document.querySelector("#studioBackupButton");
    const studioExportMdButton = document.querySelector("#studioExportMdButton");
    const studioImportFileButton = document.querySelector("#studioImportFileButton");
    const studioFile = document.querySelector("#studioFile");
    const studioUploadResumeButton = document.querySelector("#studioUploadResumeButton");
    const studioPrintButton = document.querySelector("#studioPrintButton");
    const studioModeSimple = document.querySelector("#studioModeSimple");
    const studioModeMarkdown = document.querySelector("#studioModeMarkdown");
    const studioEditorHint = document.querySelector("#studioEditorHint");
    const studioSimpleEditor = document.querySelector("#studioSimpleEditor");
    const studioMarkdownArea = document.querySelector("#studioMarkdownArea");
    const studioColor = document.querySelector("#studioColor");
    const studioAccent = document.querySelector("#studioAccent");
    const studioMarginTop = document.querySelector("#studioMarginTop");
    const studioMarginLeft = document.querySelector("#studioMarginLeft");
    const studioFont = document.querySelector("#studioFont");
    const studioDensity = document.querySelector("#studioDensity");
    const studioTypeButton = document.querySelector("#studioTypeButton");
    const studioCssButton = document.querySelector("#studioCssButton");
    const studioPhotoButton = document.querySelector("#studioPhotoButton");
    const studioLogoButton = document.querySelector("#studioLogoButton");
    const studioImageFile = document.querySelector("#studioImageFile");
    const studioZoomSlider = document.querySelector("#studioZoomSlider");
    const studioZoomReset = document.querySelector("#studioZoomReset");
    const studioPageCount = document.querySelector("#studioPageCount");
    const studioWorkspace = document.querySelector("#studioWorkspace");
    const studioPages = document.querySelector("#studioPages");
    const studioTabTemplates = document.querySelector("#studioTabTemplates");
    const studioTabModules = document.querySelector("#studioTabModules");
    const studioTemplateGallery = document.querySelector("#studioTemplateGallery");
    const studioModuleList = document.querySelector("#studioModuleList");
    const studioLibrary = document.querySelector("#studioLibrary");
    const studioEditorResizer = document.querySelector("#studioEditorResizer");
    const studioLibraryResizer = document.querySelector("#studioLibraryResizer");
    const studioDocStats = document.querySelector("#studioDocStats");
    const studioModalRoot = document.querySelector("#studioModalRoot");

    const STUDIO_DOCS_KEY = "jat.resumeStudio.docs.v2";
    const STUDIO_LEGACY_KEY = "jat.resumeStudio.docs.v1";
    const STUDIO_LAYOUT_KEY = "jat.resumeStudio.layout.v1";
    const RS_PAGE = {width: 794, height: 1123};
    const RS_BLANK_MARKDOWN = "# 姓名\n手机 | 邮箱\n## 教育背景\n## 实习经历";
    const RS_LINE_PREFIX = {name: "# ", section: "## ", entry: "### ", h4: "#### ", h5: "##### ", h6: "###### ", bullet: "- ", ordered: "1. ", text: "", blank: ""};
    const RS_LINE_PLACEHOLDER = {name: "姓名", section: "板块标题", entry: "公司 | 岗位 | 时间", h4: "小标题", h5: "小标题", h6: "小标题", bullet: "要点内容", ordered: "条目内容", text: "正文内容"};
    const RS_KIND_LABEL = {name: "姓名 / 表头", section: "板块标题", entry: "经历信息", h4: "四级标题", h5: "五级标题", h6: "六级标题", bullet: "要点", ordered: "有序列表", text: "正文"};
    const RS_GUTTER = {name: "✎", section: "§", entry: "≣", h4: "⁴", h5: "⁵", h6: "⁶", bullet: "•", ordered: "1.", text: "¶"};
    const RS_TYPE_KINDS = ["name", "section", "entry", "text", "bullet", "ordered", "h4", "h5", "h6"];
    const RS_DEFAULT_TYPES = {
      name: {size: 26, before: 0, after: 0},
      section: {size: 17, before: 2, after: 2},
      entry: {size: 15, before: 3, after: 2},
      text: {size: 14, before: 0, after: 0},
      bullet: {size: 14, before: 1, after: 1},
      ordered: {size: 14, before: 1, after: 1},
      h4: {size: 16, before: 4, after: 2},
      h5: {size: 15, before: 3, after: 2},
      h6: {size: 14, before: 2, after: 2},
    };
    const RS_LEGACY_TYPE_SIZES = {name: 24, section: 16, entry: 14, text: 13, bullet: 13, ordered: 13, h4: 15, h5: 14, h6: 13};
    const RS_TEMPLATES = [
      {id: "classic", name: "经典 · 绿线分区", desc: "居中表头 · 绿色细线 · 紧凑清晰", color: "#1f7a4d"},
      {id: "blueprint", name: "蓝图 · 研发履历", desc: "简洁表头 · 延伸细线 · 清晰分区", color: "#0756a5"},
      {id: "inkline", name: "黑线 · 专业履历", desc: "居中表头 · 黑色横线 · 三列经历", color: "#171717"},
      {id: "tagline", name: "标签 · 技术履历", desc: "左对齐表头 · 深绿标签 · 分区明确", color: "#23624a"},
      {id: "redline", name: "红序 · 系统架构", desc: "红色顶线 · 浅色分区 · 左侧标记", color: "#c43d3d"},
      {id: "qinglan", name: "青岚 · 工程实践", desc: "青色细线 · 留白分区 · 清爽技术风", color: "#588591"},
    ];
    const RS_DENSITIES = {
      compact: {name: "紧凑", lineHeight: 1.35, top: 26, bottom: 26, factor: 0.5},
      standard: {name: "标准", lineHeight: 1.5, top: 31, bottom: 28, factor: 1},
      relaxed: {name: "舒展", lineHeight: 1.65, top: 38, bottom: 38, factor: 1.75},
    };
    const RS_DEMO = `# 张明
138 0000 2468 | zhangming@example.com | github.com/zhangming

## 教育背景
### 华中科技大学 | 计算机科学与技术 · 本科 | 2021.09 — 2025.06
GPA 3.8 / 4.0，专业前 10%
\`数据结构\` \`操作系统\` \`分布式系统\`

## 实习经历
### 腾讯云 | 后端开发实习生 | 2024.03 — 2024.09
**工作概述：**参与 API 网关与限流平台研发，支撑日均 2 亿请求。
- **行动：**重构令牌桶限流模块，引入分布式配额与降级策略。
- **成果：**P99 延迟下降 **38%**，故障恢复时间缩短到 3 分钟。
- **协作：**与前端、SRE 共建压测与告警流程，发布回滚次数下降一半。

## 项目经历
### 分布式任务调度平台 | 核心开发者 | 2023.10 — 2024.02
技术栈：\`Go\` \`etcd\` \`Redis\` \`Prometheus\`
**项目简介：**面向离线任务的分布式调度平台，支持分片执行与故障转移。
- 设计租约与故障转移机制，任务积压下降 **60%**。
- 补齐链路追踪与告警，平均排障时间从 40 分钟降至 12 分钟。
- 支持灰度发布与断点续传，弱网环境下任务成功率提升到 99.9%。
[项目地址](https://github.com/example/task-scheduler)

## 专业技能
- **编程语言：**Go、Python、Java，熟悉并发与性能调优。
- **基础设施：**Kubernetes、Docker、MySQL、Redis。
- **工程实践：**单元测试、CI/CD、可观测性。

## 专业奖项
- 国家奖学金 · 前 5% · 2022
- 全国大学生数学建模竞赛 · 省级一等奖 · 2023`;
    const RS_MODULES = [
      {name: "教育背景", variants: [
        {name: "学校 · 专业 · 时间", body: "### 学校名称 | 专业 · 学历 | 入学 — 毕业\nGPA / 排名 / 核心课程\n`课程一` `课程二` `课程三`"},
        {name: "学术方向 · 成果", body: "### 学校名称 · 研究方向 | 入学 — 毕业\n1. 研究课题与个人贡献。\n2. 论文、竞赛或学术成果。"},
      ]},
      {name: "工作经历", variants: [
        {name: "职责 · 行动 · 结果", body: "### 公司名称 | 岗位名称 | 开始 — 结束\n**职责范围：**业务规模与负责边界。\n- **关键行动：**设计方案、技术取舍与推进过程。\n- **业务结果：**可核验的交付成果与改进。"},
        {name: "技术标签 · 核心贡献", body: "### 公司名称 · 团队 | 开始 — 结束\n`岗位名称` `业务方向` `核心技术`\n- 主导的核心模块与工程实践。\n- 性能、稳定性或协作方面的改进。"},
      ]},
      {name: "项目经历", variants: [
        {name: "项目 · 角色 · 时间", body: "### 项目名称 | 核心开发者 | 开始 — 结束\n技术栈：`工具一` `工具二` `工具三`\n**项目简介：**项目解决的问题与使用场景。\n- **贡献：**你负责的设计与实现。\n- **成果：**项目的实际效果。"},
        {name: "方案拆解 · 编号成果", body: "### 项目名称 | 负责角色 | 开始 — 结束\n**项目概述：**目标与关键约束。\n1. 架构设计与技术选型。\n2. 核心难点及解决方案。\n3. 交付结果与验证方式。"},
      ]},
      {name: "专业技能", variants: [
        {name: "分类要点", body: "- **编程语言：**填写熟悉的语言与能力。\n- **框架工具：**填写实际使用过的框架。\n- **工程实践：**填写协作与交付经验。"},
        {name: "技能标签 · 能力说明", body: "`Java` `MySQL` `Redis` `工程实践`\n结合具体场景说明掌握深度，避免只列工具名称。"},
      ]},
      {name: "专业奖项", variants: [
        {name: "逐项列举", body: "- 2024 · 奖项名称 · 颁发单位\n- 2023 · 奖学金 / 荣誉称号"},
        {name: "奖项 · 机构 · 时间", body: "### 奖项名称 | 颁发机构 | 获奖时间\n简述评选范围与获奖贡献。"},
      ]},
    ];

    let studioDocs = {activeId: "", items: []};
    let studioActiveId = "";
    let studioLines = [];
    let studioMode = "simple";
    let studioLineSeq = 0;
    let studioHistoryPast = [];
    let studioHistoryFuture = [];
    let studioHistoryCurrent = "";
    let studioHistoryPending = false;
    let studioHistoryTimer = 0;
    let studioZoom = 1;
    let studioAutoZoom = true;
    let studioZoomFrame = 0;
    let studioRenderTimer = 0;
    let studioPaperEditTimer = 0;
    let studioPaperCaret = null;
    let studioPaperEditingId = "";
    let studioLineMenu = null;
    let studioLineMenuDismiss = null;
    let studioRenderFrame = 0;
    let studioSelectedLineId = "";
    let studioPictureSelection = "";
    let studioPendingImageKind = "证件照";
    let studioPagesData = [];
    let studioResizeObserver = null;
    let studioPrintCssPromise = null;
    let studioEditorOpen = true;
    let studioLibraryOpen = true;
    let studioCustomStyle = null;
    let studioAddButton = null;
    let studioSelectionTools = null;
    let studioSelectionTimer = 0;
    let studioSelectionRange = null;

    /* ── 基础工具 ── */
    function escapeStudioHtml(value) {
      return String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
      })[character]);
    }
    function newStudioId() {
      if (window.crypto && typeof window.crypto.randomUUID === "function") return window.crypto.randomUUID();
      return `l${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    }
    function clampStudioNumber(value, fallback, low, high) {
      const number = Number(value);
      if (!Number.isFinite(number)) return fallback;
      return Math.max(low, Math.min(high, number));
    }
    function studioTimestamp() {
      const now = new Date();
      const pad = value => String(value).padStart(2, "0");
      return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}`;
    }
    function templateMeta(id) {
      return RS_TEMPLATES.find(item => item.id === id) || RS_TEMPLATES[0];
    }
    function cloneStudioTypes(types) {
      const result = {};
      for (const kind of RS_TYPE_KINDS) {
        const source = types && types[kind] ? types[kind] : RS_DEFAULT_TYPES[kind];
        result[kind] = {size: Number(source.size), before: Number(source.before), after: Number(source.after)};
      }
      return result;
    }
    function defaultStudioSettings(templateId = "classic") {
      const template = templateMeta(templateId);
      return {
        template: template.id,
        headerAlign: "template",
        accent: template.color,
        color: "#171717",
        font: "sans",
        lineHeight: 1.5,
        top: 31,
        bottom: 28,
        left: 42,
        right: 42,
        customCss: "",
        types: cloneStudioTypes(RS_DEFAULT_TYPES),
      };
    }
    function normalizeStudioSettings(raw, templateId = "classic") {
      const source = raw && typeof raw === "object" ? raw : {};
      const template = templateMeta(source.template || templateId).id;
      const settings = defaultStudioSettings(template);
      settings.headerAlign = ["template", "left", "center"].includes(source.headerAlign) ? source.headerAlign : "template";
      settings.color = /^#[0-9a-f]{6}$/i.test(source.color || "") ? source.color : "#171717";
      settings.accent = /^#[0-9a-f]{6}$/i.test(source.accent || "") ? source.accent : templateMeta(template).color;
      settings.font = ["sans", "serif"].includes(source.font) ? source.font : "sans";
      settings.lineHeight = clampStudioNumber(source.lineHeight, 1.5, 1.1, 2.2);
      settings.top = clampStudioNumber(source.top, 31, 12, 150);
      settings.bottom = clampStudioNumber(source.bottom, 28, 12, 150);
      settings.left = clampStudioNumber(source.left, 42, 12, 150);
      settings.right = clampStudioNumber(source.right, 42, 12, 150);
      settings.customCss = typeof source.customCss === "string" ? source.customCss.slice(0, 20000) : "";
      settings.types = cloneStudioTypes(source.types || {});
      return settings;
    }
    function settingsFor(doc) {
      return normalizeStudioSettings(doc?.settings, doc?.settings?.template || "classic");
    }
    function activeStudioDoc() {
      return studioDocs.items.find(item => item.id === studioActiveId) || null;
    }
    function fontStackFor(settings) {
      return settings.font === "serif"
        ? '"Noto Serif SC", "Source Han Serif SC", Georgia, "Microsoft YaHei", serif'
        : '"Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif';
    }
    function headerAlignFor(settings) {
      if (settings.headerAlign === "left" || settings.headerAlign === "center") return settings.headerAlign;
      return ["blueprint", "tagline", "qinglan"].includes(settings.template) ? "left" : "center";
    }
    function paperStyle(settings) {
      return [
        `width:${RS_PAGE.width}px`,
        `height:${RS_PAGE.height}px`,
        "box-sizing:border-box",
        `padding:${settings.top}px ${settings.right}px ${settings.bottom}px ${settings.left}px`,
        `--rs-accent:${settings.accent}`,
        `--rs-color:${settings.color}`,
        `--rs-line-height:${settings.lineHeight}`,
        `--rs-font:${fontStackFor(settings)}`,
        `font-family:${fontStackFor(settings)}`,
        `color:${settings.color}`,
        `line-height:${settings.lineHeight}`,
        "position:relative",
        "overflow:hidden",
        "background:#fff",
        "transform-origin:top left",
      ].join(";") + ";";
    }
    function rowStyle(line, settings, continued = false) {
      const type = settings.types[line.kind] || settings.types.text;
      return [
        `font-size:${type.size}px`,
        `padding-top:${continued ? 0 : type.before}px`,
        `padding-bottom:${type.after}px`,
        `line-height:${settings.lineHeight}`,
      ].join(";") + ";";
    }

    /* ── markdown 行模型 ── */
    function parseStudioLines(markdown, previous = []) {
      const parsed = [];
      for (const raw of (markdown || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n")) {
        if (!raw.trim()) { parsed.push({kind: "blank", text: ""}); continue; }
        let match = /^(#{1,6})\s+(.*)$/.exec(raw);
        if (match) {
          parsed.push({kind: ["name", "section", "entry", "h4", "h5", "h6"][match[1].length - 1], text: match[2].trim()});
          continue;
        }
        match = /^[-*]\s+(.*)$/.exec(raw);
        if (match) { parsed.push({kind: "bullet", text: match[1].trim()}); continue; }
        match = /^(\d+)[.)]\s+(.*)$/.exec(raw);
        if (match) { parsed.push({kind: "ordered", text: match[2].trim(), order: Math.max(1, parseInt(match[1], 10) || 1)}); continue; }
        parsed.push({kind: "text", text: raw.trim()});
      }
      parsed.forEach((line, index) => {
        const prior = previous[index];
        line.id = prior && prior.kind === line.kind && prior.text === line.text && prior.id ? prior.id : newStudioId();
      });
      return parsed;
    }
    function renumberStudioOrdered(lines) {
      let order = 0;
      for (const line of lines) {
        if (line.kind === "ordered") { order += 1; line.order = order; }
        else order = 0;
      }
    }
    function serializeStudioLines(lines) {
      renumberStudioOrdered(lines);
      const rows = [];
      for (const line of lines) {
        if (line.kind === "blank") { rows.push(""); continue; }
        if (line.kind === "ordered") { rows.push(`${line.order || 1}. ${line.text}`); continue; }
        rows.push(`${RS_LINE_PREFIX[line.kind] || ""}${line.text}`);
      }
      return rows.join("\n").replace(/\n{3,}/g, "\n\n").replace(/^\n+|\n+$/g, "");
    }
    function linesToStudioMarkdown(lines) {
      if (!Array.isArray(lines)) return "";
      return serializeStudioLines(lines.map(line => ({
        kind: RS_KIND_LABEL[line?.kind] !== undefined || line?.kind === "blank" ? line.kind : "text",
        text: String(line?.text ?? ""),
        order: Number(line?.order) || 1,
        id: newStudioId(),
      })));
    }
    function markContactLine(lines) {
      let previous = "";
      let found = false;
      for (const line of lines) {
        line.isContact = false;
        if (line.kind === "blank") continue;
        if (!found && line.kind === "text" && previous === "name") { line.isContact = true; found = true; }
        previous = line.kind;
      }
    }
    function visibleStudioText(text) {
      return String(text || "")
        .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
        .replace(/<\/?u>/g, "")
        .replace(/[`*~]/g, "");
    }

    /* ── 内联格式与行 HTML ── */
    function inlineHtml(text) {
      let source = escapeStudioHtml(text);
      const tokens = [];
      const keep = fragment => {
        tokens.push(fragment);
        return `\ue000${tokens.length - 1}\ue001`;
      };
      source = source.replace(/`([^`\n]+)`/g, (_, code) => keep(`<code>${code}</code>`));
      source = source.replace(/&lt;u&gt;(.*?)&lt;\/u&gt;/g, (_, inner) => keep(`<u>${inner}</u>`));
      source = source.replace(/~~([^~\n]+)~~/g, "<s>$1</s>");
      source = source.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
      source = source.replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g, "<em>$1</em>");
      source = source.replace(/\[([^\]\n]+)\]\(([^)\s]+)\)/g, (match, label, href) => {
        if (!/^(https?:\/\/|mailto:)/i.test(href) || /[\s<>"']/.test(href)) return match;
        return keep(`<a href="${href}" target="_blank" rel="noopener noreferrer">${label}</a>`);
      });
      return source.replace(/\ue000(\d+)\ue001/g, (match, index) => tokens[Number(index)] ?? match);
    }
    function nodeToStudioMarkdown(node) {
      if (node.nodeType === Node.TEXT_NODE) return (node.nodeValue || "").replace(/\u00a0/g, " ");
      if (!(node instanceof HTMLElement)) return "";
      if (node.tagName === "BR") return "";
      const inner = Array.from(node.childNodes).map(nodeToStudioMarkdown).join("");
      switch (node.tagName) {
        case "B":
        case "STRONG": return inner.trim() ? `**${inner}**` : inner;
        case "I":
        case "EM": return inner.trim() ? `*${inner}*` : inner;
        case "U": return inner.trim() ? `<u>${inner}</u>` : inner;
        case "S":
        case "STRIKE":
        case "DEL": return inner.trim() ? `~~${inner}~~` : inner;
        case "CODE": return inner.trim() ? `\`${inner}\`` : inner;
        case "A": {
          const href = node.getAttribute("href") || "";
          return /^(https?:\/\/|mailto:)/i.test(href) ? `[${inner}](${href})` : inner;
        }
        default: return inner;
      }
    }
    function editableStudioMarkdown(editable) {
      const cells = editable.querySelectorAll(":scope > .rs-edit-cell");
      if (cells.length) {
        return Array.from(cells).map(cell => nodeToStudioMarkdown(cell).replace(/\n$/, "")).join(" | ");
      }
      return nodeToStudioMarkdown(editable).replace(/\n$/, "");
    }
    function paperLineHtml(line, text = line.text) {
      if (line.kind === "entry" && text.includes(" | ")) {
        return text.split(" | ").map((cell, index, all) =>
          `<span class="rs-entry-cell${index === all.length - 1 ? " is-last" : ""}">${inlineHtml(cell) || "<br>"}</span>`
        ).join("");
      }
      const inner = inlineHtml(text) || "<br>";
      if (line.kind === "section") {
        return `<span class="rs-ink" data-title="${escapeStudioHtml(text)}">${inner}</span>`;
      }
      return `<span class="rs-ink">${inner}</span>`;
    }
    function editorLineHtml(line) {
      if (line.kind === "entry") {
        const fields = line.text.split(" | ");
        return fields.map((cell, index) => {
          const placeholder = index === 0 ? "左侧内容" : index === fields.length - 1 ? "右侧内容" : "中间内容";
          return `<span class="rs-edit-cell" data-placeholder="${placeholder}">${inlineHtml(cell) || "<br>"}</span>`;
        }).join("");
      }
      return inlineHtml(line.text);
    }

    /* ── 文档库 ── */
    function sanitizeStudioPicture(raw) {
      if (!raw || typeof raw !== "object") return null;
      const src = typeof raw.src === "string" ? raw.src : "";
      if (!/^data:image\/(png|jpeg|webp);base64,[a-z\d+/=]+$/i.test(src) || src.length > 2_200_000) return null;
      return {
        id: newStudioId(),
        src,
        label: String(raw.label || "图片").slice(0, 30),
        x: clampStudioNumber(raw.x, 42, 0, 700),
        y: clampStudioNumber(raw.y, 36, 0, 1000),
        w: clampStudioNumber(raw.w, 80, 24, 300),
        h: clampStudioNumber(raw.h, 80, 24, 300),
        page: Math.floor(clampStudioNumber(raw.page, 0, 0, 500)),
      };
    }
    function normalizeStudioDoc(raw) {
      if (!raw || typeof raw !== "object") return null;
      const rawSettings = raw.settings && typeof raw.settings === "object" ? raw.settings : {};
      const template = templateMeta(rawSettings.template || raw.template || "classic").id;
      let markdown = typeof raw.markdown === "string" ? raw.markdown : "";
      if (!markdown && Array.isArray(raw.lines)) markdown = linesToStudioMarkdown(raw.lines);
      if (typeof raw.markdown !== "string" && !Array.isArray(raw.lines)) return null;
      const settings = normalizeStudioSettings(rawSettings, template);
      if (raw.version !== 2 || !rawSettings.types) {
        Object.assign(settings, {lineHeight: 1.5, top: 31, bottom: 28, left: 42, right: 42});
        settings.types = cloneStudioTypes(RS_DEFAULT_TYPES);
      } else if (raw.version < 3) {
        for (const kind of RS_TYPE_KINDS) {
          const size = settings.types[kind].size;
          settings.types[kind].size = Math.abs(size - RS_LEGACY_TYPE_SIZES[kind]) < 0.01
            ? RS_DEFAULT_TYPES[kind].size
            : Math.round(Math.min(300, size * 1.08) * 2) / 2;
        }
      }
      if (raw.version < 3 && settings.template === "tagline" && settings.accent.toLowerCase() === "#171717") {
        settings.accent = "#23624a";
      }
      return {
        id: String(raw.id || newStudioId()),
        version: 3,
        name: String(raw.name || "我的简历").slice(0, 60),
        markdown,
        settings,
        pictures: (Array.isArray(raw.pictures) ? raw.pictures : []).slice(0, 10).map(sanitizeStudioPicture).filter(Boolean),
        updatedAt: String(raw.updatedAt || studioTimestamp()),
      };
    }
    function loadStudioDocs() {
      let raw = null;
      try { raw = JSON.parse(localStorage.getItem(STUDIO_DOCS_KEY) || "null"); } catch (_error) { raw = null; }
      if (!raw || !Array.isArray(raw.items) || !raw.items.length) {
        try { raw = JSON.parse(localStorage.getItem(STUDIO_LEGACY_KEY) || "null"); } catch (_error) { raw = null; }
      }
      if (raw && Array.isArray(raw.items)) {
        const items = raw.items.map(normalizeStudioDoc).filter(Boolean);
        if (items.length) {
          studioDocs = {activeId: String(raw.activeId || ""), items};
          if (!studioDocs.items.some(item => item.id === studioDocs.activeId)) studioDocs.activeId = studioDocs.items[0].id;
          saveStudioDocs();
          return;
        }
      }
      studioDocs = {activeId: "", items: []};
    }
    function saveStudioDocs() {
      try {
        localStorage.setItem(STUDIO_DOCS_KEY, JSON.stringify(studioDocs));
        return true;
      } catch (error) {
        studioNotify(error.message || "简历保存失败：浏览器存储不可用。", "保存失败", "is-error");
        return false;
      }
    }
    function createStudioDoc(name, markdown, options = {}) {
      const template = options.template || "classic";
      const doc = {
        id: newStudioId(),
        version: 3,
        name: name || "我的简历",
        markdown: typeof markdown === "string" ? markdown : RS_BLANK_MARKDOWN,
        settings: defaultStudioSettings(template),
        pictures: [],
        updatedAt: studioTimestamp(),
      };
      if (options.pictures) doc.pictures = options.pictures;
      studioDocs.items.push(doc);
      studioDocs.activeId = doc.id;
      saveStudioDocs();
      openStudioDoc(doc.id);
      return doc;
    }
    function uniqueStudioName(base) {
      const names = new Set(studioDocs.items.map(item => item.name));
      if (!names.has(base)) return base;
      let index = 2;
      while (names.has(`${base} ${index}`)) index += 1;
      return `${base} ${index}`;
    }
    function openStudioDoc(id) {
      studioActiveId = id;
      studioDocs.activeId = id;
      saveStudioDocs();
      const doc = activeStudioDoc();
      studioLines = doc ? parseStudioLines(doc.markdown) : [];
      markContactLine(studioLines);
      studioSelectedLineId = "";
      studioPictureSelection = "";
      closeStudioLineMenu();
      hideStudioSelectionTools();
      studioDocMenu.hidden = true;
      studioDocToggle.setAttribute("aria-expanded", "false");
      renderStudioGallery();
      syncStudioSettingsControls();
      applyStudioCustomCss();
      renderStudioEditor();
      syncStudioSaved();
      resetStudioHistory();
      renderStudioPages();
      requestAnimationFrame(() => {
        syncStudioZoom();
        studioWorkspace.scrollTop = 0;
      });
    }

    /* ── 历史 ── */
    function studioSnapshot() {
      const doc = activeStudioDoc();
      return doc ? JSON.stringify({name: doc.name, markdown: doc.markdown, settings: doc.settings, pictures: doc.pictures}) : "";
    }
    function resetStudioHistory() {
      clearTimeout(studioHistoryTimer);
      studioHistoryPast = [];
      studioHistoryFuture = [];
      studioHistoryPending = false;
      studioHistoryCurrent = studioSnapshot();
      syncStudioHistoryButtons();
    }
    function commitStudioHistory() {
      const snapshot = studioSnapshot();
      studioHistoryPending = false;
      if (!snapshot || snapshot === studioHistoryCurrent) { syncStudioHistoryButtons(); return false; }
      studioHistoryPast.push(studioHistoryCurrent);
      if (studioHistoryPast.length > 60) studioHistoryPast.shift();
      studioHistoryCurrent = snapshot;
      studioHistoryFuture = [];
      syncStudioHistoryButtons();
      return true;
    }
    function pushStudioHistory() {
      clearTimeout(studioHistoryTimer);
      studioHistoryPending = studioSnapshot() !== studioHistoryCurrent;
      syncStudioHistoryButtons();
      studioHistoryTimer = setTimeout(commitStudioHistory, 500);
    }
    function applyStudioSnapshot(snapshot) {
      const state = JSON.parse(snapshot);
      const doc = activeStudioDoc();
      if (!doc) return;
      doc.name = state.name;
      doc.markdown = state.markdown;
      doc.settings = normalizeStudioSettings(state.settings, state.settings?.template || doc.settings?.template);
      doc.pictures = Array.isArray(state.pictures) ? state.pictures.map(sanitizeStudioPicture).filter(Boolean) : [];
      doc.updatedAt = studioTimestamp();
      saveStudioDocs();
      studioLines = parseStudioLines(doc.markdown, studioLines);
      markContactLine(studioLines);
      studioDocName.value = doc.name;
      studioSelectedLineId = "";
      studioPictureSelection = "";
      studioHistoryCurrent = snapshot;
      studioHistoryPending = false;
      syncStudioSettingsControls();
      renderStudioGallery();
      applyStudioCustomCss();
      renderStudioEditor();
      syncStudioSaved();
      renderStudioPages();
    }
    function undoStudio() {
      clearTimeout(studioHistoryTimer);
      studioHistoryPending = false;
      const pending = studioSnapshot();
      if (pending && pending !== studioHistoryCurrent) {
        studioHistoryPast.push(studioHistoryCurrent);
        studioHistoryCurrent = pending;
        studioHistoryFuture = [];
      }
      if (!studioHistoryPast.length) { syncStudioHistoryButtons(); return; }
      const current = studioSnapshot();
      const snapshot = studioHistoryPast.pop();
      if (current) studioHistoryFuture.push(current);
      applyStudioSnapshot(snapshot);
      syncStudioHistoryButtons();
    }
    function redoStudio() {
      clearTimeout(studioHistoryTimer);
      studioHistoryPending = false;
      if (!studioHistoryFuture.length) { commitStudioHistory(); return; }
      const current = studioSnapshot();
      const snapshot = studioHistoryFuture.pop();
      if (current) studioHistoryPast.push(current);
      applyStudioSnapshot(snapshot);
      syncStudioHistoryButtons();
    }
    function syncStudioHistoryButtons() {
      studioUndoButton.disabled = !studioHistoryPast.length && !studioHistoryPending;
      studioRedoButton.disabled = !studioHistoryFuture.length;
    }
    function bindStudioHistoryKeys(element) {
      element.addEventListener("keydown", event => {
        if (!(event.ctrlKey || event.metaKey)) return;
        const key = event.key.toLowerCase();
        if (key === "z" && !event.shiftKey) { event.preventDefault(); undoStudio(); }
        else if (key === "y" || (key === "z" && event.shiftKey)) { event.preventDefault(); redoStudio(); }
      });
    }

    /* ── 状态同步 ── */
    function syncStudioSaved() {
      const doc = activeStudioDoc();
      studioSavedState.textContent = doc ? "已保存" : "未保存";
      studioSavedState.title = doc ? `最近保存：${doc.updatedAt || "—"}` : "";
      if (document.activeElement !== studioDocName) studioDocName.value = doc ? doc.name : "";
      studioDocMenuCount.textContent = String(studioDocs.items.length);
      document.querySelector("#studioDocCount").textContent = String(studioDocs.items.length);
      syncStudioStats();
    }
    function syncStudioStats() {
      const filled = studioLines.filter(line => line.kind !== "blank");
      const text = filled.map(line => visibleStudioText(line.text)).join("").replace(/\s/g, "");
      const sections = filled.filter(line => line.kind === "section").length;
      studioDocStats.textContent = text.length ? `${Array.from(text).length} 字 · ${sections} 个板块` : "0 字";
    }
    function activeStudioDensity(settings) {
      for (const [id, preset] of Object.entries(RS_DENSITIES)) {
        const applied = applyStudioDensityTo(settings, id);
        const sameTypes = RS_TYPE_KINDS.every(kind =>
          applied.types[kind].before === settings.types[kind].before &&
          applied.types[kind].after === settings.types[kind].after);
        if (applied.lineHeight === settings.lineHeight && applied.top === settings.top &&
          applied.bottom === settings.bottom && sameTypes) return id;
      }
      return "custom";
    }
    function applyStudioDensityTo(settings, id) {
      const preset = RS_DENSITIES[id];
      if (!preset) return settings;
      const types = {};
      for (const kind of RS_TYPE_KINDS) {
        types[kind] = {
          ...settings.types[kind],
          before: Math.round(RS_DEFAULT_TYPES[kind].before * preset.factor * 2) / 2,
          after: Math.round(RS_DEFAULT_TYPES[kind].after * preset.factor * 2) / 2,
        };
      }
      return {...settings, types, lineHeight: preset.lineHeight, top: preset.top, bottom: preset.bottom};
    }
    function syncStudioSettingsControls() {
      const doc = activeStudioDoc();
      const settings = settingsFor(doc);
      studioColor.value = settings.color;
      studioAccent.value = settings.accent;
      studioMarginTop.value = String(Math.round(settings.top));
      studioMarginLeft.value = String(Math.round(settings.left));
      studioFont.value = settings.font;
      const density = activeStudioDensity(settings);
      studioDensity.value = density;
      for (const card of studioTemplateGallery.querySelectorAll(".rs-template-card")) {
        const active = card.dataset.tpl === settings.template;
        card.classList.toggle("active", active);
        const check = card.querySelector(".rs-template-check");
        if (check) check.hidden = !active;
      }
    }

    /* ── 设置变更 ── */
    function applyStudioSettings(patch, group = "") {
      const doc = activeStudioDoc();
      if (!doc) return;
      const current = settingsFor(doc);
      const merged = {...current, ...patch};
      if (patch.types) {
        merged.types = {};
        for (const kind of RS_TYPE_KINDS) {
          merged.types[kind] = {...current.types[kind], ...(patch.types[kind] || {})};
        }
      }
      doc.settings = normalizeStudioSettings(merged, merged.template);
      doc.updatedAt = studioTimestamp();
      saveStudioDocs();
      syncStudioSettingsControls();
      syncStudioSaved();
      applyStudioCustomCss();
      pushStudioHistory();
      if (studioMode === "simple") renderStudioEditor();
      renderStudioPages();
      if (group !== "type") scheduleStudioZoomSync();
    }
    function applyStudioSettingsFromDom() {
      const doc = activeStudioDoc();
      if (!doc) return;
      applyStudioSettings({
        color: studioColor.value,
        accent: studioAccent.value,
        font: studioFont.value,
        top: Number(studioMarginTop.value),
        bottom: Number(studioMarginTop.value),
        left: Number(studioMarginLeft.value),
        right: Number(studioMarginLeft.value),
      });
    }

    /* ── 行编辑 ── */
    function updateStudioLineText(line, text) {
      if (line.text === text) return;
      line.text = text;
      const doc = activeStudioDoc();
      if (!doc) return;
      doc.markdown = serializeStudioLines(studioLines);
      doc.updatedAt = studioTimestamp();
      saveStudioDocs();
      syncStudioSaved();
      pushStudioHistory();
      scheduleStudioRender();
    }
    function persistStudioLines(options = {}) {
      const doc = activeStudioDoc();
      if (!doc) return;
      renumberStudioOrdered(studioLines);
      markContactLine(studioLines);
      doc.markdown = serializeStudioLines(studioLines);
      doc.updatedAt = studioTimestamp();
      saveStudioDocs();
      syncStudioSaved();
      pushStudioHistory();
      if (options.renderEditor !== false) renderStudioEditor();
      renderStudioPages();
      if (options.focus) requestAnimationFrame(() => focusStudioLine(options.focus, options.atEnd));
    }
    function setStudioLineKind(line, kind) {
      closeStudioLineMenu();
      if (!line || line.kind === kind) return;
      line.kind = kind;
      persistStudioLines({renderEditor: true, focus: line, atEnd: true});
    }
    function studioGroupEnd(lines, start) {
      const kind = lines[start]?.kind;
      if (kind !== "section" && kind !== "entry") return start + 1;
      let end = start + 1;
      while (end < lines.length) {
        const nextKind = lines[end].kind;
        if (nextKind === "section" || nextKind === "name") break;
        if (kind === "entry" && nextKind === "entry") break;
        end += 1;
      }
      return end;
    }
    function studioBlockRange(lines, index) {
      let start = -1;
      for (let cursor = 0; cursor < index; cursor += 1) {
        if (lines[cursor].kind === "section") start = cursor;
      }
      if (lines[index]?.kind === "section") start = index;
      if (start >= 0) return {start, end: studioGroupEnd(lines, start)};
      const firstSection = lines.findIndex(item => item.kind === "section");
      return {start: 0, end: firstSection < 0 ? lines.length : firstSection};
    }
    function moveStudioLine(line, delta) {
      closeStudioLineMenu();
      const start = studioLines.indexOf(line);
      if (start < 0) return;
      if (line.kind === "section") {
        const end = studioGroupEnd(studioLines, start);
        const group = studioLines.slice(start, end);
        if (delta < 0) {
          let previous = start - 1;
          while (previous >= 0 && studioLines[previous].kind === "blank") previous -= 1;
          if (previous < 0) return;
          const block = studioBlockRange(studioLines, previous);
          studioLines.splice(start, group.length);
          studioLines.splice(block.start, 0, ...group);
        } else {
          let next = end;
          while (next < studioLines.length && studioLines[next].kind === "blank") next += 1;
          if (next >= studioLines.length) return;
          const block = studioBlockRange(studioLines, next);
          const insert = block.end - group.length;
          studioLines.splice(start, group.length);
          studioLines.splice(Math.max(0, insert), 0, ...group);
        }
        persistStudioLines({renderEditor: true, focus: line});
        return;
      }
      if (line.kind === "entry") {
        const end = studioGroupEnd(studioLines, start);
        const group = studioLines.slice(start, end);
        const block = studioBlockRange(studioLines, start);
        if (delta < 0) {
          let previousEntry = -1;
          for (let cursor = block.start; cursor < start; cursor += 1) {
            if (studioLines[cursor].kind === "entry") previousEntry = cursor;
          }
          if (previousEntry < 0) return;
          studioLines.splice(start, group.length);
          studioLines.splice(previousEntry, 0, ...group);
        } else {
          let nextEntry = -1;
          for (let cursor = end; cursor < block.end; cursor += 1) {
            if (studioLines[cursor].kind === "entry") { nextEntry = cursor; break; }
          }
          if (nextEntry < 0) return;
          const nextEnd = studioGroupEnd(studioLines, nextEntry);
          studioLines.splice(start, group.length);
          studioLines.splice(Math.max(0, nextEnd - group.length), 0, ...group);
        }
        persistStudioLines({renderEditor: true, focus: line});
        return;
      }
      const filled = studioLines.filter(item => item.kind !== "blank");
      const swap = filled[filled.indexOf(line) + delta];
      if (!swap) return;
      const from = studioLines.indexOf(line);
      const to = studioLines.indexOf(swap);
      [studioLines[from], studioLines[to]] = [studioLines[to], studioLines[from]];
      persistStudioLines({renderEditor: true, focus: line, atEnd: true});
    }
    function deleteStudioLine(line) {
      closeStudioLineMenu();
      const index = studioLines.indexOf(line);
      if (index < 0) return;
      const filled = studioLines.filter(item => item.kind !== "blank");
      if (filled.length <= 1) {
        line.text = "";
        line.kind = "text";
        persistStudioLines({renderEditor: true, focus: line});
        return;
      }
      const previous = [...studioLines.slice(0, index)].reverse().find(item => item.kind !== "blank");
      studioLines.splice(index, 1);
      persistStudioLines({renderEditor: true, focus: previous || studioLines.find(item => item.kind !== "blank"), atEnd: true});
    }
    function commitStudioLines() {
      persistStudioLines({renderEditor: true});
    }
    function addStudioLineAfter(line, kind) {
      const next = {kind, text: "", id: newStudioId()};
      studioLines.splice(studioLines.indexOf(line) + 1, 0, next);
      persistStudioLines({renderEditor: true, focus: next});
    }
    function placeStudioCaretAtEnd(element) {
      const range = document.createRange();
      range.selectNodeContents(element);
      range.collapse(false);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
    function focusStudioLine(line, atEnd = false) {
      if (line && line.id) {
        const field = studioSimpleEditor.querySelector(`[data-line-id="${line.id}"]`);
        const editable = field?.querySelector("[contenteditable]");
        if (editable) {
          editable.focus();
          if (atEnd) placeStudioCaretAtEnd(editable);
          return;
        }
      }
      const fields = studioSimpleEditor.querySelectorAll("[contenteditable]");
      if (fields.length) fields[fields.length - 1].focus();
    }
    function selectStudioLine(id, scrollPaper = false) {
      studioSelectedLineId = id;
      studioSimpleEditor.querySelectorAll(".rs-edit-field").forEach(field => {
        field.classList.toggle("is-selected", field.dataset.lineId === id);
      });
      studioPages.querySelectorAll(".rs-flow-row").forEach(row => {
        row.classList.toggle("is-linked", row.dataset.lineId === id);
      });
      if (scrollPaper) scrollPaperToLine(id);
    }
    function scrollPaperToLine(id) {
      const row = studioPages.querySelector(`.rs-flow-row[data-line-id="${id}"]`);
      if (!row) return;
      const host = studioWorkspace.getBoundingClientRect();
      const rect = row.getBoundingClientRect();
      studioWorkspace.scrollTop += rect.top - host.top - host.height / 2 + rect.height / 2;
    }
    function focusStudioLineById(id) {
      if (!studioEditorOpen) toggleStudioEditor();
      if (studioMode !== "simple") setStudioMode("simple");
      requestAnimationFrame(() => {
        const field = studioSimpleEditor.querySelector(`[data-line-id="${id}"]`);
        const editable = field?.querySelector("[contenteditable]");
        if (!editable) return;
        editable.focus();
        selectStudioLine(id, false);
        const host = studioSimpleEditor.getBoundingClientRect();
        const rect = field.getBoundingClientRect();
        if (rect.top < host.top || rect.bottom > host.bottom) {
          studioSimpleEditor.scrollTop += rect.top - host.top - 40;
        }
      });
    }

    /* ── 编辑器渲染 ── */
    function buildStudioEmptyState() {
      const box = document.createElement("div");
      box.className = "rs-editor-empty";
      const title = document.createElement("strong");
      title.textContent = "这份简历还是空的";
      const hint = document.createElement("p");
      hint.textContent = "从右侧模板库拼接板块，或先写一行再逐步补充。";
      const add = document.createElement("button");
      add.type = "button";
      add.textContent = "添加第一行";
      add.addEventListener("click", () => {
        studioLines = [{kind: "name", text: "姓名", id: newStudioId()}];
        persistStudioLines({renderEditor: true, focus: studioLines[0]});
      });
      const sample = document.createElement("button");
      sample.type = "button";
      sample.className = "is-ghost";
      sample.textContent = "载入示例内容";
      sample.addEventListener("click", () => {
        studioLines = parseStudioLines(RS_DEMO);
        persistStudioLines({renderEditor: true, focus: studioLines.find(line => line.kind !== "blank")});
      });
      box.append(title, hint, add, sample);
      return box;
    }
    function ensureStudioAddButton() {
      if (studioAddButton) return studioAddButton;
      const button = document.createElement("button");
      button.id = "studioAddParagraph";
      button.type = "button";
      button.className = "rs-add-paragraph";
      button.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>添加一段内容';
      button.addEventListener("click", () => {
        const last = studioLines.filter(line => line.kind !== "blank").at(-1);
        const kind = last && (last.kind === "bullet" || last.kind === "ordered") ? last.kind : "text";
        const line = {kind, text: "", id: newStudioId()};
        studioLines.push(line);
        persistStudioLines({renderEditor: true, focus: line});
        requestAnimationFrame(() => { studioSimpleEditor.scrollTop = studioSimpleEditor.scrollHeight; });
      });
      studioAddButton = button;
      return button;
    }
    function renderStudioEditor() {
      closeStudioLineMenu();
      hideStudioSelectionTools();
      const doc = activeStudioDoc();
      studioSimpleEditor.replaceChildren();
      if (!doc) {
        studioMarkdownArea.value = "";
        syncStudioStats();
        return;
      }
      markContactLine(studioLines);
      const settings = settingsFor(doc);
      const alignment = headerAlignFor(settings);
      if (studioMode === "md") {
        studioMarkdownArea.value = serializeStudioLines(studioLines);
        syncStudioStats();
        return;
      }
      const filled = studioLines.filter(line => line.kind !== "blank");
      if (!filled.length) {
        studioSimpleEditor.appendChild(buildStudioEmptyState());
        syncStudioStats();
        return;
      }
      for (const line of studioLines) {
        if (line.kind === "blank") continue;
        if (!line.id) line.id = newStudioId();
        const type = settings.types[line.kind] || settings.types.text;
        const field = document.createElement("div");
        field.className = `rs-edit-field field-${line.kind}${line.isContact ? " field-contact" : ""}${line.id === studioSelectedLineId ? " is-selected" : ""}`;
        field.dataset.lineId = line.id;
        field.style.fontSize = `${type.size}px`;
        field.style.lineHeight = String(settings.lineHeight);
        field.style.marginTop = `${Math.min(type.before, 8)}px`;
        field.style.marginBottom = `${Math.min(type.after, 8)}px`;
        const gutter = document.createElement("span");
        gutter.className = "rs-gutter";
        gutter.textContent = "⋮";
        gutter.title = `类型：${RS_KIND_LABEL[line.kind]} · 点击切换或排序`;
        gutter.setAttribute("role", "button");
        gutter.setAttribute("tabindex", "0");
        gutter.setAttribute("aria-haspopup", "menu");
        gutter.setAttribute("aria-expanded", "false");
        gutter.setAttribute("aria-label", `${RS_KIND_LABEL[line.kind]}，打开行设置`);
        gutter.draggable = true;
        const editable = document.createElement("div");
        editable.setAttribute("contenteditable", "true");
        editable.setAttribute("role", "textbox");
        editable.setAttribute("aria-multiline", "true");
        editable.dataset.placeholder = RS_LINE_PLACEHOLDER[line.kind] || "内容";
        editable.innerHTML = editorLineHtml(line);
        editable.style.fontSize = `${type.size}px`;
        editable.style.lineHeight = String(settings.lineHeight);
        if (line.kind === "ordered") editable.dataset.order = String(line.order || 1);
        if (line.kind === "section") editable.style.color = settings.accent;
        if (line.kind === "name" || line.isContact) editable.style.textAlign = alignment;
        if (line.kind === "entry") editable.classList.add("rs-entry-editor");
        editable.addEventListener("focus", () => selectStudioLine(line.id, true));
        editable.addEventListener("click", event => {
          if (event.target.closest("a")) event.preventDefault();
          selectStudioLine(line.id, false);
        });
        let composing = false;
        editable.addEventListener("compositionstart", () => { composing = true; });
        editable.addEventListener("compositionend", () => {
          composing = false;
          updateStudioLineText(line, editableStudioMarkdown(editable));
        });
        editable.addEventListener("input", () => {
          if (!composing) updateStudioLineText(line, editableStudioMarkdown(editable));
        });
        editable.addEventListener("paste", event => {
          const text = (event.clipboardData || window.clipboardData)?.getData("text/plain") || "";
          const rows = text.replace(/\r/g, "").split("\n");
          if (rows.length <= 1) {
            event.preventDefault();
            document.execCommand("insertText", false, rows[0] || "");
            return;
          }
          event.preventDefault();
          const index = studioLines.indexOf(line);
          line.text = rows[0].trim();
          const listKind = line.kind === "bullet" || line.kind === "ordered" ? line.kind : "text";
          const extra = rows.slice(1).filter(row => row.trim()).map(row => ({kind: listKind, text: row.trim(), id: newStudioId()}));
          studioLines.splice(index + 1, 0, ...extra);
          persistStudioLines({renderEditor: true, focus: extra.at(-1) || line, atEnd: true});
        });
        editable.addEventListener("keydown", event => {
          if (event.isComposing) return;
          const key = event.key.toLowerCase();
          if ((event.ctrlKey || event.metaKey) && ["b", "i", "u"].includes(key)) {
            event.preventDefault();
            if (line.kind === "name" && key === "b") return;
            document.execCommand(key === "b" ? "bold" : key === "i" ? "italic" : "underline");
            updateStudioLineText(line, editableStudioMarkdown(editable));
            return;
          }
          if (event.key === "/" && !(editable.textContent || "").trim()) {
            event.preventDefault();
            openStudioLineMenu(line, field, gutter);
            return;
          }
          if (event.key === "Enter") {
            event.preventDefault();
            const isList = line.kind === "bullet" || line.kind === "ordered";
            if (isList && !(editable.textContent || "").trim()) {
              line.kind = "text";
              persistStudioLines({renderEditor: true, focus: line});
              return;
            }
            addStudioLineAfter(line, isList ? line.kind : "text");
            return;
          }
          if (event.key === "Backspace" && !(editable.textContent || "").trim() && window.getSelection()?.isCollapsed) {
            event.preventDefault();
            deleteStudioLine(line);
          }
        });
        gutter.addEventListener("click", event => {
          event.stopPropagation();
          if (studioLineMenu && studioLineMenu.dataset.lineId === line.id) closeStudioLineMenu();
          else openStudioLineMenu(line, field, gutter);
        });
        gutter.addEventListener("keydown", event => {
          if (event.key === "Enter" || event.key === " ") { event.preventDefault(); gutter.click(); }
        });
        gutter.addEventListener("dragstart", event => {
          event.dataTransfer.setData("text/x-rs-line", line.id);
          event.dataTransfer.effectAllowed = "move";
          field.classList.add("is-dragging");
        });
        gutter.addEventListener("dragend", () => {
          field.classList.remove("is-dragging");
          studioSimpleEditor.querySelectorAll(".is-drop-target").forEach(item => item.classList.remove("is-drop-target"));
        });
        field.addEventListener("dragover", event => {
          if (!event.dataTransfer.types.includes("text/x-rs-line")) return;
          event.preventDefault();
          field.classList.add("is-drop-target");
        });
        field.addEventListener("dragleave", event => {
          if (!field.contains(event.relatedTarget)) field.classList.remove("is-drop-target");
        });
        field.addEventListener("drop", event => {
          const id = event.dataTransfer.getData("text/x-rs-line");
          if (!id) return;
          event.preventDefault();
          field.classList.remove("is-drop-target");
          const source = studioLines.find(item => item.id === id);
          if (!source || source === line) return;
          const sourceStart = studioLines.indexOf(source);
          const sourceEnd = studioGroupEnd(studioLines, sourceStart);
          const targetIndex = studioLines.indexOf(line);
          if (targetIndex >= sourceStart && targetIndex < sourceEnd) return;
          const rect = field.getBoundingClientRect();
          const after = event.clientY > rect.top + rect.height / 2;
          let insertAt;
          if (source.kind === "section") {
            const block = studioBlockRange(studioLines, targetIndex);
            insertAt = after ? block.end : block.start;
          } else if (source.kind === "entry") {
            const block = studioBlockRange(studioLines, targetIndex);
            insertAt = Math.min(block.end, Math.max(block.start + 1, targetIndex + (after ? 1 : 0)));
          } else {
            insertAt = targetIndex + (after ? 1 : 0);
          }
          const group = studioLines.splice(sourceStart, sourceEnd - sourceStart);
          if (insertAt > sourceEnd) insertAt -= group.length;
          else if (insertAt > sourceStart) insertAt = sourceStart;
          studioLines.splice(insertAt, 0, ...group);
          persistStudioLines({renderEditor: true, focus: source});
        });
        bindStudioHistoryKeys(editable);
        field.append(gutter, editable);
        studioSimpleEditor.appendChild(field);
      }
      studioSimpleEditor.appendChild(ensureStudioAddButton());
      syncStudioStats();
    }

    /* ── 行设置菜单 ── */
    function closeStudioLineMenu() {
      if (studioLineMenuDismiss) {
        document.removeEventListener("pointerdown", studioLineMenuDismiss, true);
        studioLineMenuDismiss = null;
      }
      if (studioLineMenu) { studioLineMenu.remove(); studioLineMenu = null; }
      studioSimpleEditor.querySelectorAll('.rs-gutter[aria-expanded="true"]').forEach(gutter => gutter.setAttribute("aria-expanded", "false"));
    }
    function openStudioLineMenu(line, field, gutter) {
      closeStudioLineMenu();
      const menu = document.createElement("div");
      menu.className = "rs-line-menu";
      menu.dataset.lineId = line.id || "";
      menu.setAttribute("role", "menu");
      const title = document.createElement("div");
      title.className = "rs-line-menu-title";
      title.textContent = "行类型";
      menu.appendChild(title);
      for (const kind of ["name", "section", "entry", "h4", "h5", "h6", "bullet", "ordered", "text"]) {
        const button = document.createElement("button");
        button.type = "button";
        button.setAttribute("role", "menuitemradio");
        button.setAttribute("aria-checked", String(line.kind === kind));
        button.classList.toggle("is-active", line.kind === kind);
        const label = document.createElement("span");
        label.textContent = RS_KIND_LABEL[kind];
        const check = document.createElement("span");
        check.textContent = line.kind === kind ? "✓" : "";
        button.append(label, check);
        button.addEventListener("click", event => { event.stopPropagation(); setStudioLineKind(line, kind); });
        menu.appendChild(button);
      }
      const divider = document.createElement("div");
      divider.className = "rs-line-menu-divider";
      menu.appendChild(divider);
      for (const [label, action] of [
        ["上移一行", () => moveStudioLine(line, -1)],
        ["下移一行", () => moveStudioLine(line, 1)],
        ["插入板块内容", () => { closeStudioLineMenu(); studioTabModules.click(); openStudioPanelLibrary(true); }],
        ["删除此行", () => deleteStudioLine(line)],
      ]) {
        const button = document.createElement("button");
        button.type = "button";
        button.setAttribute("role", "menuitem");
        button.textContent = label;
        if (label === "删除此行") button.classList.add("is-danger");
        button.addEventListener("click", event => { event.stopPropagation(); action(); });
        menu.appendChild(button);
      }
      document.body.appendChild(menu);
      const rect = gutter.getBoundingClientRect();
      const estimatedHeight = menu.offsetHeight || 360;
      menu.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - 196))}px`;
      menu.style.top = rect.bottom + estimatedHeight + 8 > window.innerHeight
        ? `${Math.max(8, rect.top - estimatedHeight - 2)}px`
        : `${rect.bottom + 2}px`;
      studioLineMenu = menu;
      gutter.setAttribute("aria-expanded", "true");
      const dismiss = event => {
        if (menu.contains(event.target) || gutter.contains(event.target)) return;
        closeStudioLineMenu();
      };
      studioLineMenuDismiss = dismiss;
      setTimeout(() => {
        if (studioLineMenuDismiss === dismiss) document.addEventListener("pointerdown", dismiss, true);
      }, 0);
    }

    /* ── 选中文字格式栏 ── */
    function hideStudioSelectionTools() {
      if (studioSelectionTools) studioSelectionTools.hidden = true;
      studioSelectionRange = null;
    }
    function ensureStudioSelectionTools() {
      if (studioSelectionTools) return studioSelectionTools;
      const bar = document.createElement("div");
      bar.className = "rs-selection-tools";
      bar.hidden = true;
      for (const [command, label, title] of [
        ["bold", "B", "加粗"],
        ["italic", "I", "斜体"],
        ["underline", "U", "下划线"],
        ["strikeThrough", "S", "删除线"],
        ["link", "↗", "插入链接"],
      ]) {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.command = command;
        button.textContent = label;
        button.title = title;
        button.setAttribute("aria-label", title);
        button.addEventListener("pointerdown", event => event.preventDefault());
        button.addEventListener("click", () => {
          const editable = studioSelectionTools?.dataset.editable
            ? document.querySelector(`[data-line-id="${CSS.escape(studioSelectionTools.dataset.editable)}"] [contenteditable]`)
            : null;
          if (!editable) return;
          if (command === "link") {
            const saved = studioSelectionRange;
            const url = window.prompt("链接地址（https://… 或 mailto:…）", "https://");
            if (!url) return;
            if (!/^(https?:\/\/|mailto:)[^\s<>"']+$/i.test(url)) {
              studioNotify("链接需要以 https://、http:// 或 mailto: 开头。", "链接无效", "is-warning");
              return;
            }
            editable.focus();
            if (saved) {
              const selection = window.getSelection();
              selection.removeAllRanges();
              selection.addRange(saved);
            }
            document.execCommand("createLink", false, url);
            editable.querySelectorAll("a").forEach(anchor => {
              anchor.target = "_blank";
              anchor.rel = "noopener noreferrer";
            });
          } else {
            editable.focus();
            if (studioSelectionRange) {
              const selection = window.getSelection();
              selection.removeAllRanges();
              selection.addRange(studioSelectionRange);
            }
            document.execCommand(command);
          }
          const field = editable.closest(".rs-edit-field");
          const line = studioLines.find(item => item.id === field?.dataset.lineId);
          if (line) updateStudioLineText(line, editableStudioMarkdown(editable));
          hideStudioSelectionTools();
        });
        bar.appendChild(button);
      }
      document.body.appendChild(bar);
      studioSelectionTools = bar;
      return bar;
    }
    function refreshStudioSelectionTools() {
      clearTimeout(studioSelectionTimer);
      studioSelectionTimer = setTimeout(() => {
        const selection = window.getSelection();
        if (!selection || selection.isCollapsed || !selection.rangeCount) { hideStudioSelectionTools(); return; }
        const range = selection.getRangeAt(0);
        const anchor = range.commonAncestorContainer;
        const element = anchor.nodeType === Node.ELEMENT_NODE ? anchor : anchor.parentElement;
        const editable = element?.closest("#studioSimpleEditor [contenteditable]");
        if (!editable) { hideStudioSelectionTools(); return; }
        const rect = range.getBoundingClientRect();
        if (!rect.width && !rect.height) { hideStudioSelectionTools(); return; }
        const bar = ensureStudioSelectionTools();
        bar.hidden = false;
        bar.dataset.editable = editable.closest(".rs-edit-field")?.dataset.lineId || "";
        studioSelectionRange = range.cloneRange();
        const width = bar.offsetWidth || 180;
        bar.style.left = `${Math.max(8, Math.min(window.innerWidth - width - 8, rect.left + rect.width / 2 - width / 2))}px`;
        bar.style.top = `${Math.max(8, rect.top - 42)}px`;
      }, 30);
    }

    /* ── 排版弹窗 ── */
    function closeStudioModal() {
      studioModalRoot.hidden = true;
      studioModalRoot.replaceChildren();
    }
    function openStudioTypeModal() {
      const doc = activeStudioDoc();
      if (!doc) return;
      const settings = settingsFor(doc);
      const backdrop = document.createElement("div");
      backdrop.className = "rs-modal-backdrop";
      const panel = document.createElement("section");
      panel.className = "rs-modal-panel rs-type-panel";
      panel.setAttribute("role", "dialog");
      panel.setAttribute("aria-modal", "true");
      panel.setAttribute("aria-label", "间距与字号");
      const heading = document.createElement("div");
      heading.className = "rs-modal-heading";
      const title = document.createElement("div");
      const h2 = document.createElement("h2");
      h2.textContent = "让排版恰到好处";
      const p = document.createElement("p");
      p.textContent = "按内容类型调整上下间距和字号，单位 px；切换后自动保存。";
      title.append(h2, p);
      const close = document.createElement("button");
      close.type = "button";
      close.className = "rs-modal-close";
      close.setAttribute("aria-label", "关闭排版设置");
      close.textContent = "×";
      close.addEventListener("click", closeStudioModal);
      heading.append(title, close);
      panel.appendChild(heading);

      const alignRow = document.createElement("div");
      alignRow.className = "rs-header-align";
      const alignLabel = document.createElement("span");
      alignLabel.textContent = "表头对齐";
      alignRow.appendChild(alignLabel);
      const alignButtons = {};
      for (const [value, label] of [["template", "跟随模板"], ["left", "左对齐"], ["center", "居中"]]) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.classList.toggle("is-active", settings.headerAlign === value);
        button.addEventListener("click", () => {
          applyStudioSettings({headerAlign: value}, "type");
          Object.entries(alignButtons).forEach(([key, item]) => item.classList.toggle("is-active", key === value));
        });
        alignButtons[value] = button;
        alignRow.appendChild(button);
      }
      panel.appendChild(alignRow);

      const table = document.createElement("div");
      table.className = "rs-type-table";
      const head = document.createElement("div");
      head.className = "rs-type-row rs-type-head";
      for (const label of ["内容类型", "上间距", "下间距", "字号"]) {
        const cell = document.createElement("span");
        cell.textContent = label;
        head.appendChild(cell);
      }
      table.appendChild(head);
      const typeInput = (kind, field, min, max, step) => {
        const input = document.createElement("input");
        input.type = "number";
        input.min = String(min);
        input.max = String(max);
        input.step = String(step);
        input.value = String(settings.types[kind][field]);
        input.setAttribute("aria-label", `${RS_KIND_LABEL[kind]}${field === "before" ? "上间距" : field === "after" ? "下间距" : "字号"}`);
        input.addEventListener("input", () => {
          const value = clampStudioNumber(input.value, settings.types[kind][field], min, max);
          const types = {[kind]: {...settingsFor(activeStudioDoc()).types[kind], [field]: value}};
          applyStudioSettings({types}, "type");
        });
        return input;
      };
      for (const kind of RS_TYPE_KINDS) {
        const row = document.createElement("div");
        row.className = "rs-type-row";
        const name = document.createElement("strong");
        name.textContent = RS_KIND_LABEL[kind];
        row.append(name, typeInput(kind, "before", 0, 40, 0.5), typeInput(kind, "after", 0, 40, 0.5), typeInput(kind, "size", 1, 300, 1));
        table.appendChild(row);
      }
      panel.appendChild(table);

      const pageSettings = document.createElement("div");
      pageSettings.className = "rs-page-settings";
      const numberField = (label, key, min, max, step) => {
        const wrapper = document.createElement("label");
        const span = document.createElement("span");
        span.textContent = label;
        const input = document.createElement("input");
        input.type = "number";
        input.min = String(min);
        input.max = String(max);
        input.step = String(step);
        input.value = String(settings[key]);
        input.addEventListener("input", () => {
          applyStudioSettings({[key]: clampStudioNumber(input.value, settings[key], min, max)}, "type");
        });
        wrapper.append(span, input);
        return wrapper;
      };
      pageSettings.append(
        numberField("行距倍数", "lineHeight", 1.1, 2.2, 0.05),
        numberField("上页边距", "top", 12, 150, 1),
        numberField("下页边距", "bottom", 12, 150, 1),
        numberField("左页边距", "left", 12, 150, 1),
        numberField("右页边距", "right", 12, 150, 1),
      );
      const fontSetting = document.createElement("label");
      fontSetting.className = "rs-font-setting";
      const fontLabel = document.createElement("span");
      fontLabel.textContent = "字体";
      const fontSelect = document.createElement("select");
      for (const [value, label] of [["sans", "黑体"], ["serif", "宋体"]]) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = label;
        fontSelect.appendChild(option);
      }
      fontSelect.value = settings.font;
      fontSelect.addEventListener("change", () => {
        applyStudioSettings({font: fontSelect.value}, "type");
        document.fonts?.ready.then(() => renderStudioPages());
      });
      fontSetting.append(fontLabel, fontSelect);
      pageSettings.appendChild(fontSetting);
      panel.appendChild(pageSettings);
      const actions = document.createElement("div");
      actions.className = "rs-modal-actions";
      const reset = document.createElement("button");
      reset.type = "button";
      reset.className = "rs-modal-ghost";
      reset.textContent = "恢复当前模板默认";
      reset.title = "清除自定义 CSS 与排版设置，恢复当前模板默认值";
      reset.addEventListener("click", () => {
        applyStudioSettings(defaultStudioSettings(settings.template));
        closeStudioModal();
      });
      const done = document.createElement("button");
      done.type = "button";
      done.className = "rs-primary";
      done.textContent = "完成调整";
      done.addEventListener("click", closeStudioModal);
      actions.append(reset, done);
      panel.appendChild(actions);
      backdrop.addEventListener("pointerdown", event => { if (event.target === backdrop) closeStudioModal(); });
      backdrop.appendChild(panel);
      studioModalRoot.replaceChildren(backdrop);
      studioModalRoot.hidden = false;
    }
    function openStudioCssModal() {
      const doc = activeStudioDoc();
      if (!doc) return;
      const settings = settingsFor(doc);
      const backdrop = document.createElement("div");
      backdrop.className = "rs-modal-backdrop";
      const panel = document.createElement("section");
      panel.className = "rs-modal-panel rs-css-panel";
      panel.setAttribute("role", "dialog");
      panel.setAttribute("aria-modal", "true");
      panel.setAttribute("aria-label", "自定义 CSS");
      const heading = document.createElement("div");
      heading.className = "rs-modal-heading";
      const title = document.createElement("div");
      const h2 = document.createElement("h2");
      h2.textContent = "自定义 CSS";
      const p = document.createElement("p");
      p.textContent = "仅作用于简历，预览与 PDF 同步。支持普通选择器，不支持外部资源或 @ 规则。";
      title.append(h2, p);
      const close = document.createElement("button");
      close.type = "button";
      close.className = "rs-modal-close";
      close.textContent = "×";
      close.setAttribute("aria-label", "关闭 CSS 编辑");
      close.addEventListener("click", closeStudioModal);
      heading.append(title, close);
      const hint = document.createElement("p");
      hint.className = "rs-css-hint";
      hint.textContent = ".rs-row-name 姓名 · .rs-row-section 板块标题 · .rs-row-text 正文 · code 标签。覆盖字号可加 !important。";
      const area = document.createElement("textarea");
      area.className = "rs-css-editor";
      area.spellcheck = false;
      area.maxLength = 20000;
      area.value = settings.customCss;
      area.placeholder = "code { border-radius: 4px; padding: 1px 5px; }\n\n.rs-row-section { letter-spacing: 1px; }";
      const error = document.createElement("p");
      error.className = "rs-css-error";
      error.hidden = true;
      const actions = document.createElement("div");
      actions.className = "rs-modal-actions";
      const reset = document.createElement("button");
      reset.type = "button";
      reset.textContent = "重置样式";
      reset.addEventListener("click", () => {
        area.value = "";
        applyStudioSettings({customCss: ""});
        closeStudioModal();
      });
      const apply = document.createElement("button");
      apply.type = "button";
      apply.className = "rs-primary";
      apply.textContent = "应用样式";
      apply.addEventListener("click", () => {
        try {
          compileStudioCss(area.value);
          applyStudioSettings({customCss: area.value});
          closeStudioModal();
        } catch (err) {
          error.textContent = err.message;
          error.hidden = false;
        }
      });
      actions.append(reset, apply);
      panel.append(heading, hint, area, error, actions);
      backdrop.addEventListener("pointerdown", event => { if (event.target === backdrop) closeStudioModal(); });
      backdrop.appendChild(panel);
      studioModalRoot.replaceChildren(backdrop);
      studioModalRoot.hidden = false;
      area.focus();
    }
    function compileStudioCss(source) {
      if (!source.trim()) return "";
      if (source.length > 20000 || /\\|@|url\s*\(|image-set\s*\(/i.test(source)) {
        throw new Error("请使用普通 CSS 规则，不支持外部资源、转义或 @ 规则。");
      }
      if (typeof CSSStyleSheet !== "function") throw new Error("当前浏览器不支持 CSS 校验。");
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(source);
      if (!sheet.cssRules.length) throw new Error("没有找到有效的 CSS 规则，请检查大括号和属性。");
      const scope = ":is(.rs-paper, .rs-measure-host)";
      return Array.from(sheet.cssRules).map(rule => {
        if (!(rule instanceof CSSStyleRule) || !rule.style.length) {
          throw new Error("请检查 CSS 选择器和属性，例如 code { color: #0756a5; }。");
        }
        return `${scope} :is(${rule.selectorText}) { ${rule.style.cssText} }`;
      }).join("\n");
    }
    function applyStudioCustomCss() {
      if (!studioCustomStyle) {
        studioCustomStyle = document.createElement("style");
        studioCustomStyle.id = "studioCustomCss";
        document.head.appendChild(studioCustomStyle);
      }
      const doc = activeStudioDoc();
      const settings = settingsFor(doc);
      try { studioCustomStyle.textContent = compileStudioCss(settings.customCss); }
      catch (_error) { studioCustomStyle.textContent = ""; }
    }

    /* ── 模板与模块 ── */
    function renderStudioGallery() {
      const doc = activeStudioDoc();
      const current = settingsFor(doc).template;
      studioTemplateGallery.replaceChildren();
      const note = document.createElement("div");
      note.className = "rs-library-note";
      note.textContent = "点击即刻套用，主题色随模板更新。";
      studioTemplateGallery.appendChild(note);
      for (const template of RS_TEMPLATES) {
        const card = document.createElement("button");
        card.type = "button";
        card.className = `rs-template-card${current === template.id ? " active" : ""}`;
        card.dataset.tpl = template.id;
        card.setAttribute("aria-label", `使用${template.name}模板`);
        const mini = document.createElement("div");
        mini.className = `rs-mini-paper mini-${template.id}`;
        mini.style.setProperty("--mini-accent", template.color);
        const strong = document.createElement("strong");
        strong.textContent = "姓名";
        const contact = document.createElement("small");
        contact.textContent = "138 0000 0000 | name@example.com";
        mini.append(strong, contact);
        for (const section of ["教育背景", "实习经历", "项目经历", "专业技能"]) {
          const block = document.createElement("div");
          const heading = document.createElement("b");
          heading.textContent = section;
          block.appendChild(heading);
          for (let i = 0; i < 3; i += 1) block.appendChild(document.createElement("span"));
          mini.appendChild(block);
        }
        const name = document.createElement("div");
        name.className = "rs-template-name";
        const nameSpan = document.createElement("span");
        nameSpan.textContent = template.name;
        const check = document.createElement("span");
        check.className = "rs-template-check";
        check.textContent = "✓";
        check.hidden = current !== template.id;
        name.append(nameSpan, check);
        const desc = document.createElement("p");
        desc.textContent = template.desc;
        card.append(mini, name, desc);
        card.addEventListener("click", () => {
          applyStudioSettings({template: template.id, accent: template.color});
          renderStudioGallery();
        });
        studioTemplateGallery.appendChild(card);
      }
    }
    function renderStudioModules() {
      studioModuleList.replaceChildren();
      const note = document.createElement("div");
      note.className = "rs-library-note";
      note.textContent = "插入到同名板块末尾；没有同名板块时追加到简历末尾。";
      studioModuleList.appendChild(note);
      for (const module of RS_MODULES) {
        const group = document.createElement("section");
        group.className = "rs-module-group";
        const heading = document.createElement("h3");
        heading.textContent = module.name;
        group.appendChild(heading);
        for (const variant of module.variants) {
          const button = document.createElement("button");
          button.type = "button";
          button.className = "rs-module-card";
          const strong = document.createElement("strong");
          strong.textContent = variant.name;
          const hint = document.createElement("span");
          hint.textContent = variant.body.split("\n").find(line => line.trim())?.replace(/^[-#*\s]+/, "").slice(0, 32) || "";
          button.append(strong, hint);
          button.addEventListener("click", () => insertStudioModule(module.name, variant.name, variant.body));
          group.appendChild(button);
        }
        studioModuleList.appendChild(group);
      }
    }
    function insertStudioModule(moduleName, variantName, body) {
      const doc = activeStudioDoc();
      if (!doc) return;
      let targetName = moduleName;
      const hasSection = name => studioLines.some(line => line.kind === "section" && line.text === name);
      if (moduleName === "工作经历" && hasSection("实习经历") && !hasSection("工作经历")) targetName = "实习经历";
      if (moduleName === "实习经历" && hasSection("工作经历") && !hasSection("实习经历")) targetName = "工作经历";
      const lines = [...studioLines];
      const start = lines.findIndex(line => line.kind === "section" && line.text === targetName);
      let position = lines.length;
      if (start >= 0) {
        const next = lines.findIndex((line, index) => index > start && line.kind === "section");
        position = next < 0 ? lines.length : next;
      }
      const inserted = parseStudioLines(`${start < 0 ? `## ${targetName}\n` : ""}${body}`);
      lines.splice(position, 0, ...inserted);
      studioLines = lines;
      persistStudioLines({renderEditor: true, focus: inserted.find(line => line.kind === "section") || inserted[0]});
      requestAnimationFrame(() => {
        const focus = inserted.find(line => line.kind === "section") || inserted[0];
        if (focus) {
          scrollPaperToLine(focus.id);
          studioSimpleEditor.scrollTop = studioSimpleEditor.scrollHeight;
        }
      });
      studioNotify(`已插入「${targetName} · ${variantName}」，可在撤销中回退。`, "已加入", "is-success");
    }
    function openStudioPanelLibrary(open) {
      studioLibraryOpen = Boolean(open);
      syncStudioLibraryMode();
      requestAnimationFrame(scheduleStudioZoomSync);
    }
    function syncStudioLibraryMode() {
      studioPanel.classList.toggle("is-library-closed", !studioLibraryOpen);
      studioLibraryExpand.hidden = false;
      studioLibraryExpand.classList.toggle("is-library-open", studioLibraryOpen);
      studioLibraryExpand.setAttribute("aria-label", studioLibraryOpen ? "收起简历样式" : "展开简历样式");
      studioLibraryExpand.title = studioLibraryOpen ? "收起简历样式" : "展开简历样式";
      studioPanel.classList.remove("is-library-open");
      studioLibraryToggle.setAttribute("aria-expanded", String(studioLibraryOpen));
      studioLibraryHeadingToggle.setAttribute("aria-expanded", String(studioLibraryOpen));
      studioLibraryHeadingToggle.setAttribute("aria-label", studioLibraryOpen ? "收起简历样式" : "展开简历样式");
      studioLibraryHeadingToggle.title = studioLibraryOpen ? "收起简历样式" : "展开简历样式";
      studioLibraryHeadingToggle.firstElementChild.style.transform = studioLibraryOpen ? "rotate(180deg)" : "rotate(0deg)";
    }

    /* ── 分页渲染 ── */
    function createMeasureHost(settings, alignment) {
      const host = document.createElement("div");
      host.className = `rs-measure-host rs-paper tpl-${settings.template} header-${alignment}`;
      host.style.cssText = paperStyle(settings);
      host.style.position = "fixed";
      host.style.left = "-12000px";
      host.style.top = "0";
      host.style.height = "auto";
      host.style.minHeight = "0";
      host.style.visibility = "hidden";
      host.style.pointerEvents = "none";
      host.style.transform = "none";
      document.body.appendChild(host);
      return host;
    }
    function measureStudioRow(host, line, text, continued, settings) {
      const row = document.createElement("div");
      row.className = `rs-flow-row rs-row-${line.kind}${line.isContact ? " rs-row-contact" : ""}${continued ? " is-continued" : ""}`;
      if (line.kind === "ordered") row.dataset.order = String(line.order || 1);
      row.style.cssText = rowStyle(line, settings, continued);
      row.innerHTML = paperLineHtml(line, text);
      host.appendChild(row);
      const height = Math.ceil((row.getBoundingClientRect().height + 0.25) * 100) / 100;
      row.remove();
      return height;
    }
    function paginateStudioLines(lines, capacity, measure) {
      const pages = [[]];
      let used = 0;
      const next = () => {
        if (pages[pages.length - 1].length) { pages.push([]); used = 0; }
      };
      const live = lines.filter(line => line.kind !== "blank");
      for (let index = 0; index < live.length; index += 1) {
        const line = live[index];
        let start = 0;
        const full = measure(line, line.text, false);
        if (["name", "section", "entry"].includes(line.kind) && live[index + 1]) {
          let needed = full;
          for (let nextIndex = index + 1; nextIndex < live.length; nextIndex += 1) {
            const nextLine = live[nextIndex];
            const height = measure(nextLine, nextLine.text, false);
            if (["section", "entry", "name"].includes(nextLine.kind)) { needed += height; continue; }
            needed += Math.min(height, 60);
            break;
          }
          if (needed <= capacity && used + needed > capacity) next();
        }
        if (full <= capacity) {
          if (used + full > capacity) next();
          pages[pages.length - 1].push({line, start: 0, end: line.text.length, height: full, continued: false});
          used += full;
          continue;
        }
        if (line.kind === "entry") {
          if (used) next();
          pages[pages.length - 1].push({line, start: 0, end: line.text.length, height: full, continued: false});
          used = full;
          continue;
        }
        while (start < line.text.length) {
          let room = capacity - used;
          if (room < measure(line, "字", start > 0)) { next(); room = capacity; }
          let low = start + 1;
          let high = line.text.length;
          let best = start;
          while (low <= high) {
            const middle = Math.floor((low + high) / 2);
            if (measure(line, line.text.slice(start, middle), start > 0) <= room) { best = middle; low = middle + 1; }
            else high = middle - 1;
          }
          if (best === start) {
            if (used) { next(); continue; }
            best = start + 1;
          }
          if (best < line.text.length && /[\uD800-\uDBFF]/.test(line.text[best - 1])) {
            best = best - 1 > start ? best - 1 : best + 1;
          }
          const height = measure(line, line.text.slice(start, best), start > 0);
          pages[pages.length - 1].push({line, start, end: best, height, continued: start > 0});
          used += height;
          start = best;
          if (start < line.text.length) next();
        }
      }
      return pages;
    }
    function paperCells(row) {
      const cells = Array.from(row.querySelectorAll(":scope > .rs-entry-cell"));
      return cells.length ? cells : [row];
    }
    function paperRowMarkdown(row) {
      const cells = Array.from(row.querySelectorAll(":scope > .rs-entry-cell"));
      if (cells.length) return cells.map(cell => nodeToStudioMarkdown(cell).replace(/\n$/, "")).join(" | ");
      return nodeToStudioMarkdown(row).replace(/\n$/, "");
    }
    function paperCaretCapture(row) {
      const selection = window.getSelection();
      if (!selection || !selection.rangeCount) return null;
      const range = selection.getRangeAt(0);
      const cells = paperCells(row);
      let offset = 0;
      for (const cell of cells) {
        if (cell === range.startContainer || cell.contains(range.startContainer)) {
          const measure = document.createRange();
          measure.selectNodeContents(cell);
          try { measure.setEnd(range.startContainer, range.startOffset); } catch (_error) { /* empty cell */ }
          return {lineId: row.dataset.lineId, offset: (Number(row.dataset.lineStart) || 0) + offset + measure.toString().length};
        }
        offset += (cell.textContent || "").length + (cells.length > 1 ? 3 : 0);
      }
      return {lineId: row.dataset.lineId, offset: Number(row.dataset.lineStart) || 0};
    }
    function paperCaretRestore(caret) {
      if (!caret) return;
      const rows = Array.from(studioPages.querySelectorAll(`.rs-flow-row[data-line-id="${caret.lineId}"]`));
      if (!rows.length) return;
      let target = rows[0];
      for (const row of rows) {
        const start = Number(row.dataset.lineStart) || 0;
        const end = Number(row.dataset.lineEnd) || 0;
        if (caret.offset >= start && caret.offset <= end) { target = row; break; }
      }
      const local = Math.max(0, caret.offset - (Number(target.dataset.lineStart) || 0));
      const cells = paperCells(target);
      let remaining = local;
      target.focus({preventScroll: true});
      for (let index = 0; index < cells.length; index += 1) {
        const cell = cells[index];
        const length = (cell.textContent || "").length;
        if (remaining <= length || index === cells.length - 1) {
          const range = document.createRange();
          const walker = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
          let node;
          let count = 0;
          let placed = false;
          while ((node = walker.nextNode())) {
            const nodeLength = node.nodeValue.length;
            if (remaining <= count + nodeLength) {
              range.setStart(node, Math.max(0, remaining - count));
              range.collapse(true);
              placed = true;
              break;
            }
            count += nodeLength;
          }
          if (!placed) { range.selectNodeContents(cell); range.collapse(false); }
          const selection = window.getSelection();
          selection.removeAllRanges();
          selection.addRange(range);
          const host = studioWorkspace.getBoundingClientRect();
          const rect = target.getBoundingClientRect();
          if (rect.top < host.top || rect.bottom > host.bottom) studioWorkspace.scrollTop += rect.top - host.top - 40;
          return;
        }
        remaining -= length + (cells.length > 1 ? 3 : 0);
      }
    }
    function updateLineFromPaperPiece(row, line) {
      const local = paperRowMarkdown(row);
      const start = Number(row.dataset.lineStart) || 0;
      const end = Number(row.dataset.lineEnd) || line.text.length;
      if (local === line.text.slice(start, end)) return;
      line.text = line.text.slice(0, start) + local + line.text.slice(end);
      row.dataset.lineEnd = String(start + local.length);
      const doc = activeStudioDoc();
      if (!doc) return;
      doc.markdown = serializeStudioLines(studioLines);
      doc.updatedAt = studioTimestamp();
      saveStudioDocs();
      syncStudioSaved();
      pushStudioHistory();
    }
    function syncPaperLineToEditor(lineId) {
      const line = studioLines.find(item => item.id === lineId);
      const field = studioSimpleEditor.querySelector(`[data-line-id="${lineId}"]`);
      const editable = field?.querySelector("[contenteditable]");
      if (!line || !editable) return;
      if (editable === document.activeElement || editable.contains(document.activeElement)) return;
      editable.innerHTML = editorLineHtml(line);
    }
    function scrollEditorToLine(lineId) {
      if (!studioEditorOpen || studioMode !== "simple") return;
      const field = studioSimpleEditor.querySelector(`[data-line-id="${lineId}"]`);
      if (!field) return;
      const host = studioSimpleEditor.getBoundingClientRect();
      const rect = field.getBoundingClientRect();
      if (rect.top < host.top || rect.bottom > host.bottom) studioSimpleEditor.scrollTop += rect.top - host.top - 40;
    }
    function schedulePaperFlush(delay = 450) {
      clearTimeout(studioPaperEditTimer);
      studioPaperEditTimer = setTimeout(flushPaperEdit, delay);
    }
    function flushPaperEdit() {
      clearTimeout(studioPaperEditTimer);
      const activeRow = document.activeElement?.closest?.(".rs-flow-row");
      studioPaperCaret = activeRow && studioPages.contains(activeRow) ? paperCaretCapture(activeRow) : null;
      const editedId = studioPaperEditingId;
      renderStudioPages();
      if (editedId) syncPaperLineToEditor(editedId);
      studioPaperEditingId = "";
    }
    function bindPaperRowEditing(row, line) {
      row.contentEditable = "true";
      row.spellcheck = false;
      row.setAttribute("role", "textbox");
      row.setAttribute("aria-label", `${RS_KIND_LABEL[line.kind]}，可直接编辑`);
      row.addEventListener("focus", () => {
        clearTimeout(studioRenderTimer);
        studioPaperEditingId = line.id;
        selectStudioLine(line.id, false);
        scrollEditorToLine(line.id);
      });
      row.addEventListener("click", event => {
        if (event.target.closest("a")) event.preventDefault();
        selectStudioLine(line.id, false);
      });
      let composing = false;
      row.addEventListener("compositionstart", () => { composing = true; });
      row.addEventListener("compositionend", () => {
        composing = false;
        studioPaperEditingId = line.id;
        updateLineFromPaperPiece(row, line);
        syncPaperLineToEditor(line.id);
        schedulePaperFlush();
      });
      row.addEventListener("input", () => {
        clearTimeout(studioRenderTimer);
        studioPaperEditingId = line.id;
        updateLineFromPaperPiece(row, line);
        syncPaperLineToEditor(line.id);
        if (!composing) schedulePaperFlush();
      });
      row.addEventListener("blur", () => {
        if (studioPaperEditingId === line.id) schedulePaperFlush(0);
      });
      row.addEventListener("paste", event => {
        event.preventDefault();
        const text = (event.clipboardData || window.clipboardData)?.getData("text/plain") || "";
        document.execCommand("insertText", false, text.replace(/\r?\n/g, " "));
      });
      row.addEventListener("keydown", event => {
        if (event.isComposing) return;
        const key = event.key.toLowerCase();
        if ((event.ctrlKey || event.metaKey) && ["b", "i", "u"].includes(key)) {
          event.preventDefault();
          document.execCommand(key === "b" ? "bold" : key === "i" ? "italic" : "underline");
          updateLineFromPaperPiece(row, line);
          schedulePaperFlush(250);
          return;
        }
        if (event.key === "Enter") {
          event.preventDefault();
          updateLineFromPaperPiece(row, line);
          const isList = line.kind === "bullet" || line.kind === "ordered";
          if (isList && !(row.textContent || "").trim()) {
            line.kind = "text";
            persistStudioLines({renderEditor: true});
            return;
          }
          const next = {kind: isList ? line.kind : "text", text: "", id: newStudioId()};
          studioLines.splice(studioLines.indexOf(line) + 1, 0, next);
          studioPaperCaret = {lineId: next.id, offset: 0};
          persistStudioLines({renderEditor: true});
          return;
        }
        if (event.key === "Backspace" && !(row.textContent || "").trim()) {
          event.preventDefault();
          const filled = studioLines.filter(item => item.kind !== "blank");
          if (filled.length <= 1) return;
          const index = studioLines.indexOf(line);
          const previous = [...studioLines.slice(0, index)].reverse().find(item => item.kind !== "blank");
          studioLines.splice(index, 1);
          studioPaperCaret = previous ? {lineId: previous.id, offset: (previous.text || "").length} : null;
          persistStudioLines({renderEditor: true});
          return;
        }
        if (event.key === "Escape") {
          row.blur();
          flushPaperEdit();
        }
      });
      bindStudioHistoryKeys(row);
    }
    function buildPaperRow(piece, settings) {
      const row = document.createElement("div");
      row.className = `rs-flow-row rs-row-${piece.line.kind}${piece.line.isContact ? " rs-row-contact" : ""}${piece.continued ? " is-continued" : ""}${piece.line.id === studioSelectedLineId ? " is-linked" : ""}`;
      row.dataset.lineId = piece.line.id;
      row.dataset.lineStart = String(piece.start);
      row.dataset.lineEnd = String(piece.end);
      if (piece.line.kind === "ordered") row.dataset.order = String(piece.line.order || 1);
      row.style.cssText = rowStyle(piece.line, settings, piece.continued);
      row.innerHTML = paperLineHtml(piece.line, piece.line.text.slice(piece.start, piece.end));
      bindPaperRowEditing(row, piece.line);
      return row;
    }
    function buildStudioPage(doc, settings, alignment, pieces, index, empty = false) {
      const frame = document.createElement("div");
      frame.className = "rs-page-frame";
      frame.dataset.page = String(index);
      frame.style.width = `${Math.ceil(RS_PAGE.width * studioZoom)}px`;
      frame.style.height = `${Math.ceil(RS_PAGE.height * studioZoom)}px`;
      const caption = document.createElement("span");
      caption.className = "rs-page-caption";
      caption.textContent = `第 ${index + 1} 页`;
      const paper = document.createElement("article");
      paper.className = `rs-paper tpl-${settings.template} header-${alignment}`;
      paper.setAttribute("aria-label", `第 ${index + 1} 页简历`);
      paper.dataset.page = String(index);
      paper.style.cssText = paperStyle(settings);
      paper.style.transform = `scale(${studioZoom})`;
      if (empty) {
        const placeholder = document.createElement("div");
        placeholder.className = "rs-empty-paper";
        placeholder.textContent = "从左侧填写或导入简历内容后，这里会按模板实时排版。";
        paper.appendChild(placeholder);
      } else {
        for (const piece of pieces) paper.appendChild(buildPaperRow(piece, settings));
        renderStudioPictures(paper, index, doc, settings);
      }
      frame.append(caption, paper);
      return frame;
    }
    function renderStudioPages() {
      const doc = activeStudioDoc();
      const settings = settingsFor(doc);
      const alignment = headerAlignFor(settings);
      const previousScroll = studioWorkspace.scrollTop;
      const activeRow = document.activeElement?.closest?.(".rs-flow-row");
      if (!studioPaperCaret && activeRow && studioPages.contains(activeRow)) {
        studioPaperCaret = paperCaretCapture(activeRow);
      }
      markContactLine(studioLines);
      studioPages.replaceChildren();
      if (!doc) {
        studioPagesData = [];
        studioPaperCaret = null;
        studioPageCount.textContent = "A4 · 1 页";
        studioPrintButton.disabled = true;
        return;
      }
      const lines = studioLines.filter(line => line.kind !== "blank");
      if (!lines.length) {
        studioPagesData = [];
        studioPaperCaret = null;
        studioPages.appendChild(buildStudioPage(doc, settings, alignment, [], 0, true));
        studioPageCount.textContent = "A4 · 1 页";
        studioPrintButton.disabled = true;
        studioWorkspace.scrollTop = 0;
        applyStudioZoom();
        syncStudioStats();
        return;
      }
      const host = createMeasureHost(settings, alignment);
      const measure = (line, text, continued) => measureStudioRow(host, line, text, continued, settings);
      const pages = paginateStudioLines(lines, RS_PAGE.height - settings.top - settings.bottom, measure);
      host.remove();
      studioPagesData = pages;
      pages.forEach((pieces, index) => {
        studioPages.appendChild(buildStudioPage(doc, settings, alignment, pieces, index));
      });
      studioPageCount.textContent = `A4 · ${pages.length} 页`;
      studioPrintButton.disabled = false;
      applyStudioZoom();
      studioWorkspace.scrollTop = previousScroll;
      selectStudioLine(studioSelectedLineId, false);
      syncStudioStats();
      if (studioPaperCaret) {
        const caret = studioPaperCaret;
        studioPaperCaret = null;
        paperCaretRestore(caret);
      }
    }
    function scheduleStudioRender(delay = 120) {
      clearTimeout(studioRenderTimer);
      studioRenderTimer = setTimeout(renderStudioPages, delay);
    }

    /* ── 图片 ── */
    function containerPageCount() {
      return Math.max(1, studioPagesData.length);
    }
    function picturePage(picture) {
      return Math.min(Math.max(0, Number(picture.page) || 0), containerPageCount() - 1);
    }
    function decorateStudioPicture(element, picture) {
      element.querySelectorAll(".rs-picture-delete, .rs-picture-resize, .rs-picture-page").forEach(node => node.remove());
      if (studioPictureSelection !== picture.id) return;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "rs-picture-delete";
      remove.title = "删除图片";
      remove.setAttribute("aria-label", `删除${picture.label}`);
      remove.textContent = "×";
      remove.addEventListener("pointerdown", event => event.stopPropagation());
      remove.addEventListener("click", event => {
        event.stopPropagation();
        const doc = activeStudioDoc();
        if (!doc) return;
        doc.pictures = doc.pictures.filter(item => item.id !== picture.id);
        studioPictureSelection = "";
        doc.updatedAt = studioTimestamp();
        saveStudioDocs();
        pushStudioHistory();
        renderStudioPages();
      });
      const resize = document.createElement("span");
      resize.className = "rs-picture-resize";
      resize.title = "拖动调整大小";
      resize.addEventListener("pointerdown", event => startStudioPictureResize(event, picture));
      const page = document.createElement("label");
      page.className = "rs-picture-page";
      page.append(document.createTextNode("页 "));
      const select = document.createElement("select");
      select.setAttribute("aria-label", "图片所在页");
      for (let index = 0; index < containerPageCount(); index += 1) {
        const option = document.createElement("option");
        option.value = String(index);
        option.textContent = String(index + 1);
        select.appendChild(option);
      }
      select.value = String(picturePage(picture));
      select.addEventListener("pointerdown", event => event.stopPropagation());
      select.addEventListener("change", event => {
        picture.page = Number(event.target.value) || 0;
        const doc = activeStudioDoc();
        if (doc) { doc.updatedAt = studioTimestamp(); saveStudioDocs(); pushStudioHistory(); }
        renderStudioPages();
      });
      page.appendChild(select);
      element.append(remove, resize, page);
    }
    function renderStudioPictures(article, pageIndex, doc, settings) {
      for (const picture of doc.pictures) {
        if (picturePage(picture) !== pageIndex) continue;
        const element = document.createElement("div");
        element.className = `rs-picture${studioPictureSelection === picture.id ? " is-selected" : ""}`;
        element.dataset.pictureId = picture.id;
        element.tabIndex = 0;
        element.setAttribute("role", "img");
        element.setAttribute("aria-label", `${picture.label}，拖动调整位置`);
        element.style.left = `${picture.x}px`;
        element.style.top = `${picture.y}px`;
        element.style.width = `${picture.w}px`;
        element.style.height = `${picture.h}px`;
        const image = document.createElement("img");
        image.src = picture.src;
        image.alt = picture.label;
        image.draggable = false;
        element.appendChild(image);
        decorateStudioPicture(element, picture);
        element.addEventListener("pointerdown", event => {
          if (event.button !== 0) return;
          if (event.target.closest(".rs-picture-delete, .rs-picture-resize, .rs-picture-page")) return;
          event.stopPropagation();
          event.preventDefault();
          studioPictureSelection = picture.id;
          studioPages.querySelectorAll(".rs-picture").forEach(node => {
            node.classList.toggle("is-selected", node.dataset.pictureId === picture.id);
            const item = doc.pictures.find(entry => entry.id === node.dataset.pictureId);
            if (item) decorateStudioPicture(node, item);
          });
          startStudioPictureDrag(event, picture, element);
        });
        element.addEventListener("keydown", event => {
          if (!["Delete", "Backspace", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
          event.preventDefault();
          if (event.key === "Delete" || event.key === "Backspace") {
            doc.pictures = doc.pictures.filter(item => item.id !== picture.id);
            studioPictureSelection = "";
            doc.updatedAt = studioTimestamp();
            saveStudioDocs();
            pushStudioHistory();
            renderStudioPages();
            return;
          }
          const delta = 2;
          if (event.key === "ArrowLeft") picture.x = Math.max(0, picture.x - delta);
          if (event.key === "ArrowRight") picture.x = Math.min(RS_PAGE.width - picture.w, picture.x + delta);
          if (event.key === "ArrowUp") picture.y = Math.max(0, picture.y - delta);
          if (event.key === "ArrowDown") picture.y = Math.min(RS_PAGE.height - picture.h, picture.y + delta);
          element.style.left = `${picture.x}px`;
          element.style.top = `${picture.y}px`;
          doc.updatedAt = studioTimestamp();
          saveStudioDocs();
          pushStudioHistory();
        });
        article.appendChild(element);
      }
    }
    function startStudioPictureDrag(event, picture, element) {
      const scale = studioZoom || 1;
      const startX = event.clientX;
      const startY = event.clientY;
      const originX = picture.x;
      const originY = picture.y;
      let moved = false;
      const move = moveEvent => {
        moved = true;
        picture.x = Math.max(0, Math.min(RS_PAGE.width - picture.w, originX + (moveEvent.clientX - startX) / scale));
        picture.y = Math.max(0, Math.min(RS_PAGE.height - picture.h, originY + (moveEvent.clientY - startY) / scale));
        element.style.left = `${picture.x}px`;
        element.style.top = `${picture.y}px`;
      };
      const up = () => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
        window.removeEventListener("pointercancel", up);
        if (!moved) return;
        const doc = activeStudioDoc();
        if (doc) { doc.updatedAt = studioTimestamp(); saveStudioDocs(); pushStudioHistory(); }
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
      window.addEventListener("pointercancel", up);
    }
    function startStudioPictureResize(event, picture) {
      event.stopPropagation();
      event.preventDefault();
      const element = event.target.closest(".rs-picture");
      if (!element) return;
      const scale = studioZoom || 1;
      const startX = event.clientX;
      const startY = event.clientY;
      const originW = picture.w;
      const originH = picture.h;
      const move = moveEvent => {
        picture.w = Math.max(24, Math.min(300, originW + (moveEvent.clientX - startX) / scale));
        picture.h = Math.max(24, Math.min(300, originH + (moveEvent.clientY - startY) / scale));
        picture.x = Math.min(picture.x, RS_PAGE.width - picture.w);
        picture.y = Math.min(picture.y, RS_PAGE.height - picture.h);
        element.style.width = `${picture.w}px`;
        element.style.height = `${picture.h}px`;
        element.style.left = `${picture.x}px`;
        element.style.top = `${picture.y}px`;
      };
      const up = () => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
        window.removeEventListener("pointercancel", up);
        const doc = activeStudioDoc();
        if (doc) { doc.updatedAt = studioTimestamp(); saveStudioDocs(); pushStudioHistory(); }
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
      window.addEventListener("pointercancel", up);
    }
    function clearStudioPictureSelection() {
      if (!studioPictureSelection) return;
      studioPictureSelection = "";
      studioPages.querySelectorAll(".rs-picture").forEach(node => {
        node.classList.remove("is-selected");
        node.querySelectorAll(".rs-picture-delete, .rs-picture-resize, .rs-picture-page").forEach(item => item.remove());
      });
    }
    function compressStudioImage(file, keepPng) {
      return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(new Error("图片读取失败。"));
        reader.onload = () => {
          const image = new Image();
          image.onerror = () => reject(new Error("图片格式无法识别。"));
          image.onload = () => {
            const max = 600;
            const scale = Math.min(1, max / Math.max(image.width, image.height));
            if (scale >= 1 && !keepPng) { resolve(reader.result); return; }
            const canvas = document.createElement("canvas");
            canvas.width = Math.max(1, Math.round(image.width * scale));
            canvas.height = Math.max(1, Math.round(image.height * scale));
            const context = canvas.getContext("2d");
            if (!context) { resolve(reader.result); return; }
            context.drawImage(image, 0, 0, canvas.width, canvas.height);
            resolve(canvas.toDataURL(keepPng ? "image/png" : "image/jpeg", 0.86));
          };
          image.src = String(reader.result);
        };
        reader.readAsDataURL(file);
      });
    }
    async function handleStudioImage(file) {
      const doc = activeStudioDoc();
      if (!doc || !file) return;
      try {
        if (!/^image\/(png|jpeg|webp)$/i.test(file.type)) throw new Error("请选择 PNG、JPEG 或 WebP 图片。");
        if (file.size > 8 * 1024 * 1024) throw new Error("图片不能超过 8 MB。");
        if (doc.pictures.length >= 10) throw new Error("每份简历最多放置 10 张图片。");
        const kind = studioPendingImageKind;
        const src = await compressStudioImage(file, kind !== "证件照");
        const image = await new Promise((resolve, reject) => {
          const probe = new Image();
          probe.onload = () => resolve(probe);
          probe.onerror = reject;
          probe.src = src;
        });
        const settings = settingsFor(doc);
        let width;
        let height;
        if (kind === "证件照") {
          height = 112;
          width = Math.max(56, Math.min(96, (image.naturalWidth / image.naturalHeight) * height));
        } else {
          width = 64;
          height = Math.max(32, Math.min(96, 64 * image.naturalHeight / image.naturalWidth));
        }
        const x = Math.max(0, RS_PAGE.width - settings.right - width - 6);
        const y = Math.max(0, settings.top + 2);
        doc.pictures.push({id: newStudioId(), src, label: kind, x, y, w: width, h: height, page: 0});
        studioPictureSelection = doc.pictures.at(-1).id;
        doc.updatedAt = studioTimestamp();
        saveStudioDocs();
        pushStudioHistory();
        renderStudioPages();
        studioNotify(`已添加${kind}，可拖动位置或右下角调整大小。`, "已添加", "is-success");
      } catch (error) {
        studioNotify(error.message || "图片添加失败", "失败", "is-error");
      } finally {
        studioImageFile.value = "";
      }
    }

    /* ── 缩放与面板 ── */
    function applyStudioZoom() {
      studioPages.querySelectorAll(".rs-page-frame").forEach(frame => {
        frame.style.width = `${Math.ceil(RS_PAGE.width * studioZoom)}px`;
        frame.style.height = `${Math.ceil(RS_PAGE.height * studioZoom)}px`;
        const paper = frame.querySelector(".rs-paper");
        if (paper) paper.style.transform = `scale(${studioZoom})`;
      });
      studioZoomSlider.value = String(Math.round(studioZoom * 100));
      studioZoomReset.textContent = `${Math.round(studioZoom * 100)}%`;
    }
    function fitStudioZoom() {
      const available = studioWorkspace.clientWidth - 64;
      if (available <= 0) return;
      studioAutoZoom = true;
      studioZoom = Math.max(0.25, Math.min(1, available / RS_PAGE.width));
      applyStudioZoom();
    }
    function syncStudioZoom() {
      syncStudioLibraryMode();
      if (!studioWorkspace.clientWidth) return;
      if (studioAutoZoom) fitStudioZoom();
      else applyStudioZoom();
    }
    function scheduleStudioZoomSync() {
      cancelAnimationFrame(studioZoomFrame);
      studioZoomFrame = requestAnimationFrame(syncStudioZoom);
    }
    function toggleStudioEditor() {
      studioEditorOpen = !studioEditorOpen;
      studioPanel.classList.toggle("is-editor-collapsed", !studioEditorOpen);
      studioEditorToggle.setAttribute("aria-pressed", String(studioEditorOpen));
      saveStudioLayout();
      requestAnimationFrame(scheduleStudioZoomSync);
    }
    function toggleStudioLibrary() {
      studioLibraryOpen = !studioLibraryOpen;
      syncStudioLibraryMode();
      saveStudioLayout();
      closeStudioLineMenu();
      requestAnimationFrame(scheduleStudioZoomSync);
    }
    function saveStudioLayout() {
      try {
        localStorage.setItem(STUDIO_LAYOUT_KEY, JSON.stringify({
          editor: Number(getComputedStyle(studioPanel).getPropertyValue("--rs-editor-width").replace("px", "")) || 400,
          library: Number(getComputedStyle(studioPanel).getPropertyValue("--rs-library-width").replace("px", "")) || 270,
          editorOpen: studioEditorOpen,
          libraryOpen: studioLibraryOpen,
        }));
      } catch (_error) { /* layout is optional */ }
    }
    function restoreStudioLayout() {
      try {
        const raw = JSON.parse(localStorage.getItem(STUDIO_LAYOUT_KEY) || "null");
        if (raw && Number.isFinite(Number(raw.editor))) studioPanel.style.setProperty("--rs-editor-width", `${Math.max(260, Math.min(620, Number(raw.editor)))}px`);
        if (raw && Number.isFinite(Number(raw.library))) studioPanel.style.setProperty("--rs-library-width", `${Math.max(220, Math.min(420, Number(raw.library)))}px`);
        if (raw && raw.editorOpen === false) { studioEditorOpen = false; studioPanel.classList.add("is-editor-collapsed"); studioEditorToggle.setAttribute("aria-pressed", "false"); }
        if (raw && raw.libraryOpen === false) studioLibraryOpen = false;
      } catch (_error) { /* ignore */ }
    }
    function startStudioResize(event, side) {
      event.preventDefault();
      const panelRect = studioPanel.getBoundingClientRect();
      const move = moveEvent => {
        if (side === "editor") {
          const width = Math.max(260, Math.min(620, Math.min(panelRect.width * 0.58, moveEvent.clientX - panelRect.left)));
          studioPanel.style.setProperty("--rs-editor-width", `${width}px`);
        } else if (!getComputedStyle(studioLibrary).position.includes("absolute")) {
          const width = Math.max(220, Math.min(420, panelRect.right - moveEvent.clientX));
          studioPanel.style.setProperty("--rs-library-width", `${width}px`);
        }
      };
      const up = () => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
        saveStudioLayout();
        scheduleStudioZoomSync();
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    }

    /* ── 文件与打印 ── */
    function downloadStudioFile(filename, content, mime) {
      const blob = new Blob([content], {type: `${mime};charset=utf-8`});
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    }
    function loadStudioPrintCss() {
      if (!studioPrintCssPromise) {
        studioPrintCssPromise = fetch("./static/css/workspace.css")
          .then(response => response.ok ? response.text() : "")
          .catch(() => "");
      }
      return studioPrintCssPromise;
    }
    async function printStudioResume() {
      const doc = activeStudioDoc();
      if (!doc || studioPrintButton.disabled) {
        studioNotify("请先填写内容并生成纸张。", "待操作", "is-warning");
        return;
      }
      try {
        const cssText = await loadStudioPrintCss();
        const settings = settingsFor(doc);
        let customCss = "";
        try { customCss = compileStudioCss(settings.customCss); } catch (_error) { customCss = ""; }
        const frame = document.createElement("iframe");
        frame.style.position = "fixed";
        frame.style.right = "0";
        frame.style.bottom = "0";
        frame.style.width = "0";
        frame.style.height = "0";
        frame.style.border = "0";
        document.body.appendChild(frame);
        const printDoc = frame.contentDocument;
        printDoc.open();
        printDoc.write(`<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${escapeStudioHtml(doc.name || "简历")}</title><style>${cssText}</style><style>${customCss}</style><style>
          @page { size: A4; margin: 0; }
          html, body { margin: 0; padding: 0; width: 210mm; background: #fff; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
          .rs-pages { display: block; width: 210mm; margin: 0; padding: 0; }
          .rs-page-frame { width: 210mm !important; height: 297mm !important; margin: 0 !important; padding: 0 !important; box-shadow: none !important; overflow: hidden !important; break-after: page; page-break-after: always; }
          .rs-page-frame:last-child { break-after: auto; page-break-after: auto; }
          .rs-page-caption, .rs-picture-delete, .rs-picture-resize, .rs-picture-page { display: none !important; }
          .rs-paper { margin: 0 !important; box-shadow: none !important; transform: scale(0.9995) !important; transform-origin: top left; }
          .rs-flow-row, .rs-flow-row:focus, .rs-flow-row:hover { background: none !important; outline: none !important; }
        </style></head><body><div class="rs-pages">${studioPages.innerHTML}</div></body>`);
        printDoc.close();
        await new Promise(resolve => setTimeout(resolve, 400));
        frame.contentWindow.focus();
        frame.contentWindow.print();
        setTimeout(() => frame.remove(), 900);
        studioNotify("已打开打印对话框；选择“另存为 PDF”可保留模板与分页。", "打印中", "is-success");
      } catch (error) {
        studioNotify(error.message || "打印失败", "失败", "is-error");
      }
    }
    async function importStudioFile(file) {
      if (!file) return;
      try {
        if (file.size > 10 * 1024 * 1024) throw new Error("文件不能超过 10 MB。");
        let markdown = "";
        let importedSettings = null;
        let importedPictures = null;
        let importedName = "";
        let importedTemplate = "classic";
        let isBackup = false;
        if (/\.json$/i.test(file.name)) {
          let data = null;
          try { data = JSON.parse(await file.text()); } catch (_error) { data = null; }
          if (data && (typeof data.markdown === "string" || Array.isArray(data.lines))) {
            isBackup = true;
            markdown = typeof data.markdown === "string" ? data.markdown : linesToStudioMarkdown(data.lines);
            importedSettings = data.settings && typeof data.settings === "object" ? data.settings : null;
            importedPictures = Array.isArray(data.pictures) ? data.pictures : null;
            importedName = String(data.name || "");
            importedTemplate = String(data.template || data.settings?.template || "classic");
          } else {
            const contentBase64 = await fileToBase64(file);
            const response = await fetch(DashboardApiRoutes.resumeImport, {
              method: "POST",
              headers: {"content-type": "application/json"},
              body: JSON.stringify({filename: file.name, content_base64: contentBase64}),
            });
            const result = await readJsonResponse(response, "文件读取失败");
            if (!response.ok || !result.ok) throw new Error(result.error || "文件读取失败");
            markdown = result.markdown;
          }
        } else if (/\.(md|txt)$/i.test(file.name)) {
          markdown = await file.text();
        } else {
          const contentBase64 = await fileToBase64(file);
          const response = await fetch(DashboardApiRoutes.resumeImport, {
            method: "POST",
            headers: {"content-type": "application/json"},
            body: JSON.stringify({filename: file.name, content_base64: contentBase64}),
          });
          const result = await readJsonResponse(response, "文件读取失败");
          if (!response.ok || !result.ok) throw new Error(result.error || "文件读取失败");
          markdown = result.markdown;
        }
        if (isBackup) {
          const doc = {
            id: newStudioId(),
            version: 2,
            name: importedName || file.name.replace(/\.[^.]+$/, "") || "导入的简历",
            markdown,
            settings: normalizeStudioSettings(importedSettings || {}, importedTemplate),
            pictures: (importedPictures || []).slice(0, 10).map(sanitizeStudioPicture).filter(Boolean),
            updatedAt: studioTimestamp(),
          };
          studioDocs.items.push(doc);
          studioDocs.activeId = doc.id;
          saveStudioDocs();
          openStudioDoc(doc.id);
          studioNotify(`备份已作为一份新简历导入：${doc.name}。`, "已导入", "is-success");
          return;
        }
        commitStudioHistory();
        let doc = activeStudioDoc();
        if (!doc) {
          doc = createStudioDoc(importedName || file.name.replace(/\.[^.]+$/, ""), markdown);
        } else {
          doc.markdown = markdown;
          doc.updatedAt = studioTimestamp();
          saveStudioDocs();
          studioLines = parseStudioLines(doc.markdown, studioLines);
          markContactLine(studioLines);
          studioSelectedLineId = "";
          studioPictureSelection = "";
          syncStudioSettingsControls();
          applyStudioCustomCss();
          renderStudioEditor();
          syncStudioSaved();
          renderStudioPages();
        }
        pushStudioHistory();
        studioNotify(`已导入 ${file.name}。`, "已导入", "is-success");
      } catch (error) {
        studioNotify(error.message || "导入失败", "失败", "is-error");
      } finally {
        studioFile.value = "";
      }
    }

    /* ── 文档菜单 ── */
    function renderStudioDocMenu() {
      studioDocMenuCount.textContent = String(studioDocs.items.length);
      studioDocList.replaceChildren();
      for (const item of studioDocs.items) {
        const row = document.createElement("div");
        row.className = "rs-doc-item";
        const selectButton = document.createElement("button");
        selectButton.type = "button";
        selectButton.className = "rs-doc-select";
        selectButton.setAttribute("role", "menuitemradio");
        selectButton.setAttribute("aria-checked", String(item.id === studioActiveId));
        selectButton.classList.toggle("active", item.id === studioActiveId);
        const label = document.createElement("span");
        label.className = "rs-doc-label";
        label.textContent = item.name;
        selectButton.appendChild(label);
        selectButton.addEventListener("click", () => openStudioDoc(item.id));
        const actions = document.createElement("div");
        actions.className = "rs-doc-row-actions";
        const copyButton = document.createElement("button");
        copyButton.type = "button";
        copyButton.className = "rs-doc-row-action";
        copyButton.dataset.docId = item.id;
        copyButton.title = `复制「${item.name}」`;
        copyButton.setAttribute("aria-label", copyButton.title);
        copyButton.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="13" rx="2"></rect><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h2"></path></svg>';
        copyButton.addEventListener("click", () => copyStudioDoc(item.id));
        const deleteButton = document.createElement("button");
        deleteButton.type = "button";
        deleteButton.className = "rs-doc-row-action danger";
        deleteButton.dataset.docId = item.id;
        deleteButton.title = `删除「${item.name}」`;
        deleteButton.setAttribute("aria-label", deleteButton.title);
        deleteButton.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M10 11v6m4-6v6M6 7l1 13h10l1-13M9 7V4h6v3"></path></svg>';
        deleteButton.addEventListener("click", () => deleteStudioDoc(item.id));
        actions.append(copyButton, deleteButton);
        row.append(selectButton, actions);
        studioDocList.appendChild(row);
      }
    }

    function copyStudioDoc(docId) {
      const doc = studioDocs.items.find(item => item.id === docId);
      if (!doc) return;
      studioDocMenu.hidden = true;
      const copy = createStudioDoc(uniqueStudioName(`${doc.name} 副本`), doc.markdown, {
        pictures: JSON.parse(JSON.stringify(doc.pictures)),
      });
      copy.settings = normalizeStudioSettings(doc.settings, doc.settings.template);
      saveStudioDocs();
      openStudioDoc(copy.id);
    }

    function deleteStudioDoc(docId) {
      const doc = studioDocs.items.find(item => item.id === docId);
      if (!doc) return;
      if (studioDocs.items.length <= 1) {
        studioNotify("至少保留一份简历。", "无法删除", "is-warning");
        return;
      }
      if (!window.confirm(`确定删除「${doc.name}」吗？删除后无法恢复。`)) return;
      const previousDocs = studioDocs;
      studioDocs = {
        activeId: studioActiveId === doc.id ? studioDocs.items.find(item => item.id !== doc.id)?.id || "" : studioDocs.activeId,
        items: studioDocs.items.filter(item => item.id !== doc.id),
      };
      if (!saveStudioDocs()) {
        studioDocs = previousDocs;
        return;
      }
      if (studioActiveId === doc.id) openStudioDoc(studioDocs.items[0]?.id || "");
      else {
        syncStudioSaved();
        renderStudioDocMenu();
      }
      studioNotify(`已删除「${doc.name}」。`, "已删除", "is-success");
    }

    /* ── 模式与事件 ── */
    function setStudioMode(mode) {
      closeStudioLineMenu();
      hideStudioSelectionTools();
      studioMode = mode;
      studioModeSimple.setAttribute("aria-selected", String(mode === "simple"));
      studioModeMarkdown.setAttribute("aria-selected", String(mode === "md"));
      studioSimpleEditor.hidden = mode !== "simple";
      studioMarkdownArea.hidden = mode !== "md";
      studioEditorHint.textContent = mode === "simple"
        ? "直接输入 · 选中文字设置格式 · 拖动行首图标排序"
        : "支持 # 标题、列表与正文；**加粗**、`代码`、[链接](https://…)、<u>下划线</u>。";
      if (mode === "md") {
        studioMarkdownArea.value = serializeStudioLines(studioLines);
        studioMarkdownArea.scrollTop = 0;
      } else {
        renderStudioEditor();
      }
    }
    function studioNotify(message, title, tone) {
      if (typeof window.setStatus === "function") window.setStatus(message, title, tone);
    }

    /* ── 初始化 ── */
    restoreStudioLayout();
    studioAddButton = ensureStudioAddButton();
    syncStudioLibraryMode();
    loadStudioDocs();
    if (!studioDocs.items.length) {
      studioActiveId = "";
      studioLines = [];
      renderStudioGallery();
      syncStudioSettingsControls();
      renderStudioEditor();
      syncStudioSaved();
      resetStudioHistory();
      renderStudioPages();
      requestAnimationFrame(() => { syncStudioZoom(); syncStudioLibraryMode(); });
    } else {
      studioActiveId = studioDocs.activeId;
      const doc = activeStudioDoc();
      studioLines = doc ? parseStudioLines(doc.markdown) : [];
      markContactLine(studioLines);
      renderStudioGallery();
      syncStudioSettingsControls();
      applyStudioCustomCss();
      renderStudioEditor();
      syncStudioSaved();
      resetStudioHistory();
      renderStudioPages();
      requestAnimationFrame(() => { syncStudioZoom(); syncStudioLibraryMode(); });
    }
    saveStudioDocs();

    studioDocName.addEventListener("input", () => {
      const doc = activeStudioDoc();
      if (!doc) return;
      doc.name = studioDocName.value.trim() || "未命名简历";
      doc.updatedAt = studioTimestamp();
      saveStudioDocs();
      studioSavedState.textContent = "已保存";
      studioSavedState.title = `最近保存：${doc.updatedAt}`;
      pushStudioHistory();
    });
    studioDocToggle.addEventListener("click", () => {
      const open = studioDocMenu.hidden;
      studioDocMenu.hidden = !open;
      studioDocToggle.setAttribute("aria-expanded", String(open));
      if (open) renderStudioDocMenu();
    });
    studioNewButton.addEventListener("click", () => {
      studioDocMenu.hidden = true;
      createStudioDoc(uniqueStudioName("我的简历"), RS_BLANK_MARKDOWN);
      studioDocName.focus();
      studioDocName.select();
    });
    studioUndoButton.addEventListener("click", undoStudio);
    studioRedoButton.addEventListener("click", redoStudio);
    studioEditorToggle.addEventListener("click", toggleStudioEditor);
    studioLibraryToggle.addEventListener("click", toggleStudioLibrary);
    studioLibraryHeadingToggle.addEventListener("click", toggleStudioLibrary);
    studioLibraryExpand.addEventListener("click", toggleStudioLibrary);
    studioFileMenuButton.addEventListener("click", event => {
      event.stopPropagation();
      const open = studioFileMenu.hidden;
      studioFileMenu.hidden = !open;
      studioFileMenuButton.setAttribute("aria-expanded", String(open));
    });
    studioBackupButton.addEventListener("click", () => {
      const doc = activeStudioDoc();
      if (!doc) return;
      downloadStudioFile(`${doc.name}.json`, JSON.stringify(doc, null, 2), "application/json");
      studioFileMenu.hidden = true;
      studioNotify("已下载可编辑备份。", "已下载", "is-success");
    });
    studioExportMdButton.addEventListener("click", () => {
      const doc = activeStudioDoc();
      if (!doc) return;
      downloadStudioFile(`${doc.name}.md`, serializeStudioLines(studioLines), "text/markdown");
      studioFileMenu.hidden = true;
      studioNotify("Markdown 已导出到本地。", "已导出", "is-success");
    });
    studioImportFileButton.addEventListener("click", () => { studioFile.click(); studioFileMenu.hidden = true; });
    studioUploadResumeButton.addEventListener("click", () => studioFile.click());
    studioFile.addEventListener("change", () => importStudioFile(studioFile.files && studioFile.files[0]));
    studioPrintButton.addEventListener("click", printStudioResume);
    studioModeSimple.addEventListener("click", () => setStudioMode("simple"));
    studioModeMarkdown.addEventListener("click", () => setStudioMode("md"));
    studioMarkdownArea.addEventListener("input", () => {
      studioLines = parseStudioLines(studioMarkdownArea.value, studioLines);
      const doc = activeStudioDoc();
      if (!doc) return;
      markContactLine(studioLines);
      doc.markdown = serializeStudioLines(studioLines);
      doc.updatedAt = studioTimestamp();
      saveStudioDocs();
      syncStudioSaved();
      pushStudioHistory();
      scheduleStudioRender();
    });
    bindStudioHistoryKeys(studioMarkdownArea);
    studioColor.addEventListener("input", applyStudioSettingsFromDom);
    studioAccent.addEventListener("input", applyStudioSettingsFromDom);
    studioMarginTop.addEventListener("input", applyStudioSettingsFromDom);
    studioMarginLeft.addEventListener("input", applyStudioSettingsFromDom);
    studioFont.addEventListener("change", () => {
      applyStudioSettingsFromDom();
      document.fonts?.ready.then(() => renderStudioPages());
    });
    studioDensity.addEventListener("change", () => {
      if (studioDensity.value === "custom") return;
      const doc = activeStudioDoc();
      if (!doc) return;
      const next = applyStudioDensityTo(settingsFor(doc), studioDensity.value);
      applyStudioSettings(next);
    });
    studioTypeButton.addEventListener("click", openStudioTypeModal);
    studioCssButton.addEventListener("click", openStudioCssModal);
    studioPhotoButton.addEventListener("click", () => { studioPendingImageKind = "证件照"; studioImageFile.click(); });
    studioLogoButton.addEventListener("click", () => { studioPendingImageKind = "校徽 / Logo"; studioImageFile.click(); });
    studioImageFile.addEventListener("change", () => handleStudioImage(studioImageFile.files && studioImageFile.files[0]));
    studioZoomSlider.addEventListener("input", () => {
      studioAutoZoom = false;
      studioZoom = Number(studioZoomSlider.value) / 100;
      applyStudioZoom();
    });
    studioZoomReset.addEventListener("click", fitStudioZoom);
    studioTabTemplates.addEventListener("click", () => {
      studioTabTemplates.setAttribute("aria-selected", "true");
      studioTabModules.setAttribute("aria-selected", "false");
      studioTemplateGallery.hidden = false;
      studioModuleList.hidden = true;
    });
    studioTabModules.addEventListener("click", () => {
      studioTabTemplates.setAttribute("aria-selected", "false");
      studioTabModules.setAttribute("aria-selected", "true");
      studioTemplateGallery.hidden = true;
      studioModuleList.hidden = false;
      if (!studioModuleList.children.length) renderStudioModules();
    });
    studioEditorResizer.addEventListener("pointerdown", event => startStudioResize(event, "editor"));
    studioLibraryResizer.addEventListener("pointerdown", event => startStudioResize(event, "library"));
    for (const [resizer, side] of [[studioEditorResizer, "editor"], [studioLibraryResizer, "library"]]) {
      resizer.addEventListener("keydown", event => {
        if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
        event.preventDefault();
        const property = side === "editor" ? "--rs-editor-width" : "--rs-library-width";
        const current = Number(getComputedStyle(studioPanel).getPropertyValue(property).replace("px", "")) || (side === "editor" ? 340 : 220);
        const next = Math.max(220, Math.min(620, current + (event.key === "ArrowLeft" ? -20 : 20)));
        studioPanel.style.setProperty(property, `${next}px`);
        saveStudioLayout();
        scheduleStudioZoomSync();
      });
    }
    studioPages.addEventListener("click", event => {
      if (event.target.closest("a")) event.preventDefault();
      const row = event.target.closest(".rs-flow-row");
      if (row && row.dataset.lineId) {
        selectStudioLine(row.dataset.lineId, false);
        return;
      }
      if (!event.target.closest(".rs-picture")) clearStudioPictureSelection();
    });
    studioWorkspace.addEventListener("click", event => {
      if (!event.target.closest(".rs-picture") && !event.target.closest(".rs-flow-row")) clearStudioPictureSelection();
    });
    document.addEventListener("click", event => {
      if (!event.target.closest(".rs-doc-switch") && !studioDocMenu.hidden) {
        studioDocMenu.hidden = true;
        studioDocToggle.setAttribute("aria-expanded", "false");
      }
      if (!event.target.closest(".rs-file-wrap") && !studioFileMenu.hidden) {
        studioFileMenu.hidden = true;
        studioFileMenuButton.setAttribute("aria-expanded", "false");
      }
      if (!event.target.closest(".rs-picture")) clearStudioPictureSelection();
    });
    document.addEventListener("selectionchange", refreshStudioSelectionTools);
    document.addEventListener("keydown", event => {
      if (event.key !== "Escape") return;
      closeStudioLineMenu();
      hideStudioSelectionTools();
      closeStudioModal();
      studioDocMenu.hidden = true;
      studioDocToggle.setAttribute("aria-expanded", "false");
      studioFileMenu.hidden = true;
      studioFileMenuButton.setAttribute("aria-expanded", "false");
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) scheduleStudioZoomSync();
    });
    window.addEventListener("resize", () => {
      syncStudioLibraryMode();
      scheduleStudioZoomSync();
      if (studioLineMenu) closeStudioLineMenu();
    });
    if (typeof ResizeObserver === "function") {
      studioResizeObserver = new ResizeObserver(scheduleStudioZoomSync);
      studioResizeObserver.observe(studioWorkspace);
      studioResizeObserver.observe(studioLibrary);
    }
    document.fonts?.ready.then(() => {
      renderStudioPages();
      syncStudioZoom();
    });
    requestAnimationFrame(() => { syncStudioLibraryMode(); syncStudioZoom(); });
