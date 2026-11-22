const GROUPS = [
  { id: "basic", title: "基本信息", path: "basic", summary: value => value?.name || value?.email || "个人基础资料" },
  { id: "job_intent", title: "求职意向", path: "job_intent", summary: value => value?.target_role || value?.preferred_location || "求职方向与期望" },
  { id: "education", title: "教育经历", path: "education", summary: value => `${value.length} 条教育记录` },
  { id: "experience", title: "工作经历", path: "experience", summary: value => `${value.length} 条工作记录` },
  { id: "internships", title: "实习经历", path: "internships", summary: value => `${value.length} 条实习记录` },
  { id: "campus_experience", title: "在校经历", path: "campus_experience", summary: value => `${value.length} 条在校记录` },
  { id: "projects", title: "项目经历", path: "projects", summary: value => `${value.length} 条项目记录` },
  { id: "skills", title: "技能与证书", paths: ["skills", "certificates", "language_skills", "computer_skills"], summary: value => `${value.length} 条技能或证书` },
  { id: "awards", title: "获奖情况", path: "awards", summary: value => `${value.length} 条获奖记录` },
  { id: "self", title: "自我评价", path: "self_evaluation", summary: value => value ? "已保存一段自我评价" : "暂无内容" },
  { id: "other", title: "其他字段", paths: ["application_extra", "hobbies", "portfolio", "competitions", "publications", "patents", "family_members", "other"], summary: value => `${value.length} 条其他资料` }
];
const LABELS = {
  name: "姓名", pinyin_name: "姓名拼音", former_name: "曾用名", email: "邮箱", phone: "手机号码", birth_date: "出生日期", gender: "性别", city: "城市", target_role: "目标职位", preferred_location: "期望工作地点", expected_salary: "期望薪资", work_years: "工作年限", expected_start_date: "预计入职时间",
  school: "学校", college: "学院", degree: "学位", education_level: "学历", major: "专业", courses: "专业课程", graduation_month: "毕业时间", gpa: "GPA", major_rank: "专业排名", advisor: "导师", thesis: "毕业论文", research_direction: "研究方向", start_date: "开始时间", end_date: "结束时间", time_range: "就读时间",
  company: "公司", title: "职位名称", role: "职位名称", start_date: "开始时间", end_date: "结束时间", summary: "工作职责／成果／内容", achievements: "工作职责／成果／内容", salary: "薪资",
  responsibility: "本人职责", outcomes: "项目成果", description: "项目描述", text: "技能", date: "日期", level: "等级", certificate: "证书", number: "证书编号", language: "外语语种", proficiency: "熟练程度"
};
const ALIASES = {
  name: ["姓名", "name"], pinyin_name: ["姓名拼音", "拼音姓名"], email: ["邮箱", "email"], phone: ["手机", "手机号码", "电话", "联系电话"], id_type: ["证件类型", "证件", "身份证类型", "id type"], website: ["个人网站", "网站", "主页", "website"], birth_date: ["出生日期", "出生年月", "生日"], gender: ["性别"], political_status: ["政治面貌"], city: ["所在地", "当前所在城市"],
  target_role: ["目标职位", "应聘职位", "期望职位"], preferred_location: ["期望工作地点", "意向工作地点", "期望城市"], expected_salary: ["期望薪资", "期望月薪"], work_years: ["工作经验", "工作年限"], expected_start_date: ["预计入职时间", "到岗时间"],
  school: ["学校", "院校", "毕业院校"], degree: ["学位"], education_level: ["学历", "最高学历"], start_date: ["开始时间", "入学时间"], end_date: ["结束时间", "毕业时间"], time_range: ["就读时间", "起止时间"], major: ["专业", "所学专业"], college: ["学院", "院系"], courses: ["专业课程"], graduation_month: ["毕业时间"], gpa: ["gpa", "成绩"], major_rank: ["专业排名"], thesis: ["毕业论文"], research_direction: ["研究方向"],
  company: ["公司名称", "最近公司", "公司", "工作单位", "雇主"], summary: ["工作职责", "工作成果", "工作内容", "工作描述", "职责描述", "实习内容", "个人介绍", "自我介绍"], achievements: ["工作职责", "工作成果", "工作内容", "工作描述", "职责描述", "实习内容", "工作业绩", "项目成果"], salary: ["当前薪资", "工资", "薪资"],
  responsibility: ["项目中职责", "本人职责", "职责"], outcomes: ["项目成果"], text: ["技能", "专业技能", "技能特长"], date: ["获奖时间"], level: ["奖励等级"], language: ["语言类型", "外语语种", "外语"], proficiency: ["掌握程度", "熟练程度"], listening_speaking: ["听说", "听说能力"], reading_writing: ["读写", "读写能力"], certificate: ["证书名称"], self_evaluation: ["自我描述", "自我评价", "简介"]
};

