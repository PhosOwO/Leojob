    const LEGACY_ADVICE_CACHE_KEYS = [
      "jobExcelResumeAdvice.v1",
      "jobExcelResumeAdvice.v2",
      "jobExcelResumeAdvice.v3",
    ];
    const OPPORTUNITY_PAGE_SIZE = 10;
    const TABLE_PAGE_SIZE = 10;
    const statusEl = document.querySelector("#status");
    const statusPill = document.querySelector("#statusPill");
    const statusBar = statusEl.closest(".status-bar");
    const button = document.querySelector("#syncButton");
    const progressTab = document.querySelector("#progressTab");
    const resumeTab = document.querySelector("#resumeTab");
    const resumeWorkshopTab = document.querySelector("#resumeWorkshopTab");
    const resumeStudioTab = document.querySelector("#resumeStudioTab");
    const resumeAutofillTab = document.querySelector("#resumeAutofillTab");
    const resumeWorkshopSidebar = document.querySelector("#resumeWorkshopSidebar");
    const capturePreviewTab = document.querySelector("#capturePreviewTab");
    const progressPanel = document.querySelector("#progressPanel");
    const opportunitiesPanel = document.querySelector("#opportunitiesPanel");
    const applicationsWorkspace = document.querySelector("#applicationsWorkspace");
    const resumePanel = document.querySelector("#resumePanel");
    const resumeWorkshopPanel = document.querySelector("#resumeWorkshopPanel");
    const capturePreviewPanel = document.querySelector("#capturePreviewPanel");
    const settingsButton = document.querySelector("#settingsButton");
    const apiSettingsDialog = document.querySelector("#apiSettingsDialog");
    const closeApiSettings = document.querySelector("#closeApiSettings");
    const llmBaseUrl = document.querySelector("#llmBaseUrl");
    const llmModel = document.querySelector("#llmModel");
    const llmApiKey = document.querySelector("#llmApiKey");
    const llmTimeout = document.querySelector("#llmTimeout");
    const llmSettingsStatus = document.querySelector("#llmSettingsStatus");
    const llmSettingsMessage = document.querySelector("#llmSettingsMessage");
    const saveLlmSettings = document.querySelector("#saveLlmSettings");
    const testLlmSettings = document.querySelector("#testLlmSettings");
    const tencentDocsToken = document.querySelector("#tencentDocsToken");
    const tencentSettingsStatus = document.querySelector("#tencentSettingsStatus");
    const tencentSettingsMessage = document.querySelector("#tencentSettingsMessage");
    const saveTencentSettings = document.querySelector("#saveTencentSettings");
    const testTencentSettings = document.querySelector("#testTencentSettings");
    const progressConnectionStatus = document.querySelector("#progressConnectionStatus");
    const captureExtensionStatus = document.querySelector("#captureExtensionStatus");
    const refreshCapturePreviewButton = document.querySelector("#refreshCapturePreviewButton");
    const capturePreviewList = document.querySelector("#capturePreviewList");
    const syncJobCatalogButton = document.querySelector("#syncJobCatalogButton");
    const jobCatalogSyncInfo = document.querySelector("#jobCatalogSyncInfo");
    const opportunitySummary = document.querySelector("#opportunitySummary");
    const opportunitySearch = document.querySelector("#opportunitySearch");
    const opportunityIndustry = document.querySelector("#opportunityIndustry");
    const manageIndustryCategories = document.querySelector("#manageIndustryCategories");
    const industryMappingDialog = document.querySelector("#industryMappingDialog");
    const industryMappingRows = document.querySelector("#industryMappingRows");
    const saveIndustryMappings = document.querySelector("#saveIndustryMappings");
    const opportunityList = document.querySelector("#opportunityList");
    const opportunityPagination = document.querySelector("#opportunityPagination");
    const opportunityPrevPage = document.querySelector("#opportunityPrevPage");
    const opportunityNextPage = document.querySelector("#opportunityNextPage");
    const opportunityPageInput = document.querySelector("#opportunityPageInput");
    const opportunityPageTotal = document.querySelector("#opportunityPageTotal");
    const tableCount = document.querySelector("#tableCount");
    const tableHead = document.querySelector("#tableHead");
    const tableBody = document.querySelector("#tableBody");
    const tablePagination = document.querySelector("#tablePagination");
    const tablePrevPage = document.querySelector("#tablePrevPage");
    const tableNextPage = document.querySelector("#tableNextPage");
    const tablePageNumbers = document.querySelector("#tablePageNumbers");
    const applicationFeed = document.querySelector("#applicationFeed");
    const applicationFeedEmpty = document.querySelector("#applicationFeedEmpty");
    const applicationSearch = document.querySelector("#applicationSearch");
    const applicationStatusFilter = document.querySelector("#applicationStatusFilter");
    const progressTableView = document.querySelector("#progressTableView");
    let activeFeedFilter = "all";
    const refreshCategoriesButton = document.querySelector("#refreshCategoriesButton");
    const resumeCategoryCount = document.querySelector("#resumeCategoryCount");
    const resumeCategorySelect = document.querySelector("#resumeCategorySelect");
    const resumeTargetSummary = document.querySelector("#resumeTargetSummary");
    const resumeTargetPopover = document.querySelector("#resumeTargetPopover");
    const analysisModeSummary = document.querySelector("#analysisModeSummary");
    const analysisModePopover = document.querySelector("#analysisModePopover");
    const resumeFile = document.querySelector("#resumeFile");
    const resumeFileName = document.querySelector("#resumeFileName");
    const savedResumeSelect = document.querySelector("#savedResumeSelect");
    const uploadResumeButton = document.querySelector("#uploadResumeButton");
    const generateAdviceButton = document.querySelector("#generateAdviceButton");
    const cancelAdviceButton = document.querySelector("#cancelAdviceButton");
    let activeResumeAnalysisController = null;
    let resumeImportSequence = 0;
    let categoryRefreshPending = false;
    const deleteResumeButton = document.querySelector("#deleteResumeButton");
    const exportResumeButton = document.querySelector("#exportResumeButton");
    const resumeExportMenu = document.querySelector("#resumeExportMenu");
    const resumeSourceEditor = document.querySelector("#resumeSourceEditor");
    const resumeSourceTextarea = document.querySelector("#resumeSourceTextarea");
    const saveResumeMarkdownButton = document.querySelector("#saveResumeMarkdownButton");
    const cancelResumeMarkdownButton = document.querySelector("#cancelResumeMarkdownButton");
    const adviceOutput = document.querySelector("#adviceOutput");
    const resumeSkillSelect = document.querySelector("#resumeSkillSelect");
    const resumeThinkingMode = document.querySelector("#resumeThinkingMode");
    try {
      const savedThinkingMode = localStorage.getItem("resumeThinkingMode");
      if (["thinking", "non_thinking"].includes(savedThinkingMode)) {
        // Earlier builds displayed each label against the opposite request value.
        const correctedMode = savedThinkingMode === "thinking" ? "non_thinking" : "thinking";
        resumeThinkingMode.value = correctedMode;
        if (correctedMode !== savedThinkingMode) localStorage.setItem("resumeThinkingMode", correctedMode);
      }
    } catch (_) {}
    const resumeSkillDefault = document.querySelector("#resumeSkillDefault");
    const importSkillButton = document.querySelector("#importSkillButton");
    const skillFile = document.querySelector("#skillFile");
    const resumeSkillList = document.querySelector("#resumeSkillList");
    const resumeSkillHelp = document.querySelector("#resumeSkillHelp");
    let jdMatches = [];
    let opportunities = [];
    let companyRows = [];
    let opportunityCatalogLoaded = false;
    let opportunityCatalogError = "";
    let jdCategories = [];
    let activeCategoryId = "";
    let activeAnchorId = "";
    let activeCommentId = "";
    let uploadedResumeText = "";
    let currentResumeMarkdown = "";
    let originalResumeDocxBase64 = "";
    let originalResumeFormat = "md";
    let wordRewriteOperations = [];
    let currentResumeAnnotationMap = null;
    let resumeScrollSyncFrame = 0;
    let resumeScrollSyncTimer = null;
    let resumeScrollSyncPaused = false;
    let resumeScrollEndContainer = null;
    let resumeScrollEndHandler = null;
    let adviceCache = {};
    let currentResumeByAnchor = {};
    let resumeSkills = [];
    let resumeUndo = [];
    let activeIndustry = "全部";
    let activeCompanyFilter = "all";
    let focusedOpportunityCompany = "";
    let opportunityFilterSnapshot = null;
    let focusedApplicationCompany = "";
    let applicationFilterSnapshot = null;
    let activeDashboardTab = "progress";
    const RESUME_WORKSHOP_LAST_PAGE_KEY = "jat.resumeWorkshop.lastPage.v1";
    const RESUME_STUDIO_DOCS_KEY = "jat.resumeStudio.docs.v2";
    let lastSyncAt = "";
    let applicationEventCursor = 0;
    let applicationEvents = null;
    let catalogRefreshTimer = 0;
    let opportunityPage = 1;
    let tablePage = 1;
    let activeSyncStatus = "";
    let syncStatusMenuOpen = false;
    let currentTable = { headers: [], rows: [] };
    let expandedKey = "";
    let expandedHistoryKey = "";
    let statusTimer = 0;
    let statusHideDeadline = 0;
    let statusRemaining = 0;
    let statusPaused = false;
    let statusHovering = false;
    let statusFocused = false;

    function showTab(name) {
      if (name === "resume-workshop-home") {
        try {
          name = localStorage.getItem(RESUME_WORKSHOP_LAST_PAGE_KEY) === "resume" ? "resume" : "resume-workshop";
        } catch (_) { name = "resume-workshop"; }
      } else if (name === "resume-studio") name = "resume-workshop";
      activeDashboardTab = name;
      document.body.dataset.activeTab = name;
      const showingProgress = name === "progress";
      const showingResume = name === "resume";
      const showingCapturePreview = name === "capture-preview";
      if (showingResume) refreshSavedResumeOptions();
      progressPanel.hidden = !showingProgress;
      resumePanel.hidden = !showingResume;
      resumeWorkshopPanel.hidden = name !== "resume-workshop" && name !== "apply";
      capturePreviewPanel.hidden = !showingCapturePreview;
      const progressSidebar = document.querySelector(".progress-sidebar:not(.resume-workshop-sidebar)");
      if (progressSidebar) progressSidebar.hidden = !showingProgress;
      if (resumeWorkshopSidebar) resumeWorkshopSidebar.hidden = !(showingResume || name === "resume-workshop");
      if (!showingResume) {
        resumeTargetSummary.setAttribute("aria-expanded", "false");
        resumeTargetPopover.hidden = true;
      }
      progressTab.setAttribute("aria-selected", String(showingProgress));
      resumeTab.removeAttribute("aria-selected");
      resumeStudioTab.setAttribute("aria-current", name === "resume-workshop" ? "page" : "false");
      if (resumeAutofillTab) {
        resumeAutofillTab.setAttribute("aria-current", "false");
        resumeAutofillTab.setAttribute("aria-selected", "false");
      }
      resumeTab.setAttribute("aria-current", showingResume ? "page" : "false");
      resumeWorkshopTab.setAttribute("aria-selected", String(showingResume || name === "resume-workshop"));
      capturePreviewTab.setAttribute("aria-selected", String(showingCapturePreview));
      if (showingResume || name === "resume-workshop") {
        try { localStorage.setItem(RESUME_WORKSHOP_LAST_PAGE_KEY, name); } catch (_) {}
      }
      button.hidden = !showingProgress;
      if (showingProgress) {
        showWorkspace(opportunitiesPanel.hidden ? "applications" : "opportunities");
        startApplicationEvents();
      } else {
        document.querySelectorAll("[data-feed-filter], [data-opportunity-filter]").forEach(item => {
          item.classList.remove("is-active");
          item.setAttribute("aria-pressed", "false");
        });
        stopApplicationEvents();
      }
    }

    function refreshSavedResumeOptions() {
      if (!savedResumeSelect) return;
      const selectedId = savedResumeSelect.value;
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = "选择已有简历";
      savedResumeSelect.replaceChildren(placeholder);
      let items = [];
      try {
        const stored = JSON.parse(localStorage.getItem(RESUME_STUDIO_DOCS_KEY) || "null");
        if (Array.isArray(stored?.items)) items = stored.items;
      } catch (_) {}
      const resumes = items.filter(item => item && item.id && typeof item.markdown === "string" && item.markdown.trim());
      for (const item of resumes) {
        const option = document.createElement("option");
        option.value = String(item.id);
        option.textContent = String(item.name || "未命名简历");
        savedResumeSelect.add(option);
      }
      savedResumeSelect.disabled = resumes.length === 0;
      savedResumeSelect.value = resumes.some(item => String(item.id) === selectedId) ? selectedId : "";
    }

    function showWorkspace(name) {
      const showingApplications = name === "applications";
      button.hidden = !showingApplications;
      applicationsWorkspace.hidden = !showingApplications;
      opportunitiesPanel.hidden = showingApplications;
      document.querySelector("#opportunitiesTitle").textContent = opportunitiesTitleForFilter(activeIndustry);
      document.querySelector("#progressTitle").closest(".progress-heading").hidden = !showingApplications;
      document.querySelector("#applicationAside").hidden = !showingApplications;
      document.querySelector("#progressAsideOverview").hidden = !showingApplications;
      document.querySelector("#applicationHelpAside").hidden = !showingApplications;
      document.querySelector("#opportunityAside").hidden = showingApplications;
      document.querySelector("#applicationFavoritesAside").hidden = !showingApplications;
      document.querySelectorAll("[data-feed-filter]").forEach(item => {
        const selected = showingApplications && item.dataset.feedFilter === activeFeedFilter;
        item.classList.toggle("is-active", selected);
        item.setAttribute("aria-pressed", String(selected));
      });
      document.querySelectorAll("[data-opportunity-filter]").forEach(item => {
        const selected = !showingApplications && item.dataset.opportunityFilter === activeIndustry;
        item.classList.toggle("is-active", selected);
        item.setAttribute("aria-pressed", String(selected));
      });
      if (!showingApplications) renderOpportunities();
    }

    function focusOpportunityCompany(key) {
      if (!key) return;
      if (!opportunityFilterSnapshot) opportunityFilterSnapshot = {query:opportunitySearch.value, industry:opportunityIndustry.value, filter:activeCompanyFilter};
      focusedOpportunityCompany = key;
      showWorkspace("opportunities");
      renderOpportunities();
      document.querySelector("#opportunityFocusNotice").hidden = false;
    }

    function clearOpportunityCompanyFocus() {
      focusedOpportunityCompany = "";
      if (opportunityFilterSnapshot) {
        opportunitySearch.value = opportunityFilterSnapshot.query;
        opportunityIndustry.value = opportunityFilterSnapshot.industry;
        activeCompanyFilter = opportunityFilterSnapshot.filter;
      }
      opportunityFilterSnapshot = null;
      document.querySelector("#opportunityFocusNotice").hidden = true;
      renderOpportunities();
      syncCompanyFilterButtons();
    }

    function focusApplicationCompany(name) {
      if (!name) return;
      if (!applicationFilterSnapshot) applicationFilterSnapshot = {query:applicationSearch.value, filter:activeFeedFilter};
      focusedApplicationCompany = name;
      applicationSearch.value = name;
      activeFeedFilter = "all";
      showWorkspace("applications");
      document.querySelector("#applicationFocusNotice").hidden = false;
      renderApplicationFeed(visibleTable(applyDraftCompanyLabels(currentTable)));
    }

    function clearApplicationCompanyFocus() {
      focusedApplicationCompany = "";
      if (applicationFilterSnapshot) {
        applicationSearch.value = applicationFilterSnapshot.query;
        activeFeedFilter = applicationFilterSnapshot.filter;
      }
      applicationFilterSnapshot = null;
      document.querySelector("#applicationFocusNotice").hidden = true;
      renderApplicationFeed(visibleTable(applyDraftCompanyLabels(currentTable)));
    }

    function syncCompanyFilterButtons() {
      document.querySelectorAll("[data-company-filter]").forEach(item => {
        const selected = item.dataset.companyFilter === activeCompanyFilter && !focusedOpportunityCompany;
        item.classList.toggle("is-active", selected);
        item.setAttribute("aria-pressed", String(selected));
      });
    }

    function opportunitiesTitleForFilter(filter) {
      return filter === "全部" ? "公司总览" : "岗位机会";
    }

    async function loadCapturePreview() {
      capturePreviewList.replaceChildren(Object.assign(document.createElement("p"), { textContent: "正在检查本地抓包…" }));
      refreshCapturePreviewButton.disabled = true;
      try {
        const response = await fetch(DashboardApiRoutes.capturePreview);
        const result = await response.json();
        if (!response.ok || !result.ok) throw new Error(result.error || "预览读取失败");
        capturePreviewList.replaceChildren();
        if (!result.captures.length) {
          capturePreviewList.append(Object.assign(document.createElement("p"), { textContent: "没有找到 latest 抓包文件。" }));
          return;
        }
        for (const capture of result.captures) {
          const card = document.createElement("article");
          card.className = "capture-preview-item";
          const title = document.createElement("h3");
          title.textContent = capture.readable ? `${capture.company || capture.capture} · ${capture.capture}` : `${capture.capture} · 无法读取`;
          card.append(title);
          if (!capture.readable) { capturePreviewList.append(card); continue; }
          const count = document.createElement("p");
          count.textContent = `请求 ${capture.requests} 条；个人投递候选 ${capture.candidates.length} 条`;
          card.append(count);
          if (!capture.candidates.length) {
            const empty = document.createElement("p");
            empty.textContent = "未发现带响应数据的个人投递候选接口。";
            card.append(empty);
          }
          for (const candidate of capture.candidates) {
            const endpoint = document.createElement("p");
            endpoint.textContent = `${candidate.method} ${candidate.path} · HTTP ${candidate.http_status ?? "未知"} · 响应${candidate.response_present ? "完整" : "缺失"}`;
            card.append(endpoint);
            const details = document.createElement("pre");
            const arrays = (candidate.arrays || []).map(item => `${item.path}: ${item.count} 条 [${item.sample_fields.join(", ")}]`);
            const lines = [`顶层字段：${(candidate.response_top_level || []).join(", ") || "无"}`, ...arrays];
            if (candidate.rule) {
              lines.push(`规则列表：${candidate.rule.items_path}；记录 ${candidate.records}，解析 ${candidate.parsed}，跳过 ${candidate.skipped}`);
              for (const [field, amount] of Object.entries(candidate.field_coverage || {})) lines.push(`${field}字段：${amount}/${candidate.records}`);
            } else {
              lines.push("未匹配当前内置规则");
            }
            details.textContent = lines.join("\n");
            card.append(details);
          }
          capturePreviewList.append(card);
        }
      } catch (_error) {
        capturePreviewList.replaceChildren(Object.assign(document.createElement("p"), { textContent: "读取预览失败，请确认本地 Dashboard 可用。" }));
      } finally {
        refreshCapturePreviewButton.disabled = false;
      }
    }

    async function loadDashboard() {
      await Promise.all([
        loadProgressTable(),
        loadOpportunities(),
      ]);
      await loadCategories();
    }

    async function loadProgressTable() {
      const tableResponse = await fetch(DashboardApiRoutes.table);
      const tableResult = await tableResponse.json();
      if (!tableResult.ok) throw new Error(tableResult.error || "读取失败");
      jdMatches = tableResult.jd_matches.matches || [];
      currentTable = tableResult.table;
      tablePage = 1;
      renderTable(currentTable);
      setStatus("数据已加载", "已加载", "is-success");
    }

    async function loadOpportunities() {
      try {
        const response = await fetch(DashboardApiRoutes.jobCatalog);
        const result = await readJsonResponse(response, "岗位快照读取失败");
        if (!result.ok) throw new Error(result.error || "岗位快照读取失败");
        opportunityCatalogLoaded = true;
        opportunityCatalogError = "";
        renderOpportunityState(result.catalog);
        applicationEventCursor = Number(result.event_cursor) || applicationEventCursor;
      } catch (error) {
        opportunityCatalogLoaded = true;
        opportunityCatalogError = error.message || "岗位快照读取失败";
        renderCompanyFavoriteLists();
        renderOpportunityError(error.message || "岗位快照读取失败");
      }
    }

    async function readJsonResponse(response, action) {
      const contentType = response.headers.get("content-type") || "";
      if (!contentType.toLowerCase().includes("application/json")) {
        throw new Error(`${action}：服务返回了非 JSON 响应（HTTP ${response.status}），请重启本地 Dashboard 后重试。`);
      }
      try {
        return await response.json();
      } catch {
        throw new Error(`${action}：服务响应格式无效（HTTP ${response.status}），请重启本地 Dashboard 后重试。`);
      }
    }

    async function fileToBase64(file) {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      const chunkSize = 32768;
      for (let offset = 0; offset < bytes.length; offset += chunkSize) {
        binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize));
      }
      return btoa(binary);
    }

    function base64ToBlob(encoded, contentType) {
      const binary = atob(encoded);
      const bytes = new Uint8Array(binary.length);
      for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
      return new Blob([bytes], {type: contentType});
    }

    function downloadBlob(blob, filename) {
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    }

    async function startApplicationEvents() {
      if (applicationEvents || activeDashboardTab !== "progress" || document.hidden) return;
      await loadOpportunities();
      if (applicationEvents || activeDashboardTab !== "progress" || document.hidden) return;
      applicationEvents = new EventSource(DashboardApiRoutes.jobCatalogEvents(applicationEventCursor));
      applicationEvents.addEventListener("applications-changed", () => {
        if (catalogRefreshTimer) window.clearTimeout(catalogRefreshTimer);
        catalogRefreshTimer = window.setTimeout(() => {
          catalogRefreshTimer = 0;
          Promise.allSettled([loadOpportunities(), loadProgressTable()]);
        }, 120);
      });
    }

    function stopApplicationEvents() {
      if (applicationEvents) applicationEvents.close();
      applicationEvents = null;
      if (catalogRefreshTimer) window.clearTimeout(catalogRefreshTimer);
      catalogRefreshTimer = 0;
    }

    async function syncJobCatalog() {
      syncJobCatalogButton.disabled = true;
      try {
        setStatus("正在从腾讯文档读取岗位表……", "正在同步", "");
        const response = await fetch(DashboardApiRoutes.jobCatalogSync, {method:"POST",headers:{"content-type":"application/json"},body:"{}"});
        const result = await response.json();
        if (!response.ok || !result.ok) throw new Error(result.error || "同步失败");
        await loadOpportunities();
        setStatus(`同步完成：当前 ${companyRows.length} 家公司`, "同步成功", "is-success");
      } catch (error) { setStatus(error.message || "同步失败，旧快照已保留。", "同步失败", "is-error"); }
      finally { syncJobCatalogButton.disabled = false; }
    }

    async function loadCategories() {
      const response = await fetch(DashboardApiRoutes.jdCategories);
      const result = await response.json();
      if (!result.ok) throw new Error(result.error || "岗位分类读取失败");
      jdCategories = result.categories || [];
      if (!activeCategoryId && jdCategories.length) activeCategoryId = jdCategories[0].id;
      renderCategories();
    }

    async function refreshCategories() {
      if (activeResumeAnalysisController || categoryRefreshPending) return;
      categoryRefreshPending = true;
      refreshCategoriesButton.disabled = true;
      resumeCategorySelect.disabled = true;
      generateAdviceButton.disabled = true;
      setStatus("正在刷新", "分析中", "");
      try {
        const response = await fetch(DashboardApiRoutes.jdCategoriesRegenerate, { method: "POST" });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "岗位分类生成失败");
        jdCategories = result.categories || [];
        activeCategoryId = jdCategories[0]?.id || "";
        renderCategories();
        setStatus("已刷新", "已刷新", "is-success");
      } catch (error) {
        setStatus(error.message, "失败", "is-error");
      } finally {
        categoryRefreshPending = false;
        refreshCategoriesButton.disabled = Boolean(activeResumeAnalysisController);
        resumeCategorySelect.disabled = jdCategories.length === 0 || Boolean(activeResumeAnalysisController);
        generateAdviceButton.disabled = !currentResumeMarkdown.trim() || Boolean(activeResumeAnalysisController);
      }
    }
