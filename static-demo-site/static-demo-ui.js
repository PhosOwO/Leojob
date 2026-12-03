(() => {
  "use strict";
  const data = window.DEMO_DATA;
  if (!data) return;

  const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
  const demoCompanySlugs = {
    "co-goose": { host: "echang", job: "java-backend" },
    "co-universe": { host: "yuzhouchang", job: "ai-application" },
    "co-cat": { host: "maochang", job: "cloud-backend" },
    "co-kangaroo": { host: "daishuchang", job: "fulfillment-backend" },
    "co-dog": { host: "gouchang", job: "supply-chain-data" },
    "co-bear": { host: "xiongchang", job: "search-engineer" },
    "co-pig": { host: "zhuchang", job: "game-server" },
    "co-rice": { host: "michang", job: "iot-backend" },
    "co-flower": { host: "huachang", job: "cloud-engineer" },
    "co-puzzle": { host: "pinchang", job: "data-platform" },
  };
  function demoCompanyHost(company) {
    return `campus.${demoCompanySlugs[company?.id]?.host || "sample"}.example`;
  }
  function demoPageAddress(company, page) {
    const jobSlug = demoCompanySlugs[company?.id]?.job || company?.jobId || "sample-job";
    const path = page === "applications" ? "/candidate/applications"
      : page === "application-form" ? `/jobs/${jobSlug}/apply`
      : page === "job" ? `/jobs/${jobSlug}`
      : page === "opportunity" ? "/campus/jobs" : "/campus";
    return `${demoCompanyHost(company)}${path}`;
  }
  const body = document.body;
  const banner = document.createElement("aside");
  banner.className = "static-demo-banner";
  banner.setAttribute("role", "note");
  banner.innerHTML = `<span class="static-demo-dot" aria-hidden="true"></span><div><strong>虚构数据 · 静态演示</strong><span>不会访问招聘网站或提交真实申请。</span></div><button id="static-demo-reset" type="button">重置</button>`;
  body.insertBefore(banner, document.querySelector(".app-shell"));
  document.querySelector("#static-demo-reset").addEventListener("click", () => window.StaticDemo?.reset());

  const captureTab = document.querySelector("#capturePreviewTab");
  if (captureTab) { captureTab.hidden = false; captureTab.textContent = "捕获体验"; }
  for (const selector of ["#settingsButton", "#syncButton", "#syncJobCatalogButton", "#studioUploadResumeButton", "#applyUploadResume"]) {
    const control = document.querySelector(selector);
    if (control) control.hidden = true;
  }

  const panel = document.querySelector("#capturePreviewPanel");
  const panelTitle = panel?.querySelector(".panel-header h2");
  if (panelTitle) panelTitle.textContent = "捕获体验";
  panel?.querySelector(".panel-header p")?.remove();
  const legacy = panel?.querySelector(".capture-preview-body");
  if (legacy) legacy.hidden = true;
  if (!panel || !legacy) return;

  panel.insertBefore(document.createElement("div"), legacy).outerHTML = `
    <div class="static-capture-demo">
      <div class="static-capture-layout">
        <main class="static-experience-main">
          <div class="static-embed-heading"><div><span class="static-embed-icon">▣</span><strong>内嵌浏览器</strong><small>本地演示</small></div></div>
      <section id="static-capture-start" class="static-capture-start" hidden aria-hidden="true"></section>

      <section id="static-capture-browser" class="static-capture-browser" hidden aria-label="虚构招聘网站浏览器演示">
        <div class="static-browser-tabbar">
          <div class="static-browser-tab is-active"><span class="static-browser-tab-icon">招</span><span id="static-browser-tab-title">招聘中心 · 演示</span><button type="button" aria-label="关闭标签页">×</button></div>
          <button class="static-browser-new-tab" type="button" aria-label="新建标签页">+</button>
          <span class="static-browser-window-controls" aria-hidden="true">—　□　×</span>
        </div>
        <div class="static-browser-toolbar">
          <div class="static-browser-navigation" aria-hidden="true"><span>←</span><span>→</span><span>↻</span></div>
          <span class="static-browser-site-icon" aria-hidden="true">ⓘ</span>
          <div id="static-browser-address" class="static-browser-address">campus.maochang.example/campus/jobs</div>
          <span class="static-browser-more" aria-hidden="true">☆　⋮</span>
          <button id="static-extension-icon" class="static-extension-icon" type="button" aria-label="打开小狸捕获扩展" aria-expanded="false" title="小狸校招进度"><img src="./static/images/little-fox.png" alt=""><i></i></button>
          <button id="static-capture-back" class="static-browser-back" type="button">返回入口</button>
        </div>
        <div class="static-browser-shell">
          <div class="static-portal-topbar">
            <div class="static-portal-brand"><span class="static-portal-logo">招</span><div><strong id="static-portal-company">招聘中心</strong><small>校园招聘</small></div></div>
            <nav aria-label="虚构招聘网站导航">
              <button type="button" data-portal-page="home">首页</button>
              <button type="button" data-portal-page="opportunity">校园招聘</button>
              <button type="button" data-portal-page="applications">个人中心</button>
            </nav>
            <span class="static-portal-user"><i>林</i> 林同学　⌄</span>
          </div>
          <div id="static-portal-content" class="static-portal-content"></div>
          <div class="static-portal-disclaimer" aria-hidden="true"></div>
        </div>
        <aside id="static-extension-popup" class="static-extension-popup" hidden aria-label="校招进度扩展弹窗">
          <header><span class="static-popup-avatar"><img src="./static/images/little-fox.png" alt=""></span><div><strong>小狸 · 校招进度</strong><small>岗位捕获器</small></div><button id="static-extension-close" type="button" aria-label="关闭扩展弹窗">×</button></header>
          <div class="static-popup-site"><strong id="static-popup-company">尚未识别页面</strong><span id="static-popup-host">127.0.0.1</span></div>
          <div class="static-popup-state"><i></i><span id="static-popup-state-label">就绪</span><span class="static-popup-request-count"><b id="static-popup-request-count">0</b> <span id="static-popup-request-unit">条请求</span></span></div>
          <p id="static-popup-message" aria-live="polite">打开个人投递记录页后，可以完成并保存捕获。</p>
          <button id="static-popup-action" class="static-popup-action" type="button">捕获当前岗位</button>
          <button id="static-popup-capture-action" class="static-popup-capture-action" type="button" hidden>开始捕获当前岗位</button>
        </aside>
      </section>
        </main>
        <aside class="static-capture-flow" aria-label="捕获体验时间轴">
          <h3>体验步骤</h3>
          <button type="button" class="static-capture-flow-step" data-demo-step="0"><i>1</i><span>去投递</span></button>
          <button type="button" class="static-capture-flow-step" data-demo-step="1"><i>2</i><span>一键填写</span></button>
          <button type="button" class="static-capture-flow-step" data-demo-step="2"><i>3</i><span>我的投递</span></button>
          <button type="button" class="static-capture-flow-step" data-demo-step="3"><i>4</i><span>扩展保存</span></button>
          <div id="static-capture-hint" class="static-capture-hint" aria-live="polite">
            <img src="./static/images/little-fox.png" alt="小狸">
            <div class="static-capture-hint-content"><strong id="static-capture-hint-title">下一步</strong><span id="static-capture-hint-copy">点击职位上的「去投递」开始体验。</span><button id="static-resume-tip-action" type="button" hidden>前往网申资料 <i aria-hidden="true">→</i></button></div>
          </div>
          <div id="static-capture-saved" class="static-capture-saved" hidden aria-live="polite"></div>
        </aside>
      </div>
    </div>`;

  const intro = document.querySelector("#static-capture-start");
  const browser = document.querySelector("#static-capture-browser");
  const portal = document.querySelector("#static-portal-content");
  const extensionPopup = document.querySelector("#static-extension-popup");
  const extensionIcon = document.querySelector("#static-extension-icon");
  const popupAction = document.querySelector("#static-popup-action");
  const popupCaptureAction = document.querySelector("#static-popup-capture-action");
  const resumeTipAction = document.querySelector("#static-resume-tip-action");
  const resumeWorkspace = document.querySelector("#oneClickApplyWorkspace");
  const resumeSelect = document.querySelector("#applyResumeSelect");
  const recognizeResumeButton = document.querySelector("#applyReloadResume");
  const confirmResumeButton = document.querySelector("#applyConfirmResume");
  let capture = null;
  let flowMode = "";
  let portalPage = "launcher";
  let recording = false;
  let sampleSubmitted = false;
  let saved = false;
  let applicationFilled = false;
  let resumeGuideReturnToCapture = false;

  const resumeGuide = document.createElement("aside");
  resumeGuide.id = "static-resume-setup-guide";
  resumeGuide.className = "static-resume-setup-guide";
  resumeGuide.hidden = true;
  resumeGuide.setAttribute("role", "status");
  resumeGuide.innerHTML = `<img src="./static/images/little-fox.png" alt="小狸"><div><strong id="static-resume-guide-title">先准备网申资料</strong><span id="static-resume-guide-copy">选择简历并识别字段，检查后点击「确认并保存」。</span></div><button id="static-resume-return-to-capture" type="button">返回捕获体验 →</button>`;
  resumeWorkspace?.prepend(resumeGuide);

  function clearResumeGuideHighlights() {
    [resumeSelect, recognizeResumeButton, confirmResumeButton].forEach(element => element?.classList.remove("static-resume-guide-target"));
  }
  function updateResumeSetupGuide() {
    if (!resumeGuideReturnToCapture) return;
    const stateText = document.querySelector("#applyResumeStatus")?.textContent || "";
    const confirmed = Boolean(confirmedResumeProfile());
    clearResumeGuideHighlights();
    if (confirmed) {
      resumeGuide.classList.add("is-complete");
      document.querySelector("#static-resume-guide-title").textContent = "网申资料已准备好";
      document.querySelector("#static-resume-guide-copy").textContent = "已确认的简历资料会用于一键填写。返回捕获体验继续操作。";
    } else {
      resumeGuide.classList.remove("is-complete");
      if (/待确认|本机暂存资料/.test(stateText)) {
        document.querySelector("#static-resume-guide-title").textContent = "检查并确认资料";
        document.querySelector("#static-resume-guide-copy").textContent = "确认资料后，小狸才能把这些字段填写到岗位申请表。";
        confirmResumeButton?.classList.add("static-resume-guide-target");
      } else if (resumeSelect?.value) {
        document.querySelector("#static-resume-guide-title").textContent = "识别简历字段";
        document.querySelector("#static-resume-guide-copy").textContent = "点击「识别简历」，核对识别结果后再确认保存。";
        recognizeResumeButton?.classList.add("static-resume-guide-target");
      } else {
        document.querySelector("#static-resume-guide-title").textContent = "选择一份简历";
        document.querySelector("#static-resume-guide-copy").textContent = "先选择工作台中的简历，再点击「识别简历」并确认保存。";
        resumeSelect?.classList.add("static-resume-guide-target");
        recognizeResumeButton?.classList.add("static-resume-guide-target");
      }
    }
  }
  document.querySelector("#static-resume-return-to-capture")?.addEventListener("click", () => {
    resumeGuideReturnToCapture = false;
    resumeGuide.hidden = true;
    clearResumeGuideHighlights();
    captureTab?.click();
  });
  document.querySelector("#resumeAutofillTab")?.addEventListener("click", () => {
    if (!resumeGuideReturnToCapture) return;
    resumeGuide.hidden = false;
    requestAnimationFrame(updateResumeSetupGuide);
  });
  resumeTipAction?.addEventListener("click", () => {
    resumeGuideReturnToCapture = true;
    resumeGuide.hidden = false;
    document.querySelector("#resumeAutofillTab")?.click();
    requestAnimationFrame(updateResumeSetupGuide);
  });
  resumeSelect?.addEventListener("change", updateResumeSetupGuide);
  document.querySelector("#applyResumeStatus") && new MutationObserver(updateResumeSetupGuide).observe(document.querySelector("#applyResumeStatus"), { subtree: true, childList: true, characterData: true, attributes: true });
  document.querySelector("#applyParsedFields") && new MutationObserver(updateResumeSetupGuide).observe(document.querySelector("#applyParsedFields"), { subtree: true, childList: true });

  function confirmedResumeProfile() {
    try {
      const state = JSON.parse(localStorage.getItem("jat.static-dashboard-demo.v2") || "null");
      return state?.profile?.confirmed === true ? state.profile.profile : null;
    } catch (_) { return null; }
  }
  function applicationProfileValues() {
    const profile = confirmedResumeProfile();
    if (!profile) return [];
    const basic = profile.basic || {};
    const education = profile.education?.[0] || {};
    const experience = profile.experience?.[0] || {};
    return [
      ["name", basic.name], ["email", basic.email], ["phone", basic.phone], ["city", basic.city],
      ["school", education.school], ["degree", education.degree || education.education_level], ["major", education.major],
      ["experience-company", experience.company], ["experience-role", experience.role], ["experience-summary", experience.summary],
    ].filter(([, value]) => String(value || "").trim());
  }
  function fillApplicationFormFromProfile() {
    let count = 0;
    for (const [key, value] of applicationProfileValues()) {
      const field = portal.querySelector(`[data-fill-field="${key}"]`);
      if (!field) continue;
      field.value = String(value);
      field.closest("label")?.classList.add("is-filled");
      field.dispatchEvent(new Event("input", { bubbles: true }));
      count += 1;
    }
    const submit = portal.querySelector("#static-application-confirm");
    if (submit) submit.disabled = count === 0;
    return count;
  }

  function currentCompany() {
    return data.companies.find(item => item.id === capture?.companyId) || data.companies[0];
  }
  function isRecordAvailable() {
    return capture?.kind !== "new" || sampleSubmitted;
  }
  function setStatus(message, tone = "") {
    const status = document.querySelector("#status");
    if (status) {
      status.textContent = message;
      document.querySelector("#statusPill").textContent = tone || "演示中";
    }
    updateExperienceOutline();
  }
  function updateExperienceOutline() {
    const currentStep = !capture ? -1 : saved ? 4 : portalPage === "applications" ? (extensionPopup.hidden ? 2 : 3) : portalPage === "application-form" && !applicationFilled ? 1 : applicationFilled || sampleSubmitted ? 2 : 0;
    document.querySelectorAll(".static-capture-flow-step[data-demo-step]").forEach(item => {
      const step = Number(item.dataset.demoStep);
      item.classList.toggle("is-current", step === currentStep);
      item.classList.toggle("is-done", step < currentStep);
      item.disabled = !capture || (step >= 2 && !isRecordAvailable());
    });
    const hintTitle = document.querySelector("#static-capture-hint-title");
    const hintCopy = document.querySelector("#static-capture-hint-copy");
    const profileReady = applicationProfileValues().length > 0;
    if (resumeTipAction) resumeTipAction.hidden = !(capture && portalPage === "application-form" && !profileReady);
    let title = "下一步";
    let copy = "点击职位上的「去投递」开始体验。";
    let highlightExtension = false;
    if (saved) {
      title = "小狸已保存";
      copy = "岗位与进度已保存到工作台，可查看这条投递记录。";
    } else if (capture && portalPage === "application-form" && !applicationFilled) {
      title = !profileReady ? "先解析并确认简历" : extensionPopup.hidden ? "用小狸填写" : "一键填写简历";
      copy = !profileReady ? "先在工作台「网申资料」完成解析并确认，再用小狸填写。" : extensionPopup.hidden ? "点开右上角小狸扩展，使用已解析的网申资料填写。" : "在小狸扩展中点击「一键填写简历」。";
      highlightExtension = extensionPopup.hidden && profileReady;
    } else if (capture && portalPage === "application-form" && applicationFilled) {
      title = "核对并提交";
      copy = "资料已填写到申请表，检查后点击「确认并提交申请」。";
    } else if (capture && flowMode === "direct" && !recording) {
      title = extensionPopup.hidden ? "先启动小狸" : "在小狸中开始";
      copy = extensionPopup.hidden ? "点右上角的小狸扩展，再点「捕获当前岗位」。" : "点击「捕获当前岗位」，开始记录投递进度。";
      highlightExtension = extensionPopup.hidden;
    } else if (capture && recording && portalPage === "applications") {
      title = extensionPopup.hidden ? "用小狸保存" : "完成保存";
      copy = extensionPopup.hidden ? "再次点开小狸扩展，再点「完成并保存捕获」。" : "在小狸扩展中点击「完成并保存捕获」。";
      highlightExtension = extensionPopup.hidden;
    } else if (capture && recording) {
      title = "继续投递";
      copy = "打开「我的投递」，再用小狸插件保存投递状态。";
    } else if (capture) {
      title = "从岗位开始";
      copy = "点击职位上的「去投递」，捕获会自动开始。";
    }
    if (hintTitle) hintTitle.textContent = title;
    if (hintCopy) hintCopy.textContent = copy;
    extensionIcon.classList.toggle("is-next-action", highlightExtension);
  }
  function syncPortalViewport() {
    if (browser.hidden) return;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (browser.hidden) return;
      const sidebar = document.querySelector(".app-sidebar");
      const portalTop = portal.getBoundingClientRect().top;
      const sidebarBottom = sidebar?.getBoundingClientRect().bottom ?? window.innerHeight - 24;
      const minHeight = window.innerWidth <= 760 ? 360 : 520;
      portal.style.height = `${Math.max(minHeight, Math.floor(sidebarBottom - portalTop - 1))}px`;
    }));
  }
  function openBrowser(nextCapture, mode) {
    capture = nextCapture;
    flowMode = mode;
    portalPage = mode === "workbench" ? "opportunity" : "home";
    recording = false;
    sampleSubmitted = false;
    saved = false;
    applicationFilled = false;
    window.StaticDemo?.prepareCapture(capture.id);
    intro.hidden = true;
    browser.hidden = false;
    extensionPopup.hidden = true;
    extensionIcon.setAttribute("aria-expanded", "false");
    document.querySelector("#static-capture-saved").hidden = true;
    renderPortal();
    renderExtension();
    setStatus(mode === "workbench" ? "点击岗位「去投递」；捕获会自动开始。" : "官网已打开；请在扩展中点击「捕获当前岗位」。", "演示进行中");
  }
  function renderPortal() {
    if (!capture) {
      document.querySelector("#static-portal-company").textContent = "校招进度 · 捕获演示";
      document.querySelector("#static-browser-address").textContent = "campus.maochang.example/campus/jobs";
      browser.querySelector(".static-portal-topbar nav").hidden = true;
      extensionIcon.hidden = true;
      portal.innerHTML = `<div class="static-portal-welcome static-capture-launcher"><h3>选择开始方式</h3><label for="static-demo-mode">开始方式</label><select id="static-demo-mode"><option value="workbench">从工作台点「去投递」</option><option value="direct">我自己打开官网</option></select><p id="static-demo-mode-hint">进入样例岗位后，点击「去投递」开始捕获。</p><label id="static-demo-case-label" for="static-demo-case" hidden>捕获案例</label><select id="static-demo-case" hidden><option value="cap-universe-01">宇宙厂 · 更新进度</option></select><button id="static-launch-demo" type="button">开始体验 →</button></div>`;
      const modeSelect = portal.querySelector("#static-demo-mode");
      const caseLabel = portal.querySelector("#static-demo-case-label");
      const caseSelect = portal.querySelector("#static-demo-case");
      modeSelect.addEventListener("change", () => {
        const direct = modeSelect.value === "direct";
        caseLabel.hidden = !direct;
        caseSelect.hidden = !direct;
        portal.querySelector("#static-demo-mode-hint").textContent = direct
          ? "打开官网后，点扩展「捕获当前岗位」。"
          : "点击岗位「去投递」自动开始捕获。";
        updateExperienceOutline();
      });
      portal.querySelector("#static-launch-demo").addEventListener("click", () => {
        if (modeSelect.value === "workbench") {
          const sample = data.captures.find(item => item.id === "cap-cat-first");
          if (sample) openBrowser(sample, "workbench");
        } else {
          const selected = data.captures.find(item => item.id === caseSelect.value);
          if (selected) openBrowser(selected, "direct");
        }
      });
      syncPortalViewport();
      updateExperienceOutline();
      return;
    }
    const company = currentCompany();
    browser.querySelector(".static-portal-topbar nav").hidden = false;
    extensionIcon.hidden = false;
    const jobTitle = capture?.pageRole || company.role;
    const activePortalPage = portalPage === "job" || portalPage === "application-form" ? "opportunity" : portalPage;
    browser.querySelectorAll(".static-portal-topbar nav button").forEach(button => {
      button.classList.toggle("is-active", button.dataset.portalPage === activePortalPage);
    });
    document.querySelector("#static-portal-company").textContent = `${company.alias}招聘中心`;
    const browserPageTitle = portalPage === "applications" ? "我的投递" : portalPage === "application-form" ? "在线申请" : portalPage === "job" ? jobTitle : "校园招聘";
    document.querySelector("#static-browser-tab-title").textContent = `${company.alias}招聘中心 · ${browserPageTitle}`;
    document.querySelector("#static-browser-address").textContent = demoPageAddress(company, portalPage);
    if (portalPage === "applications") {
      portal.innerHTML = `<div class="static-portal-page-layout"><aside class="static-portal-sidebar"><strong>个人中心</strong><button class="is-active" type="button">我的投递</button><button type="button">我的收藏</button><button type="button">个人资料</button><button type="button">账号设置</button></aside><main class="static-portal-main"><div class="static-portal-breadcrumb">个人中心 <span>›</span> 我的投递</div><div class="static-portal-heading"><div><h3>我的投递</h3><p>查看申请进度与后续安排</p></div></div><div class="static-portal-filterbar"><button class="is-active" type="button">全部投递 <b>1</b></button><button type="button">处理中 <b>1</b></button><span>最近更新　${esc(capture.pageUpdated)}</span></div>${isRecordAvailable() ? `<article class="static-portal-application"><div class="static-company-mark">${esc(company.alias.slice(0, 1))}</div><div class="static-application-main"><div class="static-application-title"><div><h4>${esc(jobTitle)}</h4><p>${esc(company.alias)}　·　${esc(company.city)}　·　2027届校园招聘</p></div><strong>${esc(capture.pageStatus)}</strong></div><div class="static-application-progress"><div class="is-done"><i>✓</i><span>已投递</span></div><b></b><div class="is-current"><i>2</i><span>${esc(capture.pageStatus)}</span></div><b></b><div><i>3</i><span>后续流程</span></div></div><div class="static-application-footer"><span>申请编号：${esc(capture.applicationId || "DEMO-2026-001")}</span><span>最近更新：${esc(capture.pageUpdated)}</span><button type="button" data-portal-page="job">查看岗位详情 →</button></div></div></article><section class="static-portal-record-details"><div><span>招聘公司</span><b>${esc(company.alias)}</b></div><div><span>应聘岗位</span><b>${esc(jobTitle)}</b></div><div><span>当前状态</span><b>${esc(capture.pageStatus)}</b></div><div><span>工作地点</span><b>${esc(company.city)}</b></div></section>` : `<div class="static-portal-empty"><strong>暂时没有投递记录</strong><p>完成职位申请后，这里会显示投递状态。</p><button type="button" data-portal-page="job">查看职位详情</button></div>`}</main></div>`;
    } else if (portalPage === "opportunity") {
      portal.innerHTML = `<div class="static-portal-breadcrumb">首页 <span>›</span> 校园招聘 <span>›</span> 职位列表</div><div class="static-portal-heading static-job-list-heading"><div><span class="static-portal-eyebrow">CAMPUS RECRUITMENT · 2027</span><h3>校园招聘职位</h3><p>发现与你的方向相符的校招机会</p></div></div><div class="static-job-search"><span aria-hidden="true">⌕</span><span>搜索职位名称、城市或类别</span><button type="button" aria-label="搜索">搜索</button></div><div class="static-job-filters"><span>工作地点 <b>${esc(company.city)}<i class="static-filter-caret" aria-hidden="true"></i></b></span><span>职位类别 <b>研发类<i class="static-filter-caret" aria-hidden="true"></i></b></span><span>招聘类型 <b>校园招聘<i class="static-filter-caret" aria-hidden="true"></i></b></span><span class="static-job-result-count">共 <strong>1</strong> 个职位</span></div><div class="static-job-list"><article class="static-job-card is-featured"><div class="static-job-card-main"><div class="static-job-card-title"><h4>${esc(jobTitle)}</h4></div><p>${esc(company.alias)} <i>·</i> ${esc(company.city)} <i>·</i> 2027届校园招聘</p><div class="static-job-tags"><span>研发类</span><span>全职</span><span>面议</span></div><small>${esc(company.jobSummary)}</small></div><button id="static-portal-apply" type="button">去投递 <b>→</b></button></article></div>`;
    } else if (portalPage === "job") {
      portal.innerHTML = `<div class="static-portal-breadcrumb"><button type="button" data-portal-page="opportunity">校园招聘</button><span>›</span> ${esc(jobTitle)}</div><div class="static-job-detail-layout"><main class="static-job-detail-main"><section class="static-job-detail-hero"><span class="static-portal-eyebrow">${esc(company.alias)} · CAMPUS HIRING</span><h3>${esc(jobTitle)}</h3><p>${esc(company.alias)} <i>·</i> ${esc(company.city)} <i>·</i> 2027届校招</p><div class="static-job-tags"><span>正式岗位</span><span>全职</span><span>研发类</span></div><div class="static-job-detail-meta"><span>工作地点<b>${esc(company.city)}</b></span><span>招聘类型<b>校园招聘</b></span><span>职位类别<b>技术研发</b></span></div></section><section class="static-job-section"><h4>职位介绍</h4><p>${esc(company.description)}</p></section><section class="static-job-section"><h4>岗位职责</h4><ul><li>${esc(company.jobSummary)}</li><li>参与相关服务的开发、联调与日常维护，保证交付质量。</li><li>与产品、测试及上下游研发同学协作，持续改进用户体验与系统稳定性。</li></ul></section><section class="static-job-section"><h4>任职要求</h4><ul><li>计算机、软件工程或相关专业本科及以上在读，面向2027届毕业生。</li><li>掌握至少一门常用编程语言，具备良好的数据结构与计算机基础。</li><li>有清晰的沟通表达能力和主动解决问题的意识。</li></ul><p class="static-job-footnote">以上为虚构岗位样例，仅用于演示投递记录捕获流程。</p></section></main><aside class="static-job-apply-card"><strong>申请职位</strong><span>${esc(jobTitle)}</span><small>${esc(company.city)} · 2027届校招</small><button id="static-portal-submit" type="button" ${sampleSubmitted ? "disabled" : ""}>${sampleSubmitted ? "样例申请已提交" : "投递申请"}</button>${sampleSubmitted ? `<div class="static-submit-confirmation"><b>✓</b><strong>申请已提交</strong><span>演示申请已添加到个人投递记录</span><button class="static-next-action" type="button" data-portal-page="applications">查看我的投递 →</button></div>` : `<small class="static-apply-note">仅生成本地样例记录，不会发送真实申请。</small>`}</aside></div>`;
    } else if (portalPage === "application-form") {
      portal.innerHTML = `<div class="static-portal-breadcrumb"><button type="button" data-portal-page="job">返回职位详情</button><span>›</span> 在线申请</div><div class="static-application-form-wrap"><div class="static-application-form-heading"><span class="static-portal-eyebrow">CAMPUS APPLICATION</span><h3>申请职位</h3><p>打开小狸扩展，使用已解析的网申资料一键填写。</p></div><section class="static-form-job-summary"><div class="static-company-mark">${esc(company.alias.slice(0, 1))}</div><div><strong>${esc(jobTitle)}</strong><span>${esc(company.alias)} · ${esc(company.city)} · 2027届校园招聘</span></div><span>校招</span></section><section class="static-form-section"><h4>个人信息</h4><div class="static-form-fields"><label>姓名<input data-fill-field="name" value="" placeholder="等待小狸填写"></label><label>电子邮箱<input data-fill-field="email" value="" placeholder="等待小狸填写"></label><label>联系电话<input data-fill-field="phone" value="" placeholder="等待小狸填写"></label><label>所在城市<input data-fill-field="city" value="" placeholder="等待小狸填写"></label><label>毕业院校<input data-fill-field="school" value="" placeholder="等待小狸填写"></label><label>学历<input data-fill-field="degree" value="" placeholder="等待小狸填写"></label><label>专业<input data-fill-field="major" value="" placeholder="等待小狸填写"></label></div></section><section class="static-form-section"><h4>实习经历</h4><div class="static-form-fields"><label>公司<input data-fill-field="experience-company" value="" placeholder="等待小狸填写"></label><label>职位<input data-fill-field="experience-role" value="" placeholder="等待小狸填写"></label><label class="static-form-wide">经历摘要<textarea data-fill-field="experience-summary" rows="2" placeholder="等待小狸填写"></textarea></label></div></section><label class="static-application-extra">期望薪资 <span>简历未提供，需自行补充</span><input placeholder="请填写（演示）"></label><label class="static-application-consent"><input type="checkbox" checked> 我确认以上是演示资料，并同意仅在本地生成一条虚构投递记录。</label><div class="static-form-actions"><button type="button" data-portal-page="job">返回修改</button><button id="static-application-confirm" type="button" disabled>确认并提交申请</button></div></div>`;
    } else if (portalPage === "opportunity-home") {
      portalPage = "home";
    } else {
      portal.innerHTML = `<div class="static-portal-home"><section class="static-portal-home-hero"><span class="static-portal-eyebrow">${esc(company.alias)} · 校园招聘</span><h3>让下一份工作，从这里开始</h3><p>加入我们，用技术解决真实问题。</p><button type="button" data-portal-page="opportunity">查看校招职位 <b>→</b></button><span class="static-home-hero-mark">${esc(company.alias.slice(0, 1))}</span></section><div class="static-portal-home-section"><div><h4>热门校招职位</h4><p>面向2027届毕业生开放</p></div><article class="static-home-job-card"><div><span class="static-portal-eyebrow">${esc(company.city)} · 校园招聘</span><h4>${esc(jobTitle)}</h4><p>${esc(company.jobSummary)}</p></div><button type="button" data-portal-page="job">了解职位 <b>→</b></button></article></div>${recording ? `<button class="static-next-action" type="button" data-portal-page="applications">下一步：打开我的投递 →</button>` : ""}</div>`;
    }
    if (portalPage === "application-form" && applicationFilled) fillApplicationFormFromProfile();
    portal.querySelectorAll("[data-portal-page]").forEach(button => button.addEventListener("click", () => {
      portalPage = button.dataset.portalPage;
      renderPortal();
      renderExtension();
      updateExperienceOutline();
    }));
    portal.querySelector("#static-portal-apply")?.addEventListener("click", () => {
      portalPage = "job";
      recording = true;
      renderPortal();
      renderExtension();
      setStatus("已从内嵌岗位机会进入虚构招聘页；模拟捕获已开始。", "捕获中");
    });
    portal.querySelector("#static-portal-submit")?.addEventListener("click", () => {
      portalPage = "application-form";
      renderPortal();
      renderExtension();
      setStatus("请确认样例申请信息，再继续查看投递记录。", "申请确认");
    });
    portal.querySelector("#static-application-confirm")?.addEventListener("click", () => {
      if (!applicationFilled) return;
      sampleSubmitted = true;
      portalPage = "job";
      renderPortal();
      renderExtension();
      setStatus("虚构申请已完成；现在打开「个人中心 · 我的投递」查看记录。", "下一步");
    });
    portal.scrollTop = 0;
    syncPortalViewport();
    updateExperienceOutline();
  }
  function renderExtension() {
    const company = currentCompany();
    const atRecord = portalPage === "applications" && isRecordAvailable();
    const atApplicationForm = portalPage === "application-form";
    const profileValues = atApplicationForm ? applicationProfileValues() : [];
    const hasProfile = profileValues.length > 0;
    document.querySelector("#static-popup-company").textContent = company.alias;
    document.querySelector("#static-popup-host").textContent = `${demoCompanyHost(company)} · 演示页面`;
    const stateLabel = document.querySelector("#static-popup-state-label");
    const requestCount = document.querySelector("#static-popup-request-count");
    const requestUnit = document.querySelector("#static-popup-request-unit");
    const popupMessage = document.querySelector("#static-popup-message");
    popupCaptureAction.hidden = !atApplicationForm || recording || saved;
    popupCaptureAction.textContent = "开始捕获当前岗位";
    if (atApplicationForm) {
      stateLabel.textContent = applicationFilled ? "已填写" : hasProfile ? "简历已确认" : "待解析";
      requestCount.textContent = applicationFilled ? String(profileValues.length) : String(hasProfile ? profileValues.length : 0);
      requestUnit.textContent = "项资料";
      popupMessage.textContent = applicationFilled
        ? `已使用工作台「网申资料」中的确认简历填写 ${profileValues.length} 项。请核对表单后提交。`
        : hasProfile
          ? `已读取工作台中解析并确认的简历，共匹配 ${profileValues.length} 项资料。`
          : "尚无已确认的网申资料。请先回工作台解析并确认简历。";
      popupAction.textContent = applicationFilled ? "已完成一键填写" : "一键填写简历";
      popupAction.disabled = !hasProfile || applicationFilled;
      popupAction.title = !hasProfile ? "请先在工作台解析并确认简历" : "";
    } else {
      stateLabel.textContent = saved ? "已记录" : recording ? "捕获中" : "就绪";
      requestCount.textContent = saved ? "3" : recording && atRecord ? "3" : recording ? "1" : "0";
      requestUnit.textContent = "条请求";
      popupMessage.textContent = saved
        ? (capture.kind === "review" ? "记录已保存，岗位关联需要你确认。" : "捕获完成，样例数据已写入工作台。")
        : recording
          ? atRecord ? "已找到个人投递记录，可以完成并保存捕获。" : "正在捕获这个标签页。请继续进入「我的投递」找到记录。"
          : "扩展已识别虚构官网。点击开始后，再前往个人投递记录页。";
      popupAction.textContent = saved ? "已完成并保存" : recording ? "完成并保存捕获" : "捕获当前岗位";
      popupAction.disabled = saved || (recording && !atRecord);
      popupAction.title = recording && !atRecord ? "请先打开个人投递记录页" : "";
    }
    extensionIcon.classList.toggle("is-recording", recording && !saved);
    extensionIcon.classList.toggle("is-saved", saved);
  }
  function showCaptureSaved() {
    const company = currentCompany();
    const savedPanel = document.querySelector("#static-capture-saved");
    const isReview = capture.kind === "review";
    savedPanel.hidden = false;
    savedPanel.innerHTML = `<div class="static-saved-icon" aria-hidden="true">${isReview ? "!" : "✓"}</div><div><strong>${isReview ? "等待确认" : "捕获已保存"}</strong><p><b>${esc(company.alias)}</b> · ${esc(capture.pageRole)} · ${esc(isReview ? "状态待确认" : capture.afterStatus)}</p></div><button id="static-open-workbench-record" type="button">查看工作台记录 →</button>`;
    savedPanel.classList.toggle("is-review", isReview);
    savedPanel.querySelector("#static-open-workbench-record").addEventListener("click", () => {
      document.querySelector("#progressTab")?.click();
      const focusNotice = document.querySelector("#applicationFocusNotice");
      if (focusNotice && !focusNotice.hidden) focusNotice.querySelector("button")?.click();
      const search = document.querySelector("#applicationSearch");
      if (search?.value) {
        search.value = "";
        search.dispatchEvent(new Event("input", { bubbles: true }));
      }
      document.querySelector('[data-feed-filter="all"]')?.click();
      const companyName = company.alias;
      const roleName = capture.pageRole;
      const startedAt = Date.now();
      const highlightRecord = () => {
        const record = [...document.querySelectorAll("#applicationFeed .application-feed-item")].find(item => {
          const text = item.textContent || "";
          return text.includes(companyName) && (!roleName || text.includes(roleName));
        });
        if (record) {
          record.classList.remove("is-capture-highlight");
          void record.offsetWidth;
          record.classList.add("is-capture-highlight");
          record.scrollIntoView({ behavior: "smooth", block: "center" });
          window.setTimeout(() => record.classList.remove("is-capture-highlight"), 1000);
        } else if (Date.now() - startedAt < 8000) {
          window.setTimeout(highlightRecord, 100);
        }
      };
      window.setTimeout(highlightRecord, 100);
    });
  }

  document.querySelector("#static-capture-back").addEventListener("click", () => {
    capture = null;
    recording = false;
    saved = false;
    sampleSubmitted = false;
    applicationFilled = false;
    extensionPopup.hidden = true;
    document.querySelector("#static-capture-saved").hidden = true;
    renderPortal();
    setStatus("可切换入口方式后再次体验。", "演示入口");
  });
  captureTab?.addEventListener("click", () => {
    body.classList.add("static-capture-active");
    intro.hidden = true;
    browser.hidden = false;
    if (!capture) renderPortal();
    updateExperienceOutline();
  });
  document.querySelectorAll("#progressTab, #resumeStudioTab, #resumeProfileTab, #resumeAutofillTab").forEach(tab => tab.addEventListener("click", () => body.classList.remove("static-capture-active")));
  document.querySelector("#static-extension-icon").addEventListener("click", () => {
    extensionPopup.hidden = !extensionPopup.hidden;
    extensionIcon.setAttribute("aria-expanded", String(!extensionPopup.hidden));
    renderExtension();
    updateExperienceOutline();
  });
  document.querySelector("#static-extension-close").addEventListener("click", () => {
    extensionPopup.hidden = true;
    extensionIcon.setAttribute("aria-expanded", "false");
    updateExperienceOutline();
  });
  document.querySelectorAll(".static-capture-flow-step[data-demo-step]").forEach(item => item.addEventListener("click", () => {
    if (!capture || item.disabled) return;
    const step = Number(item.dataset.demoStep);
    portalPage = step === 0 ? "opportunity" : step === 1 ? "application-form" : "applications";
    extensionPopup.hidden = true;
    extensionIcon.setAttribute("aria-expanded", "false");
    renderPortal();
    renderExtension();
    if (step === 3) {
      extensionPopup.hidden = false;
      extensionIcon.setAttribute("aria-expanded", "true");
      renderExtension();
    }
    updateExperienceOutline();
  }));
  window.addEventListener("resize", syncPortalViewport);
  browser.querySelector(".static-portal-topbar nav").addEventListener("click", event => {
    const button = event.target.closest("[data-portal-page]");
    if (!button || !capture) return;
    portalPage = button.dataset.portalPage;
    renderPortal();
    renderExtension();
    setStatus(portalPage === "applications" ? "已打开个人投递记录。" : "已切换招聘页面。", portalPage === "applications" ? "找到投递记录" : "浏览中");
  });
  popupAction.addEventListener("click", () => {
    if (!capture || saved) return;
    if (portalPage === "application-form") {
      const filledCount = fillApplicationFormFromProfile();
      applicationFilled = filledCount > 0;
      renderExtension();
      setStatus(applicationFilled ? `小狸已从工作台网申资料填写 ${filledCount} 项。请核对后提交。` : "请先在工作台解析并确认简历。", applicationFilled ? "一键填写完成" : "简历待确认");
      return;
    }
    if (!recording) {
      recording = true;
      setStatus("捕获已开始。进入「我的投递」后，再打开扩展保存。", "捕获中");
      renderExtension();
      renderPortal();
      extensionPopup.hidden = true;
      extensionIcon.setAttribute("aria-expanded", "false");
      return;
    }
    if (!isRecordAvailable() || portalPage !== "applications") {
      document.querySelector("#static-popup-message").textContent = "还没到个人投递记录页。请先在网页中找到这条申请，再回来保存。";
      return;
    }
    recording = false;
    saved = true;
    window.dispatchEvent(new CustomEvent("demo:capture", { detail: capture }));
    renderExtension();
    showCaptureSaved();
    setStatus(capture.kind === "review" ? "捕获样例已保存，等待人工确认。" : "捕获已保存；可以回到工作台查看记录。", capture.kind === "review" ? "待确认" : "已记录");
    extensionPopup.hidden = true;
    extensionIcon.setAttribute("aria-expanded", "false");
  });
  popupCaptureAction.addEventListener("click", () => {
    if (!capture || recording || saved || portalPage !== "application-form") return;
    recording = true;
    renderExtension();
    setStatus("小狸已开始捕获。完成一键填写并提交后，再到「我的投递」保存。", "捕获中");
  });

  window.beginTrackedJobApplication = async ({ jobId }) => {
    const company = data.companies.find(item => item.jobId === jobId);
    if (!company || company.id !== "co-cat") return;
    const sample = data.captures.find(item => item.id === "cap-cat-first");
    captureTab?.click();
    if (sample) openBrowser(sample, "workbench");
  };

  intro.hidden = true;
  browser.hidden = false;
  renderPortal();
  updateExperienceOutline();

})();