let profile = null;
let currentTab = null;
let collectFields = [];
let collectMissingCount = 0;
let collectPreviewExpanded = true;
let profileUpdatedAt = "";

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("refresh").addEventListener("click", load);
  document.getElementById("smart-fill").addEventListener("click", smartFill);
  document.getElementById("collect-page").addEventListener("click", collectPage);
  document.getElementById("cancel-collect").addEventListener("click", closeCollectPreview);
  document.getElementById("save-collect").addEventListener("click", saveCollected);
  document.getElementById("toggle-collect-preview").addEventListener("click", () => {
    setCollectPreviewExpanded(!collectPreviewExpanded);
  });
  document.getElementById("search").addEventListener("input", renderFieldGroups);
  load();
});

async function load() {
  setConnection("正在连接 Dashboard…", false);
  document.getElementById("page-badge").textContent = "检测中";
  try {
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    currentTab = tabs[0] || null;
    const result = await chrome.runtime.sendMessage({ type: "getResumeProfile" });
    if (!result?.ok) {
      const error = new Error(result?.message || "读取 Dashboard 资料失败");
      error.code = result?.code || "PROFILE_READ_FAILED";
      throw error;
    }
    profile = result.profile?.profile || null;
    if (!profile) throw new Error("Dashboard 尚未确认并保存简历资料");
    profileUpdatedAt = result.profile?.updated_at || result.profile?.confirmed_at || "";
    setConnection(profileUpdatedAt ? `Dashboard 已连接 · 资料更新于 ${formatProfileTime(profileUpdatedAt)}` : "Dashboard 已连接", true);
    renderFieldGroups();
    document.getElementById("profile-empty").hidden = true;
    try { await inspectPage(); }
    catch (error) {
      document.getElementById("page-badge").textContent = "识别失败";
      document.getElementById("form-summary").textContent = error?.message || "无法检查此页面的表单。";
    }
  } catch (error) {
    profile = null;
    const emptyMessage = document.getElementById("profile-empty-message");
    if (error?.code === "PROFILE_NOT_CONFIRMED") {
      setConnection("Dashboard 已连接", true);
      emptyMessage.textContent = "Dashboard 尚未确认并保存简历资料。请先导入简历并确认资料。";
      document.getElementById("form-summary").textContent = "资料确认后，扩展才能读取并填写网页表单。";
    } else if (error?.code === "PROTOCOL_INCOMPATIBLE") {
      setConnection("扩展与本机助手版本不兼容", false);
      emptyMessage.textContent = "本机助手与浏览器扩展协议不兼容。请更新扩展和 Dashboard/helper 后重试。";
      document.getElementById("form-summary").textContent = "当前无法读取资料；请更新后重新加载扩展。";
    } else if (error?.code === "DASHBOARD_UNAVAILABLE") {
      setConnection("无法连接本机 Dashboard", false);
      emptyMessage.textContent = "本机 Dashboard/helper 未响应。请启动 Dashboard 后刷新扩展侧栏。";
      document.getElementById("form-summary").textContent = "启动本机 Dashboard 后，点击右上角刷新按钮重试。";
    } else {
      setConnection(error?.message || "资料读取失败", false);
      emptyMessage.textContent = "读取资料失败。请检查本机 Dashboard 状态后刷新重试。";
      document.getElementById("form-summary").textContent = error?.message || "请启动本地 Dashboard，并在其中保存简历资料。";
    }
    document.getElementById("profile-empty").hidden = false;
    document.getElementById("field-groups").replaceChildren();
  }
}

function formatProfileTime(value) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "时间未知";
  return new Intl.DateTimeFormat("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).format(date);
}

