    statusBar.addEventListener("mouseenter", () => { statusHovering = true; refreshStatusPause(); });
    statusBar.addEventListener("mouseleave", () => { statusHovering = false; refreshStatusPause(); });
    statusBar.addEventListener("focusin", () => { statusFocused = true; refreshStatusPause(); });
    statusBar.addEventListener("focusout", event => {
      if (!statusBar.contains(event.relatedTarget)) {
        statusFocused = false;
        refreshStatusPause();
      }
    });
    button.addEventListener("click", syncNow);
    settingsButton.addEventListener("click", () => {
      apiSettingsDialog.showModal();
      loadApiSettings();
    });
    closeApiSettings.addEventListener("click", () => apiSettingsDialog.close());
    apiSettingsDialog.addEventListener("click", event => {
      if (event.target === apiSettingsDialog) apiSettingsDialog.close();
    });
    document.querySelectorAll("[data-toggle-secret]").forEach(toggle => toggle.addEventListener("click", () => {
      const input = document.getElementById(toggle.dataset.toggleSecret);
      const visible = input.type === "password";
      input.type = visible ? "text" : "password";
      toggle.textContent = visible ? "隐藏" : "显示";
      toggle.setAttribute("aria-pressed", String(visible));
    }));
    saveLlmSettings.addEventListener("click", () => saveApiSettings("llm"));
    saveTencentSettings.addEventListener("click", () => saveApiSettings("tencent_docs"));
    testLlmSettings.addEventListener("click", () => testApiSettings("llm"));
    testTencentSettings.addEventListener("click", () => testApiSettings("tencent_docs"));
    progressTab.addEventListener("click", () => {
      showTab("progress");
      loadProgressTable().catch(error => setStatus(error.message || "投递进度刷新失败", "刷新失败", "is-error"));
    });
    resumeTab.addEventListener("click", () => showTab("resume"));
    const resumeStudioWorkspace = document.querySelector("#resumeStudioWorkspace");
    const oneClickApplyWorkspace = document.querySelector("#oneClickApplyWorkspace");
    const workshopSubpageKey = "jat.resumeWorkshop.subpage.v1";
    function showResumeWorkshopPage(page) {
      const isApply = page === "apply";
      resumeStudioWorkspace.hidden = isApply;
      oneClickApplyWorkspace.hidden = !isApply;
      resumeStudioTab.setAttribute("aria-current", String(!isApply));
      resumeAutofillTab.setAttribute("aria-current", String(isApply));
      resumeAutofillTab.setAttribute("aria-selected", String(isApply));
      resumeWorkshopTab.setAttribute("aria-selected", String(!isApply));
      try { localStorage.setItem(workshopSubpageKey, isApply ? "apply" : "resume"); } catch (_) {}
      if (isApply && typeof loadOneClickApplyProfile === "function") loadOneClickApplyProfile();
      if (!isApply && typeof syncStudioZoom === "function") syncStudioZoom();
    }
    resumeStudioTab.addEventListener("click", () => {
      showTab("resume-studio");
      showResumeWorkshopPage("resume");
    });
    resumeAutofillTab.addEventListener("click", () => {
      showTab("apply");
      showResumeWorkshopPage("apply");
    });
    resumeWorkshopTab.addEventListener("click", () => {
      showTab("resume-workshop");
      showResumeWorkshopPage("resume");
    });
    capturePreviewTab.addEventListener("click", () => showTab("capture-preview"));
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) stopApplicationEvents();
      else if (activeDashboardTab === "progress") {
        startApplicationEvents();
        loadProgressTable().catch(error => setStatus(error.message || "投递进度刷新失败", "刷新失败", "is-error"));
      }
    });
    refreshCapturePreviewButton.addEventListener("click", loadCapturePreview);
    opportunitySearch.addEventListener("input", () => {
      opportunityPage = 1;
      renderOpportunities();
    });
    opportunityIndustry.addEventListener("change", () => { opportunityPage = 1; renderOpportunities(); });
    document.querySelectorAll("[data-company-filter]").forEach(item => item.addEventListener("click", () => {
      activeCompanyFilter = item.dataset.companyFilter;
      focusedOpportunityCompany = "";
      opportunityFilterSnapshot = null;
      opportunityPage = 1;
      syncCompanyFilterButtons();
      renderOpportunities();
    }));
    document.querySelector("#opportunityFocusNotice button").addEventListener("click", clearOpportunityCompanyFocus);
    document.querySelector("#applicationFocusNotice button").addEventListener("click", clearApplicationCompanyFocus);
    manageIndustryCategories.addEventListener("click", openIndustryMappingDialog);
    document.querySelector("#closeIndustryMapping").addEventListener("click", () => industryMappingDialog.close());
    saveIndustryMappings.addEventListener("click", saveIndustryCategoryMappings);
    opportunityPrevPage.addEventListener("click", () => {
      opportunityPage = Math.max(1, opportunityPage - 1);
      renderOpportunities();
    });
    opportunityNextPage.addEventListener("click", () => {
      opportunityPage += 1;
      renderOpportunities();
    });
    const commitOpportunityPage = () => {
      const requestedPage = Number.parseInt(opportunityPageInput.value, 10);
      const totalPages = Number.parseInt(opportunityPageTotal.textContent, 10) || 1;
      opportunityPage = Number.isFinite(requestedPage) ? Math.min(Math.max(1, requestedPage), totalPages) : opportunityPage;
      renderOpportunities();
    };
    opportunityPageInput.addEventListener("change", commitOpportunityPage);
    opportunityPageInput.addEventListener("keydown", event => {
      if (event.key === "Enter") {
        event.preventDefault();
        commitOpportunityPage();
        opportunityPageInput.blur();
      }
    });
    tablePrevPage.addEventListener("click", () => {
      tablePage = Math.max(1, tablePage - 1);
      renderTable(currentTable);
    });
    document.addEventListener("click", event => {
      if (syncStatusMenuOpen && !event.target.closest(".sync-status-header")) {
        syncStatusMenuOpen = false;
        renderTable(currentTable);
      }
    });
    document.addEventListener("keydown", event => {
      if (syncStatusMenuOpen && event.key === "Escape") {
        syncStatusMenuOpen = false;
        renderTable(currentTable);
      }
    });
    tableNextPage.addEventListener("click", () => {
      tablePage += 1;
      renderTable(currentTable);
    });
    tablePageNumbers.addEventListener("click", event => {
      const pageButton = event.target.closest("button[data-page]");
      if (!pageButton) return;
      tablePage = Number(pageButton.dataset.page);
      renderTable(currentTable);
    });
    refreshCategoriesButton.addEventListener("click", refreshCategories);
    async function loadResumeSkills() {
      const response = await fetch(DashboardApiRoutes.resumeSkills); const result = await response.json();
      const selectedSkillIds = new Set(Array.from(resumeSkillSelect.selectedOptions, option => option.value));
      resumeSkills = result.skills || []; resumeSkillSelect.replaceChildren();
      resumeSkillHelp.hidden = true;
      resumeSkillSelect.hidden = resumeSkills.length === 0;
      resumeSkillSelect.closest("label").hidden = resumeSkills.length === 0;
      resumeSkillDefault.hidden = false;
      if (resumeSkills.length) resumeSkillSelect.size = Math.min(4, Math.max(1, resumeSkills.length));
      for (const skill of resumeSkills) resumeSkillSelect.add(new Option(skill.name, skill.id));
      for (const option of resumeSkillSelect.options) option.selected = selectedSkillIds.has(option.value);
      updateAnalysisModeLabel();
      resumeSkillList.replaceChildren();
      for (const skill of resumeSkills) {
        const row = document.createElement("div"); row.className = "skill-item";
        const label = document.createElement("span"); label.textContent = `${skill.name} · Markdown`; row.appendChild(label);
        const view = renderSmallButton("查看", () => { resumeSkillHelp.textContent = skill.content; resumeSkillHelp.hidden = false; }); row.appendChild(view);
        const remove = renderSmallButton("移除", async () => { const r = await fetch(DashboardApiRoutes.resumeSkillsDelete, {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:skill.id})}); const d = await r.json(); if (!d.ok) throw new Error(d.error); await loadResumeSkills(); }); row.appendChild(remove);
        resumeSkillList.appendChild(row);
      }
    }
    importSkillButton.addEventListener("click", () => skillFile.click());
    skillFile.addEventListener("change", async () => {
      const file = skillFile.files?.[0]; if (!file) return;
      const content = await file.text(); const name = file.name.replace(/\.md$/i, "");
      const result = await fetch(DashboardApiRoutes.resumeSkills, {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name,content})}).then(r=>r.json());
      if (!result.ok) { setStatus(result.error, "失败", "is-error"); return; }
      await loadResumeSkills();
      setStatus("Skill 已导入", "已保存", "is-success"); skillFile.value = "";
    });
    syncJobCatalogButton.addEventListener("click", syncJobCatalog);
    resumeCategorySelect.addEventListener("change", () => {
      if (activeResumeAnalysisController) return;
      activeCategoryId = resumeCategorySelect.value;
      resumeCategorySelect.blur();
      resumeTargetSummary.setAttribute("aria-expanded", "false");
      resumeTargetPopover.hidden = true;
      activeAnchorId = ""; activeCommentId = "";
      renderCachedAdvice();
    });
    resumeSkillSelect.addEventListener("change", updateAnalysisModeLabel);
    resumeThinkingMode.addEventListener("change", () => {
      if (activeResumeAnalysisController) return;
      resumeThinkingMode.blur();
      try { localStorage.setItem("resumeThinkingMode", resumeThinkingMode.value); } catch (_) {}
    });
    resumeThinkingMode.addEventListener("pointerdown", () => resumeThinkingMode.classList.add("is-pointer-focused"));
    resumeThinkingMode.addEventListener("keydown", () => resumeThinkingMode.classList.remove("is-pointer-focused"));
    resumeThinkingMode.addEventListener("blur", () => resumeThinkingMode.classList.remove("is-pointer-focused"));
    analysisModeSummary.addEventListener("click", () => {
      if (activeResumeAnalysisController) return;
      const expanded = analysisModeSummary.getAttribute("aria-expanded") === "true";
      analysisModeSummary.setAttribute("aria-expanded", String(!expanded));
      analysisModePopover.hidden = expanded;
      if (expanded) resumeSkillHelp.hidden = true;
    });
    resumeTargetSummary.addEventListener("click", () => {
      if (activeResumeAnalysisController) return;
      const expanded = resumeTargetSummary.getAttribute("aria-expanded") === "true";
      resumeTargetSummary.setAttribute("aria-expanded", String(!expanded));
      resumeTargetPopover.hidden = expanded;
    });
    document.addEventListener("click", event => {
      if (!event.target.closest(".resume-target-control")) {
        resumeTargetSummary.setAttribute("aria-expanded", "false");
        resumeTargetPopover.hidden = true;
      }
      if (!event.target.closest(".analysis-mode-control")) {
        analysisModeSummary.setAttribute("aria-expanded", "false");
        analysisModePopover.hidden = true;
        resumeSkillHelp.hidden = true;
      }
      if (!event.target.closest(".resume-export-control")) {
        exportResumeButton.setAttribute("aria-expanded", "false");
        resumeExportMenu.hidden = true;
      }
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        const wasTargetOpen = resumeTargetSummary.getAttribute("aria-expanded") === "true";
        const wasAnalysisModeOpen = analysisModeSummary.getAttribute("aria-expanded") === "true";
        const wasExportOpen = exportResumeButton.getAttribute("aria-expanded") === "true";
        analysisModeSummary.setAttribute("aria-expanded", "false");
        analysisModePopover.hidden = true;
        resumeTargetSummary.setAttribute("aria-expanded", "false");
        resumeTargetPopover.hidden = true;
        resumeSkillHelp.hidden = true;
        exportResumeButton.setAttribute("aria-expanded", "false");
        resumeExportMenu.hidden = true;
        if (wasTargetOpen) resumeTargetSummary.focus();
        else if (wasAnalysisModeOpen) analysisModeSummary.focus();
        else if (wasExportOpen && !exportResumeButton.disabled) exportResumeButton.focus();
      }
    });
    resumeExportMenu.addEventListener("keydown", event => {
      const items = Array.from(resumeExportMenu.querySelectorAll('[role="menuitem"]:not(:disabled)'));
      if (!items.length) return;
      const index = items.indexOf(document.activeElement);
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        items[(index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length].focus();
      } else if (event.key === "Home" || event.key === "End") {
        event.preventDefault();
        items[event.key === "Home" ? 0 : items.length - 1].focus();
      }
    });
    uploadResumeButton.addEventListener("click", () => {
      resumeFile.click();
    });
    savedResumeSelect.addEventListener("change", () => {
      const selectedId = savedResumeSelect.value;
      savedResumeSelect.blur();
      if (!selectedId) return;
      let doc = null;
      try {
        const stored = JSON.parse(localStorage.getItem("jat.resumeStudio.docs.v2") || "null");
        doc = stored?.items?.find(item => String(item.id) === selectedId) || null;
      } catch (_) {}
      if (!doc || typeof doc.markdown !== "string" || !doc.markdown.trim()) {
        refreshSavedResumeOptions();
        setStatus("这份简历暂不可用，请重新选择。", "读取失败", "is-error");
        return;
      }
      activeResumeAnalysisController?.abort();
      activeResumeAnalysisController = null;
      resumeImportSequence += 1;
      resumeFile.value = "";
      uploadedResumeText = doc.markdown;
      currentResumeMarkdown = doc.markdown;
      originalResumeDocxBase64 = "";
      originalResumeFormat = "md";
      wordRewriteOperations = [];
      currentResumeAnnotationMap = null;
      currentResumeByAnchor = {};
      resumeUndo = [];
      adviceCache = {};
      resumeSourceEditor.hidden = true;
      resumeSourceTextarea.value = "";
      resumeSourceTextarea.disabled = false;
      adviceOutput.replaceChildren();
      adviceOutput.hidden = true;
      cancelAdviceButton.hidden = true;
      uploadResumeButton.disabled = false;
      resumeFileName.textContent = doc.name || "我的简历";
      resumeFileName.title = resumeFileName.textContent;
      renderResumeReadyView();
      const hasResume = Boolean(currentResumeMarkdown.trim());
      generateAdviceButton.disabled = !hasResume;
      exportResumeButton.disabled = !hasResume;
      resumeCategorySelect.disabled = jdCategories.length === 0;
      resumeTargetSummary.disabled = false;
      resumeTargetSummary.setAttribute("aria-expanded", "false");
      resumeTargetPopover.hidden = true;
      resumeThinkingMode.disabled = false;
      resumeSkillSelect.disabled = false;
      analysisModeSummary.disabled = false;
      refreshCategoriesButton.disabled = false;
      setStatus(`已载入「${resumeFileName.textContent}」`, "已载入", "is-success");
    });
    generateAdviceButton.addEventListener("click", generateAdvice);
    cancelAdviceButton.addEventListener("click", () => activeResumeAnalysisController?.abort());
    deleteResumeButton.addEventListener("click", () => {
      activeResumeAnalysisController?.abort();
      activeResumeAnalysisController = null;
      resumeImportSequence += 1;
      uploadedResumeText = "";
      currentResumeMarkdown = "";
      originalResumeDocxBase64 = "";
      originalResumeFormat = "md";
      wordRewriteOperations = [];
      currentResumeAnnotationMap = null;
      currentResumeByAnchor = {};
      resumeUndo = [];
      adviceCache = {};
      resumeFile.value = "";
      savedResumeSelect.value = "";
      resumeFileName.textContent = "未选择文件";
      resumeFileName.title = "未选择简历";
      resumeSourceEditor.hidden = true;
      resumeSourceTextarea.disabled = false;
      resumeReadyView.replaceChildren();
      resumeReadyView.hidden = true;
      resumeEmptyState.hidden = false;
      adviceOutput.replaceChildren();
      adviceOutput.hidden = true;
      generateAdviceButton.disabled = true;
      saveResumeMarkdownButton.disabled = true;
      cancelResumeMarkdownButton.disabled = true;
      exportResumeButton.disabled = true;
      uploadResumeButton.disabled = false;
      cancelAdviceButton.hidden = true;
      resumeCategorySelect.disabled = jdCategories.length === 0;
      resumeTargetSummary.disabled = false;
      resumeTargetSummary.setAttribute("aria-expanded", "false");
      resumeTargetPopover.hidden = true;
      resumeThinkingMode.disabled = false;
      resumeSkillSelect.disabled = false;
      analysisModeSummary.disabled = false;
      refreshCategoriesButton.disabled = false;
      setStatus("已删除", "已删除", "is-success");
    });
    resumeFile.addEventListener("change", async () => {
      const file = resumeFile.files && resumeFile.files[0];
      if (!file) return;
      const importSequence = ++resumeImportSequence;
      uploadResumeButton.disabled = true;
      generateAdviceButton.disabled = true;
      exportResumeButton.disabled = true;
      setStatus("正在读取简历……", "读取中", "");
      try {
        if (file.size > 10 * 1024 * 1024) throw new Error("简历文件不能超过 10 MB。");
        const contentBase64 = await fileToBase64(file);
        const response = await fetch(DashboardApiRoutes.resumeImport, {
          method: "POST",
          headers: {"content-type": "application/json"},
          body: JSON.stringify({filename: file.name, content_base64: contentBase64}),
        });
        const result = await readJsonResponse(response, "简历读取失败");
        if (importSequence !== resumeImportSequence) return;
        if (!response.ok || !result.ok) throw new Error(result.error || "简历读取失败");
        uploadedResumeText = result.markdown;
        currentResumeMarkdown = result.markdown;
        originalResumeDocxBase64 = result.source_docx_base64 || "";
        originalResumeFormat = result.source_format || "md";
        wordRewriteOperations = [];
        currentResumeAnnotationMap = null;
        currentResumeByAnchor = {};
        resumeUndo = [];
        adviceCache = {};
        adviceOutput.replaceChildren();
        adviceOutput.hidden = true;
        savedResumeSelect.value = "";
        resumeFileName.textContent = file.name;
        resumeFileName.title = file.name;
        renderResumeReadyView();
        generateAdviceButton.disabled = !currentResumeMarkdown.trim();
        exportResumeButton.disabled = !currentResumeMarkdown.trim();
        setStatus(`上传完成，已读取 ${file.name}`, "已读取", "is-success");
      } catch (error) {
        if (importSequence !== resumeImportSequence) return;
        resumeFile.value = "";
        const retainedResume = Boolean(currentResumeMarkdown.trim());
        setStatus(`${error.message || "简历读取失败"}${retainedResume ? "；仍保留原简历，可继续使用。" : ""}`, "读取失败", "is-error");
      } finally {
        if (importSequence === resumeImportSequence) {
          uploadResumeButton.disabled = false;
          const hasResume = Boolean(currentResumeMarkdown.trim());
          generateAdviceButton.disabled = !hasResume || Boolean(activeResumeAnalysisController);
          exportResumeButton.disabled = !hasResume;
        }
      }
    });
    cancelResumeMarkdownButton.addEventListener("click", () => {
      resumeSourceTextarea.value = currentResumeMarkdown;
      saveResumeMarkdownButton.disabled = true;
      cancelResumeMarkdownButton.disabled = true;
      generateAdviceButton.disabled = !currentResumeMarkdown.trim() || Boolean(activeResumeAnalysisController);
      exportResumeButton.disabled = !currentResumeMarkdown.trim();
      renderCachedAdvice();
    });
    resumeSourceTextarea.addEventListener("input", () => {
      const changed = resumeSourceTextarea.value !== currentResumeMarkdown;
      saveResumeMarkdownButton.disabled = !changed;
      cancelResumeMarkdownButton.disabled = !changed;
      generateAdviceButton.disabled = changed || !currentResumeMarkdown.trim() || Boolean(activeResumeAnalysisController);
      exportResumeButton.disabled = changed || !currentResumeMarkdown.trim();
      if (changed) {
        adviceOutput.replaceChildren();
        adviceOutput.hidden = true;
      }
    });
    saveResumeMarkdownButton.addEventListener("click", () => {
      const updated = resumeSourceTextarea.value;
      if (updated === currentResumeMarkdown) {
        saveResumeMarkdownButton.disabled = true;
        cancelResumeMarkdownButton.disabled = true;
        generateAdviceButton.disabled = !currentResumeMarkdown.trim();
        renderCachedAdvice();
        return;
      }
      if (originalResumeDocxBase64) wordRewriteOperations.push({type: "manual", before: currentResumeMarkdown, after: updated});
      currentResumeMarkdown = uploadedResumeText = updated;
      resumeUndo = [];
      for (const cached of Object.values(adviceCache)) {
        cached.advice.source_markdown = updated;
        for (const comment of cached.advice.comments || []) if (comment.status === "pending") comment.status = "stale";
      }
      saveResumeMarkdownButton.disabled = true;
      cancelResumeMarkdownButton.disabled = true;
      generateAdviceButton.disabled = !currentResumeMarkdown.trim();
      const cached = adviceCache[activeCategoryId];
      if (cached) renderAdvice(cached.advice);
      else { adviceOutput.replaceChildren(); adviceOutput.hidden = true; }
      setStatus("简历文本已更新，请重新分析后再应用建议。", "需重新分析", "is-warning");
    });
    exportResumeButton.addEventListener("click", () => {
      const expanded = exportResumeButton.getAttribute("aria-expanded") === "true";
      exportResumeButton.setAttribute("aria-expanded", String(!expanded));
      resumeExportMenu.hidden = expanded;
      if (!expanded) resumeExportMenu.querySelector("[data-export-format]")?.focus();
    });
    resumeExportMenu.addEventListener("click", event => {
      const option = event.target.closest("[data-export-format]");
      if (option) exportResume(option.dataset.exportFormat);
    });
    applicationSearch.addEventListener("input", () => {
      renderApplicationFeed(visibleTable(applyDraftCompanyLabels(currentTable)));
    });
    applicationStatusFilter.addEventListener("change", () => {
      activeFeedFilter = applicationStatusFilter.value;
      document.querySelectorAll("[data-feed-filter]").forEach(item => {
        const active = item.dataset.feedFilter === activeFeedFilter;
        item.classList.toggle("is-active", active);
        item.setAttribute("aria-pressed", String(active));
      });
      renderApplicationFeed(visibleTable(applyDraftCompanyLabels(currentTable)));
    });
    document.querySelectorAll("[data-feed-filter]").forEach(item => item.addEventListener("click", () => {
      showWorkspace("applications");
      activeFeedFilter = item.dataset.feedFilter;
      applicationStatusFilter.value = activeFeedFilter;
      document.querySelectorAll("[data-feed-filter]").forEach(filter => {
        const active = filter === item;
        filter.classList.toggle("is-active", active);
        filter.setAttribute("aria-pressed", String(active));
      });
      renderApplicationFeed(visibleTable(applyDraftCompanyLabels(currentTable)));
    }));
    document.querySelectorAll(".sidebar-group-toggle[aria-expanded]").forEach(toggle => toggle.addEventListener("click", () => {
      const expanded = toggle.getAttribute("aria-expanded") === "true";
      const content = document.getElementById(toggle.getAttribute("aria-controls"));
      toggle.setAttribute("aria-expanded", String(!expanded));
      content.hidden = expanded;
    }));
    document.querySelectorAll("[data-opportunity-filter]").forEach(item => item.addEventListener("click", () => {
      activeIndustry = item.dataset.opportunityFilter;
      opportunityPage = 1;
      document.querySelectorAll("[data-opportunity-filter]").forEach(filter => {
        const active = filter === item;
        filter.classList.toggle("is-active", active);
        filter.setAttribute("aria-pressed", String(active));
      });
      renderIndustryTabs();
      showWorkspace("opportunities");
    }));
    async function exportResume(outputFormat) {
      if (!currentResumeMarkdown) { setStatus("请先上传简历。", "待上传", "is-warning"); return; }
      const restoreFocus = resumeExportMenu.contains(document.activeElement);
      const labels = {doc: "Word 97-2003", docx: "Word", md: "Markdown", pdf: "PDF"};
      const label = labels[outputFormat] || "简历";
      exportResumeButton.setAttribute("aria-expanded", "false");
      resumeExportMenu.hidden = true;
      exportResumeButton.disabled = true;
      for (const option of resumeExportMenu.querySelectorAll("button")) option.disabled = true;
      try {
        const preservingLayout = originalResumeDocxBase64 && outputFormat !== "md";
        setStatus(preservingLayout ? `正在保留原排版并生成 ${label}……` : `正在生成 ${label} 简历……`, "导出中", "");
        const response = await fetch(DashboardApiRoutes.resumeExport, {
          method: "POST",
          headers: {"content-type": "application/json"},
          body: JSON.stringify({
            output_format: outputFormat,
            resume_text: currentResumeMarkdown,
            source_format: originalResumeFormat,
            source_docx_base64: originalResumeDocxBase64,
            rewrite_operations: wordRewriteOperations,
          }),
        });
        const result = await readJsonResponse(response, `${label} 导出失败`);
        if (!response.ok || !result.ok) throw new Error(result.error || `${label} 导出失败`);
        const blob = base64ToBlob(result.content_base64, result.mime_type || "application/octet-stream");
        const extension = result.extension || `.${outputFormat}`;
        downloadBlob(blob, `${(resumeFileName.textContent || "简历").replace(/\.[^.]+$/, "")}${extension}`);
        setStatus(preservingLayout ? `${label} 简历已保留原排版并导出。` : `${label} 简历已导出到本地。`, "已导出", "is-success");
      } catch (error) {
        setStatus(error.message || `${label} 导出失败`, "导出失败", "is-error");
      } finally {
        exportResumeButton.disabled = false;
        for (const option of resumeExportMenu.querySelectorAll("button")) option.disabled = false;
        if (restoreFocus && document.activeElement === document.body) exportResumeButton.focus();
      }
    }
    async function loadApiSettings() {
      llmSettingsMessage.textContent = "";
      tencentSettingsMessage.textContent = "";
      try {
        const response = await fetch(DashboardApiRoutes.settings, {cache: "no-store"});
        const result = await response.json();
        if (response.status === 404) throw Object.assign(new Error("请重启 Dashboard 后重试"), {settingsUnavailable: true});
        if (!response.ok || !result.ok) throw new Error(result.error || "读取失败");
        const {llm, tencent_docs: tencent, connections} = result.settings;
        llmBaseUrl.value = llm.base_url || "";
        llmModel.value = llm.model || "";
        llmTimeout.value = llm.timeout_seconds || "180";
        llmApiKey.value = "";
        llmApiKey.placeholder = llm.api_key_source === "environment"
          ? "由环境变量提供" : llm.api_key_configured ? "已保存，留空保留" : "输入 API Key";
        llmSettingsStatus.textContent = llm.api_key_configured ? "已连接" : "未连接";
        llmSettingsMessage.textContent = llm.environment_override ? "环境变量优先生效" : "";
        tencentDocsToken.value = "";
        tencentDocsToken.placeholder = tencent.token_source === "environment"
          ? "由环境变量提供" : tencent.token_configured ? "已保存，留空保留" : "输入访问令牌";
        tencentSettingsStatus.textContent = tencent.token_configured ? "已连接" : "未连接";
        tencentSettingsMessage.textContent = tencent.environment_override ? "环境变量优先生效" : "";
        progressConnectionStatus.textContent = `${connections.queryable_companies} 家可查询`;
        captureExtensionStatus.textContent = document.documentElement.dataset.jatCaptureExtension === "connected"
          ? "已连接" : "未连接";
      } catch (error) {
        const unavailable = error.settingsUnavailable === true;
        llmSettingsStatus.textContent = unavailable ? "需重启" : "读取失败";
        tencentSettingsStatus.textContent = unavailable ? "需重启" : "读取失败";
        progressConnectionStatus.textContent = unavailable ? "需重启" : "读取失败";
        captureExtensionStatus.textContent = document.documentElement.dataset.jatCaptureExtension === "connected"
          ? "已连接" : "未连接";
        llmSettingsMessage.textContent = error.message || "读取配置失败";
      }
    }

    async function saveApiSettings(service) {
      const buttonEl = service === "llm" ? saveLlmSettings : saveTencentSettings;
      const messageEl = service === "llm" ? llmSettingsMessage : tencentSettingsMessage;
      const secretEl = service === "llm" ? llmApiKey : tencentDocsToken;
      const payload = service === "llm"
        ? {service, base_url: llmBaseUrl.value, model: llmModel.value, api_key: llmApiKey.value, timeout_seconds: llmTimeout.value}
        : {service, token: tencentDocsToken.value};
      buttonEl.disabled = true;
      messageEl.textContent = "保存中…";
      try {
        const response = await fetch(DashboardApiRoutes.settings, {
          method: "POST",
          headers: {"content-type": "application/json"},
          body: JSON.stringify(payload),
        });
        const result = await response.json();
        if (response.status === 404) throw new Error("请重启 Dashboard 后重试");
        if (!response.ok || !result.ok) throw new Error(result.error || "保存失败");
        secretEl.value = "";
        await loadApiSettings();
        const settings = result.settings[service];
        messageEl.textContent = settings.environment_override
          ? "已保存；环境变量优先生效" : "已保存到本机";
      } catch (error) {
        messageEl.textContent = error.message || "保存失败";
      } finally {
        buttonEl.disabled = false;
      }
    }

    async function testApiSettings(service) {
      const buttonEl = service === "llm" ? testLlmSettings : testTencentSettings;
      const messageEl = service === "llm" ? llmSettingsMessage : tencentSettingsMessage;
      const statusEl = service === "llm" ? llmSettingsStatus : tencentSettingsStatus;
      const payload = service === "llm"
        ? {service, base_url: llmBaseUrl.value, model: llmModel.value, api_key: llmApiKey.value, timeout_seconds: llmTimeout.value}
        : {service, token: tencentDocsToken.value};
      buttonEl.disabled = true;
      messageEl.textContent = "测试中…";
      try {
        const response = await fetch(DashboardApiRoutes.settingsTest, {
          method: "POST",
          headers: {"content-type": "application/json"},
          body: JSON.stringify(payload),
        });
        const result = await response.json();
        if (response.status === 404) throw new Error("请重启 Dashboard 后重试");
        if (!response.ok || !result.ok) throw new Error(result.error || "连接失败");
        statusEl.textContent = "已连接";
        messageEl.textContent = "连接成功";
      } catch (error) {
        statusEl.textContent = "连接失败";
        messageEl.textContent = error.message || "连接失败";
      } finally {
        buttonEl.disabled = false;
      }
    }

    clearLegacyAdviceCache();
    loadResumeSkills().catch(error => setStatus(error.message, "失败", "is-error"));
    loadDashboard().catch(error => {
      setStatus(error.message, "失败", "is-error");
    });