async function collectPage() {
  const button = document.getElementById("collect-page");
  button.disabled = true;
  button.textContent = "正在检查页面…";
  try {
    currentTab = await getActiveTab();
    const result = await chrome.runtime.sendMessage({ type: "collectPageProfileFields", tabId: currentTab.id });
    if (!result?.ok) throw new Error(result?.message || "页面资料读取失败");
    collectFields = (result.fields || []).map(field => ({ ...field, selected: true, saveStatus: "" }));
    collectMissingCount = Number(result.missingCount) || 0;
    collectPreviewExpanded = true;
    const frameWarning = result.frameFailures?.length
      ? `有 ${result.frameFailures.length} 个页面区域未能读取，部分字段可能缺失。` : "";
    if (!collectFields.length) {
      closeCollectPreview();
      feedback([emptyCollectionFeedback(result.scanCounts, collectMissingCount), frameWarning].filter(Boolean).join(" "), Boolean(frameWarning));
      return;
    }
    if (frameWarning) feedback(frameWarning, true);
    renderCollectPreview();
  } catch (error) { feedback(error?.message || "页面资料读取失败", true); }
  finally { button.disabled = false; button.textContent = "收集本页资料"; }
}

function emptyCollectionFeedback(counts, legacyMissingCount = 0) {
  if (!counts || typeof counts !== "object") {
    return legacyMissingCount
      ? `没有可保存项目；${legacyMissingCount} 个字段暂时无法读取值。`
      : "没有发现 Dashboard 中缺少的已填写资料。";
  }
  const candidateCount = Number(counts.candidateCount) || 0;
  const knownCount = Number(counts.knownCount) || 0;
  const unreadableCount = Number(counts.unreadableCount) || 0;
  const unlabeledCount = Number(counts.unlabeledCount) || 0;
  if (!candidateCount) return "当前页面没有发现可检查的表单控件。请打开招聘表单后重试。";
  const reasons = [];
  if (knownCount) reasons.push(`${knownCount} 个字段已有资料或已由扩展填写`);
  if (unreadableCount) reasons.push(`${unreadableCount} 个字段暂时无法读取，展开或加载表单后可重试`);
  if (unlabeledCount) reasons.push(`${unlabeledCount} 个控件暂时无法识别字段名称`);
  return reasons.length
    ? `扫描了 ${candidateCount} 个表单控件，没有新的可保存资料：${reasons.join("；")}。`
    : `扫描了 ${candidateCount} 个表单控件，但没有可安全收集的资料。请确认表单已展开并检查字段标签。`;
}

function renderCollectPreview() {
  const preview = document.getElementById("collect-preview");
  const container = document.getElementById("collect-fields");
  container.replaceChildren();
  document.getElementById("collect-count").textContent = `${collectFields.length} 项`;
  const duplicateCounts = new Map();
  collectFields.forEach(field => {
    const key = collectDuplicateKey(field);
    duplicateCounts.set(key, (duplicateCounts.get(key) || 0) + 1);
  });
  document.getElementById("collect-note").textContent = `保存到本机 Dashboard 的自定义资料；不会自动修改标准资料字段。已保存的资料不会被覆盖。${collectMissingCount ? `另有 ${collectMissingCount} 个字段暂时无法读取值，未加入保存列表。` : ""}`;
  collectFields.forEach((field, index) => {
    const row = document.createElement("article");
    row.className = "collect-field";
    const label = document.createElement("label");
    label.className = "collect-field-label";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = field.selected;
    checkbox.addEventListener("change", () => {
      collectFields[index].selected = checkbox.checked;
      updateCollectSaveButton();
    });
    const title = document.createElement("strong");
    title.textContent = field.label;
    const module = document.createElement("small");
    const source = [field.section || (field.sectionAmbiguous ? "区块归属不确定" : "未识别区块"), field.module || "其他资料",
      field.frameHost ? `来源 ${field.frameHost}` : ""].filter(Boolean).join(" · ");
    const duplicateCount = duplicateCounts.get(collectDuplicateKey(field)) || 0;
    module.textContent = `${source}${duplicateCount > 1 ? ` · 同类候选 ${duplicateCount} 项` : ""}`;
    label.append(checkbox, title, module);
    const value = document.createElement("textarea");
    value.rows = Math.min(5, Math.max(2, Math.ceil(field.value.length / 42)));
    value.value = field.value;
    value.setAttribute("aria-label", `${field.label}的值`);
    value.addEventListener("input", () => {
      collectFields[index].value = value.value;
      updateCollectSaveButton();
    });
    row.append(label, value);
    if (field.saveStatus) {
      const status = document.createElement("small");
      status.className = `collect-save-status ${field.saveStatus}`;
      status.textContent = `${field.saveStatus === "saved" ? "已保存为自定义资料" : field.saveStatus === "skipped" ? "已存在，保留原资料" : "保存失败"}${field.saveReason ? `：${field.saveReason}` : ""}`;
      row.append(status);
    }
    container.append(row);
  });
  updateCollectSaveButton();
  updateCollectCompletion();
  setCollectPreviewExpanded(collectPreviewExpanded);
  preview.hidden = false;
  preview.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function updateCollectSaveButton() {
  const saveButton = document.getElementById("save-collect");
  const pending = collectFields.some(field => field.selected && String(field.value || "").trim()
    && !["saved", "skipped"].includes(field.saveStatus));
  saveButton.disabled = !pending;
  saveButton.textContent = pending
    ? (collectFields.some(field => field.saveStatus === "error") ? "重试未保存项目" : "保存所选资料")
    : (collectFields.some(field => ["saved", "skipped"].includes(field.saveStatus)) ? "保存完成" : "保存所选资料");
  updateCollectCompletion();
}

function updateCollectCompletion() {
  const hasSaved = collectFields.some(field => ["saved", "skipped"].includes(field.saveStatus));
  const hasPending = collectFields.some(field => field.selected && String(field.value || "").trim()
    && !["saved", "skipped"].includes(field.saveStatus));
  document.getElementById("collect-completion").hidden = !hasSaved || hasPending
    || collectFields.some(field => field.saveStatus === "error");
}

function setCollectPreviewExpanded(expanded) {
  collectPreviewExpanded = Boolean(expanded);
  document.getElementById("collect-preview-body").hidden = !collectPreviewExpanded;
  const toggle = document.getElementById("toggle-collect-preview");
  toggle.setAttribute("aria-expanded", String(collectPreviewExpanded));
  toggle.textContent = collectPreviewExpanded ? "收起" : "展开";
}

function closeCollectPreview() {
  document.getElementById("collect-preview").hidden = true;
  collectPreviewExpanded = true;
  collectFields = [];
  collectMissingCount = 0;
}

function collectDuplicateKey(field) {
  const normalize = value => String(value || "").normalize("NFKC").toLocaleLowerCase().replace(/[\s\u3000\p{P}\p{S}]/gu, "");
  return [normalize(field.label), field.module || "other", Number(field.recordIndex) || 0].join("|");
}

async function saveCollected() {
  const fields = collectFields.filter(field => field.selected && String(field.value || "").trim()
    && !["saved", "skipped"].includes(field.saveStatus));
  if (!fields.length) { feedback("请至少选择一项非空资料。", true); return; }
  const button = document.getElementById("save-collect");
  button.disabled = true;
  button.textContent = "正在保存…";
  try {
    const result = await chrome.runtime.sendMessage({ type: "saveCollectedProfileFields", tabId: currentTab?.id, fields });
    if (!result?.ok) throw new Error(result?.error || result?.message || "本机资料保存失败");
    const saved = Number(result.saved) || 0;
    const skipped = Number(result.skipped) || 0;
    if (Array.isArray(result.results)) {
      let errors = 0;
      const returned = new Set();
      result.results.forEach(item => {
        const index = Number(item.index);
        const field = fields[index];
        if (!field) return;
        returned.add(index);
        field.saveStatus = ["saved", "skipped", "error"].includes(item.status) ? item.status : "error";
        field.saveReason = String(item.reason || "").slice(0, 180);
        if (field.saveStatus === "error") errors += 1;
      });
      fields.forEach((field, index) => {
        if (returned.has(index)) return;
        field.saveStatus = "error";
        field.saveReason = "服务端未返回此项结果，可重试";
        errors += 1;
      });
      renderCollectPreview();
      if (errors === 0) setCollectPreviewExpanded(false);
      feedback(`收集结果：保存 ${saved} 项，已有资料保留 ${skipped} 项${errors ? `，失败 ${errors} 项` : ""}。已保存内容作为自定义资料，可在 Dashboard 中查看。`, errors > 0);
    } else {
      closeCollectPreview();
      feedback(`已保存 ${saved} 项${skipped ? `，${skipped} 项资料已存在并保留` : ""}。收集内容作为自定义资料保存，可在 Dashboard 中查看。`);
    }
    if (result.profile?.profile) {
      profile = result.profile.profile;
      profileUpdatedAt = result.profile.updated_at || result.profile.confirmed_at || profileUpdatedAt;
      setConnection(profileUpdatedAt ? `Dashboard 已连接 · 资料更新于 ${formatProfileTime(profileUpdatedAt)}` : "Dashboard 已连接", true);
      renderFieldGroups();
    }
  } catch (error) { feedback(error?.message || "本机资料保存失败", true); }
  finally {
    if (button.textContent === "正在保存…") {
      button.disabled = false;
      button.textContent = "重试未保存项目";
    }
  }
}

async function inspectPage() {
  currentTab = await getActiveTab();
  if (!currentTab?.id || !/^https?:/i.test(currentTab.url || "")) {
    document.getElementById("page-title").textContent = "当前页面不可填写";
    document.getElementById("page-badge").textContent = "不可用";
    document.getElementById("form-summary").textContent = "请切换到招聘网站的普通网页后重试。";
    return;
  }
  const page = await chrome.runtime.sendMessage({ type: "recognizePage", url: currentTab.url });
  document.getElementById("page-title").textContent = page?.label || new URL(currentTab.url).hostname;
  const result = await chrome.runtime.sendMessage({ type: "autofillCurrentPage", tabId: currentTab.id });
  if (!result?.ok) throw new Error(result?.message || "表单识别失败");
  // The worker returns flattened scan counters plus a boolean `scan` marker;
  // older builds may return the counters nested under `scan`. Do not treat the
  // boolean marker as the result object, or every counter reads as zero.
  const scan = result.scan && typeof result.scan === "object" ? result.scan : result;
  document.getElementById("page-badge").textContent = scan.total ? "发现表单" : "无表单";
  document.getElementById("form-summary").textContent = scan.total
    ? `发现 ${scan.total} 个字段，可尝试一键填写。`
    : `扫描器 v${chrome.runtime.getManifest().version}：未发现可见字段（脚本版本 ${(scan.contentScriptRevisions || []).join("、") || "未知"}；内容遍历 ${scan.rawControls || 0}，脚本直查 ${scan.contentDocumentControls || 0}，浏览器直查 ${scan.probeControls || 0}，form-root ${scan.formRoot ? "有" : "无"}；frame ${scan.frames || 0}，内嵌 ${scan.iframeCount || 0}；来源：${(scan.frameHosts || []).join("、") || "未知"}）。`;
}

async function smartFill() {
  const button = document.getElementById("smart-fill");
  const diagnostics = document.getElementById("fill-diagnostics");
  diagnostics.hidden = true;
  document.getElementById("diagnostic-fields").replaceChildren();
  button.disabled = true;
  button.textContent = "正在填写…";
  try {
    currentTab = await getActiveTab();
    if (!/^https?:/i.test(currentTab.url || "")) throw new Error("请切换到招聘网站的普通网页后重试。");
    const result = await chrome.runtime.sendMessage({ type: "autofillCurrentPage", tabId: currentTab?.id, overwrite: false });
    if (!result) throw new Error("页面没有返回填写结果，请刷新页面后重试。");
    if (!result.ok && !(result.diagnostics || []).length) throw new Error(result.message || "没有可填写字段");
    const semanticNote = result.semanticMatched
      ? `模型补充匹配 ${result.semanticMatched} 项。`
      : !result.semanticRequested ? ""
        : result.semanticCandidateCount > 0 && result.semanticValidCandidateCount === 0
          ? `模型返回 ${result.semanticCandidateCount} 个候选，但都未通过模块、记录或控件校验。`
          : result.semanticValidCandidateCount > 0
            ? "候选与其他字段冲突，已跳过。"
            : "模型没有返回可用候选。";
    const warning = result.semanticWarning ? ` ${result.semanticWarning}` : "";
    const frameWarning = result.frameFailures?.length
      ? ` 部分页面区域未响应（${result.frameFailures.length} 处），可能还有字段未处理。` : "";
    const filled = result.filled || 0;
    const noFillReasons = [
      result.alreadyFilled ? `已有内容未覆盖 ${result.alreadyFilled} 项` : "",
      result.failed ? `控件填写失败 ${result.failed} 项` : ""
    ].filter(Boolean);
    const summary = filled
      ? `填写完成：成功 ${filled} 项，已有内容未覆盖 ${result.alreadyFilled || 0} 项，控件填写失败 ${result.failed || 0} 项。`
      : `本次没有成功填写字段：${noFillReasons.join("，") || "没有找到可用匹配"}。`;
    const recordNote = result.recordDiagnostics?.length ? ` ${result.recordDiagnostics.join("；")}` : "";
    feedback(`${summary}${semanticNote ? ` ${semanticNote}` : ""}${warning}${recordNote}${frameWarning}`,
      !filled && Boolean(result.failed) || Boolean(frameWarning));
    renderDiagnostics(result.diagnostics || []);
    await inspectPage();
  } catch (error) { feedback(error?.message || "填写失败，请重试", true); }
  finally { button.disabled = false; button.textContent = "✦ 一键智能填写"; }
}

async function getActiveTab() {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  const tab = tabs[0];
  if (!tab?.id) throw new Error("没有找到当前网页标签，请重新打开招聘页面后重试。");
  return tab;
}

function renderDiagnostics(fields) {
  const details = document.getElementById("fill-diagnostics");
  const container = document.getElementById("diagnostic-fields");
  if (!fields.length) return;
  for (const field of fields) {
    const row = document.createElement("div");
    row.className = "diagnostic-field";
    const label = document.createElement("strong");
    label.textContent = field.label || "未命名字段";
    const status = document.createElement("span");
    status.textContent = `${field.status || "未知"} · ${field.kind || "控件"}`;
    const reason = document.createElement("small");
    reason.textContent = diagnosticDetails(field).join(" · ");
    row.append(label, status, reason);
    container.append(row);
  }
  details.hidden = false;
}

function diagnosticDetails(field = {}) {
  const moduleNames = {
    basic: "基本信息", job_intent: "求职意向", education: "教育经历", experience: "工作经历",
    internships: "实习经历", campus_experience: "在校经历", projects: "项目经历",
    language_skills: "语言能力", awards: "获奖经历", self_evaluation: "自我描述",
    other: "其他字段"
  };
  const details = [];
  if (field.module) details.push(moduleNames[field.module] || String(field.module));
  const rawRecordIndex = field.recordIndex;
  const hasRecordIndex = typeof rawRecordIndex === "number"
    || typeof rawRecordIndex === "string" && rawRecordIndex.trim() !== "";
  const recordIndex = hasRecordIndex ? Number(rawRecordIndex) : NaN;
  if (hasRecordIndex && Number.isInteger(recordIndex) && recordIndex >= 0) {
    details.push(`第 ${recordIndex + 1} 条`);
  }
  const source = String(field.source || field.matchSource || "").trim();
  const reason = String(field.reason || "").trim();
  if (source && source !== reason) details.push(`来源：${source}`);
  if (reason) details.push(reason);
  return details;
}

function groupRecords(group) {
  if (group.paths) return group.paths.flatMap(path => normalizePathRecords(profile?.[path], path).map((record, index) => ({ record, path, index })));
  return normalizePathRecords(profile?.[group.path], group.path).map((record, index) => ({ record, path: group.path, index }));
}

function normalizePathRecords(value, path) {
  if (typeof value === "string" && value.trim()) return [{ [path]: value }];
  return normalizeRecords(value);
}

function normalizeRecords(value) {
  if (Array.isArray(value)) return value.filter(item => item && typeof item === "object");
  if (value && typeof value === "object") return Object.values(value).some(isDisplayable) ? [value] : [];
  return isDisplayable(value) ? [{ value }] : [];
}

function fieldRow(label, value, fill, replace = fill) {
  const row = document.createElement("div"); row.className = "field-row";
  const content = document.createElement("div"); content.className = "field-content";
  const name = document.createElement("span"); name.className = "field-name"; name.textContent = label;
  const text = document.createElement("span"); text.className = "field-value"; text.textContent = value;
  const controls = document.createElement("div"); controls.className = "field-actions";
  controls.append(makeButton("填写", "text-button", fill), makeButton("替换", "text-button", replace));
  content.append(name, text); row.append(content, controls); return row;
}

function renderFieldGroups() {
  const container = document.getElementById("field-groups");
  if (!profile) return;
  const query = document.getElementById("search").value.trim().toLocaleLowerCase();
  container.replaceChildren();
  let total = 0;
  let visibleTotal = 0;
  const canonicalSignatures = canonicalProfileSignatures();
  for (const group of GROUPS) {
    const moduleFields = [];
    let moduleTotal = 0;
    for (const { record, path, index } of groupRecords(group)) {
      const context = recordContext(path, record, index);
      const entries = flattenEntries(record, "", path);
      total += entries.length;
      moduleTotal += entries.length;
      for (const entry of entries) {
        if (entry.custom && isCanonicalDuplicate(entry, canonicalSignatures)) {
          moduleTotal -= 1;
          total -= 1;
          continue;
        }
        if (["experience", "internships"].includes(path) && entry.key === "summary" && record.achievements) {
          moduleTotal -= 1;
          total -= 1;
          continue;
        }
        const label = context ? `${context} · ${entry.label}` : entry.label;
        if (query && !`${label} ${entry.value}`.toLocaleLowerCase().includes(query)) continue;
        moduleFields.push(fieldRow(label, entry.value,
          () => fillValue(entry.label, entry.raw, entry.key, path),
          () => fillValue(entry.label, entry.raw, entry.key, path, true)));
      }
    }
    if (!moduleFields.length) continue;
    visibleTotal += moduleFields.length;
    const details = document.createElement("details");
    details.className = "field-group";
    const summary = document.createElement("summary");
    summary.textContent = `${group.title} · ${query ? `${moduleFields.length} / ${moduleTotal}` : moduleTotal} 个字段`;
    summary.addEventListener("click", () => {
      if (details.open) return;
      container.querySelectorAll(".field-group[open]").forEach(openGroup => {
        openGroup.open = false;
      });
    });
    details.append(summary, ...moduleFields);
    container.append(details);
  }
  document.getElementById("profile-count").textContent = query ? `${visibleTotal} / ${total} 个字段` : `${total} 个字段`;
}

function recordContext(path, record, index) {
  if (["basic", "job_intent", "application_extra", "self_evaluation", "hobbies", "other"].includes(path)) return "";
  const title = recordTitle(record, index);
  return title.startsWith("记录 ") ? `${GROUPS.find(group => group.path === path || group.paths?.includes(path))?.title || keyLabel(path)} · ${title}` : title;
}

async function fillValue(label, value, key, path = "", overwrite = false) { await fillValues([{ label, value: stringifyValue(value), keys: aliasesFor(path, key, label) }], overwrite); }
async function fillValues(values, overwrite = false) {
  feedback("正在处理当前选中的网页输入框…");
  try {
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    currentTab = tabs[0] || currentTab;
    let responseTimeout;
    let result;
    try {
      result = await Promise.race([
        chrome.runtime.sendMessage({ type: "fillProfileValues", tabId: currentTab?.id, values, overwrite }),
        new Promise((_, reject) => {
          responseTimeout = setTimeout(() => reject(new Error("扩展后台暂未响应，请重新加载扩展后重试。")), 10000);
        })
      ]);
    } finally {
      clearTimeout(responseTimeout);
    }
    const targetNote = result?.targetLabel ? `目标字段“${result.targetLabel}”：` : "";
    if (!result?.ok) throw new Error(`${targetNote}${result?.message || "页面未找到匹配的空字段"}`);
    feedback(result.filled
      ? `${targetNote}已填写 ${result.filled} 项，跳过 ${result.skipped || 0} 项，未匹配 ${result.failed || 0} 项。`
      : result.skipped
        ? `${targetNote}没有修改页面：${result.skipped} 个匹配字段已有内容或控件暂不支持。`
        : `${targetNote}没有找到匹配字段（${result.failed || 0} 项未匹配）。`);
  } catch (error) { feedback(error?.message || "填写失败", true); }
}

function flattenEntries(value, prefix = "", path = "") {
  // Collected page fields are stored together with collection metadata. Show
  // each as one usable field; the metadata describes storage/provenance and
  // is not itself profile data the user can fill into a form.
  if (path === "application_extra" && prefix === "custom_fields" && value && typeof value === "object") {
    return Object.values(value).flatMap(field => {
      if (!field || typeof field !== "object") return [];
      const label = String(field.label || "").trim();
      const recordIndex = Math.max(0, Number(field.record_index) || 0);
      const valueForRecord = field.value ?? field.values?.[String(recordIndex)];
      if (!label || !isDisplayable(valueForRecord)) return [];
      return [{ key: label, label, raw: valueForRecord, value: stringifyValue(valueForRecord), custom: true }];
    });
  }
  if (Array.isArray(value)) return value.flatMap(item => flattenEntries(item, prefix, path));
  if (value && typeof value === "object") return Object.entries(value).flatMap(([key, child]) => flattenEntries(child, key, path));
  if (!isDisplayable(value)) return [];
  const label = displayLabel(path, prefix);
  return [{ key: prefix, label, raw: value, value: stringifyValue(value) }];
}
function isDisplayable(value) { return value !== null && value !== undefined && (typeof value !== "string" || value.trim() !== ""); }
function stringifyValue(value) { return typeof value === "object" ? JSON.stringify(value) : String(value); }
function keyLabel(value) { return String(value || "资料").replaceAll("_", " "); }
function normalizedDisplayText(value) {
  return String(value ?? "").normalize("NFKC").toLocaleLowerCase().replace(/[\s\u3000\p{P}\p{S}]/gu, "");
}
function canonicalProfileSignatures() {
  const signatures = new Set();
  for (const [path, value] of Object.entries(profile || {})) {
    const visibleValue = path === "application_extra" && value && typeof value === "object"
      ? Object.fromEntries(Object.entries(value).filter(([key]) => key !== "custom_fields")) : value;
    for (const entry of flattenEntries(visibleValue, "", path)) {
      const names = [entry.key, entry.label, LABELS[entry.key], ...(ALIASES[entry.key] || [])].filter(Boolean);
      const normalizedValue = normalizedDisplayText(entry.value);
      if (!normalizedValue) continue;
      for (const name of names) signatures.add(`${normalizedDisplayText(name)}\u0000${normalizedValue}`);
    }
  }
  return signatures;
}
function isCanonicalDuplicate(entry, signatures) {
  const label = normalizedDisplayText(entry.label);
  const value = normalizedDisplayText(entry.value);
  return Boolean(label && value && signatures.has(`${label}\u0000${value}`));
}
function displayLabel(path, key) {
  const contextual = {
    internships: { work_type: "实习类型", summary: "实习内容", achievements: "实习内容" },
    campus_experience: { role: "承担角色", summary: "在校经历内容" },
    projects: { name: "项目名称", summary: "项目描述" },
    awards: { name: "奖励名称" }, certificates: { name: "证书名称" },
    patents: { name: "专利名称" }, publications: { title: "论文名称" }
  };
  return contextual[path]?.[key] || LABELS[key] || keyLabel(key);
}
function aliasesFor(path, key, label) {
  const contextual = {
    education: { school: ["学校", "院校", "毕业院校"], degree: ["学位"], major: ["专业", "所学专业"] },
    experience: { company: ["公司名称", "公司", "工作单位", "雇主"], title: ["职位名称", "岗位"], role: ["职位名称", "岗位"], summary: ["工作职责", "工作成果", "工作内容", "工作描述", "职责描述", "实习内容"], achievements: ["工作职责", "工作成果", "工作内容", "工作描述", "职责描述", "实习内容", "工作业绩"] },
    campus_experience: { role: ["职位名称", "岗位"], summary: ["工作内容", "工作描述", "职责"] },
    projects: { name: ["项目名称"], role: ["职责"], summary: ["项目描述"], responsibility: ["项目中职责", "本人职责"] },
    awards: { name: ["奖励名称", "奖项名称"], level: ["奖励等级"] },
    certificates: { name: ["证书名称"] },
    skills: { text: ["技能", "专业技能"] }
  };
  return contextual[path]?.[key] || ALIASES[key] || [label.toLowerCase()];
}
function recordTitle(record, index) { return record.name || record.school || record.company || record.title || record.project || `记录 ${index + 1}`; }
function makeButton(text, className, onClick) { const button = document.createElement("button"); button.type = "button"; button.className = className; button.textContent = text; button.addEventListener("click", event => { event.preventDefault(); event.stopPropagation(); onClick(); }); return button; }
async function copyText(text) {
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text);
    else throw new Error("Clipboard API unavailable");
    feedback("已复制到剪贴板。");
  } catch {
    const input = document.createElement("textarea");
    input.value = text;
    input.setAttribute("readonly", "");
    input.style.position = "fixed";
    input.style.opacity = "0";
    document.body.append(input);
    input.select();
    const copied = document.execCommand("copy");
    input.remove();
    feedback(copied ? "已复制到剪贴板。" : "复制失败，请检查浏览器剪贴板权限。", !copied);
  }
}
function setConnection(text, connected) { const node = document.getElementById("connection"); node.textContent = text; node.classList.toggle("connected", connected); }
function feedback(text, error = false) { const node = document.getElementById("fill-feedback"); node.textContent = text; node.classList.toggle("error", error); }
