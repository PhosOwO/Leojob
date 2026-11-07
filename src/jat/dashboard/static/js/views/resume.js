    const resumeEmptyState = document.querySelector("#resumeEmptyState");
    const resumeReadyView = document.querySelector("#resumeReadyView");

    function renderResumeReadyView() {
      adviceOutput.replaceChildren();
      adviceOutput.hidden = true;
      resumeReadyView.replaceChildren();
      if (!currentResumeMarkdown.trim()) {
        resumeReadyView.hidden = true;
        resumeEmptyState.hidden = false;
        return;
      }
      const documentCard = document.createElement("article");
      documentCard.className = "resume-ready-document";
      const header = document.createElement("header");
      const title = document.createElement("h3");
      title.textContent = "简历预览";
      const hint = document.createElement("span");
      hint.textContent = "可通过“编辑文本”调整内容";
      header.append(title, hint);
      const content = renderResumeMarkdown(currentResumeMarkdown, [], null);
      content.classList.add("resume-section-content");
      documentCard.append(header, content);
      resumeReadyView.appendChild(documentCard);
      resumeEmptyState.hidden = true;
      resumeReadyView.hidden = false;
    }

    async function generateAdvice() {
      if (activeResumeAnalysisController || categoryRefreshPending) return;
      if (!activeCategoryId) {
        setStatus("请先选择或刷新岗位分类", "待选择", "is-warning");
        return;
      }
      const categoryId = activeCategoryId;
      const category = jdCategories.find(item => item.id === categoryId);
      const text = currentResumeMarkdown;
      if (!text) {
        setStatus("请先上传简历文件", "待上传", "is-warning");
        return;
      }
      resumeEmptyState.hidden = true;
      resumeReadyView.hidden = true;
      adviceOutput.hidden = false;
      generateAdviceButton.disabled = true;
      uploadResumeButton.disabled = true;
      editResumeMarkdownButton.disabled = true;
      cancelAdviceButton.hidden = false;
      const controller = new AbortController();
      activeResumeAnalysisController = controller;
      resumeCategorySelect.disabled = true;
      refreshCategoriesButton.disabled = true;
      resumeSkillSelect.disabled = true;
      resumeThinkingMode.disabled = true;
      analysisModeSummary.disabled = true;
      analysisModeSummary.setAttribute("aria-expanded", "false");
      analysisModePopover.hidden = true;
      const requestStarted = performance.now();
      let firstCommentMs = null;
        const streamingPanel = createStreamingAdvicePanel(category?.label || "当前岗位");
        adviceOutput.replaceChildren(streamingPanel.root);
      setStatus("正在分析", "生成中", "");
      try {
        const response = await fetch(DashboardApiRoutes.resumeCategoryAdvice, {
          method: "POST",
          headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
          signal: controller.signal,
          body: JSON.stringify({ category_id: categoryId, resume_text: text, skill_ids: Array.from(resumeSkillSelect.selectedOptions, option => option.value), thinking_mode: resumeThinkingMode.value }),
        });
        if (!response.ok || !response.body) throw new Error("无法启动简历分析流，请重试。");
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let result = null;
        while (true) {
          const { value, done } = await reader.read();
          if (activeResumeAnalysisController !== controller) return;
          buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
          let boundary;
          while ((boundary = buffer.indexOf("\n\n")) >= 0) {
            const frame = buffer.slice(0, boundary); buffer = buffer.slice(boundary + 2);
            const event = frame.match(/^event:\s*(.+)$/m)?.[1];
            const line = frame.match(/^data:\s*(.+)$/m)?.[1];
            if (!line) continue;
            const payload = JSON.parse(line);
            if (event === "comment") {
              if (firstCommentMs === null) firstCommentMs = Math.round(performance.now() - requestStarted);
              streamingPanel.comments.push(payload.comment || {});
              renderStreamingComments(streamingPanel);
              setStatus(`已生成 ${streamingPanel.comments.length} 条批注，正在继续分析`, "分析中", "");
            } else if (event === "complete") result = payload;
            else if (event === "error") throw new Error(payload.error || "简历分析失败，未获得完整结果。");
          }
          if (done) break;
        }
        if (activeResumeAnalysisController !== controller) return;
        if (!result) throw new Error("分析连接中断，结果不完整，请重新分析。");
        const fullRequestMs = Math.round(performance.now() - requestStarted);
        const firstValidCommentMs = firstCommentMs ?? (result.advice?.comments?.length ? fullRequestMs : null);
        console.info("resume_analysis_timing", { first_valid_comment_ms: firstValidCommentMs, full_request_ms: fullRequestMs });
        if (!result.ok) throw new Error(result.error || "建议生成失败");
        result.advice.category_id = categoryId;
        result.advice.category_label = category?.label || "";
        syncAdviceWithCurrentResume(result.advice);
        adviceCache[categoryId] = {
          category_id: categoryId,
          category_label: category?.label || "",
          advice: result.advice,
          saved_at: new Date().toISOString(),
        };
        activeAnchorId = "";
        activeCommentId = "";
        if (activeCategoryId === categoryId) {
          renderAdvice(result.advice);
          setStatus("分析完成", "已生成", "is-success");
        } else {
          setStatus("分析已暂存", "已生成", "is-success");
        }
      } catch (error) {
        if (activeResumeAnalysisController !== controller) return;
        const message = error.name === "AbortError" ? "分析已取消，已收到的批注不构成完整结果。请重新分析以获取完整结果。" : error.message;
        if (activeCategoryId === categoryId) {
          adviceOutput.replaceChildren();
          adviceOutput.hidden = true;
          renderResumeReadyView();
        }
        setStatus(message, error.name === "AbortError" ? "已取消" : "失败", "is-error");
      } finally {
        if (activeResumeAnalysisController === controller) {
          activeResumeAnalysisController = null;
          cancelAdviceButton.hidden = true;
          uploadResumeButton.disabled = false;
          generateAdviceButton.disabled = !currentResumeMarkdown.trim();
          editResumeMarkdownButton.disabled = !currentResumeMarkdown.trim();
          resumeCategorySelect.disabled = jdCategories.length === 0;
          refreshCategoriesButton.disabled = false;
          resumeSkillSelect.disabled = false;
          resumeThinkingMode.disabled = false;
          analysisModeSummary.disabled = false;
        }
      }
    }

    function createStreamingAdvicePanel(categoryLabel) {
      const root = document.createElement("div");
      const summary = document.createElement("article"); summary.className = "review-summary";
      const pill = document.createElement("span"); pill.className = "decision-pill revise is-loading"; pill.textContent = "正在分析";
      const copy = document.createElement("div"); copy.className = "review-summary-copy";
      const heading = document.createElement("h3"); heading.textContent = `${categoryLabel} · 正在生成简历批注`;
      const detail = document.createElement("p"); detail.textContent = "简历已就位，右侧批注会在完成校验后逐项出现。";
      copy.append(heading, detail); summary.append(pill, copy); root.appendChild(summary);
      const workspace = document.createElement("section"); workspace.className = "resume-review-workspace";
      const documentView = document.createElement("div"); documentView.className = "resume-review-document";
      const documentSection = document.createElement("article"); documentSection.className = "resume-review-section";
      documentSection.id = "resume-markdown-document";
      const content = renderResumeMarkdown(currentResumeMarkdown, [], null); content.classList.add("resume-section-content");
      documentSection.appendChild(content); documentView.appendChild(documentSection);
      const proposals = document.createElement("div"); proposals.className = "comment-list"; proposals.id = "resumeProposals"; proposals.setAttribute("aria-live", "polite");
      const placeholder = document.createElement("article"); placeholder.className = "comment-card streaming-placeholder";
      placeholder.textContent = "正在检查简历段落与岗位要求…"; proposals.appendChild(placeholder);
      workspace.append(documentView, proposals); root.appendChild(workspace);
      return { root, proposals, comments: [], advice: { comments: [] } };
    }

    function renderStreamingComments(panel) {
      panel.advice.comments = panel.comments;
      currentResumeAnnotationMap = buildResumeAnnotationMap(currentResumeMarkdown, panel.comments);
      panel.proposals.replaceChildren();
      panel.comments.forEach((comment, index) => {
        renderProposalCard(panel.advice, comment, panel.proposals, false, currentResumeAnnotationMap);
        const card = panel.proposals.lastElementChild;
        card.classList.add("is-streaming-preview");
        card.setAttribute("aria-disabled", "true");
        card.querySelectorAll("button").forEach(button => { button.disabled = true; });
        card.style.pointerEvents = "none";
      });
      const pending = document.createElement("article"); pending.className = "comment-card streaming-placeholder";
      pending.textContent = "继续生成其余批注…"; panel.proposals.appendChild(pending);
    }

    function renderCategories() {
      const previousId = activeCategoryId;
      resumeCategorySelect.replaceChildren();
      if (!jdCategories.length) {
        const option = new Option("无", "none");
        option.title = "没有可用的岗位 JD，将仅根据简历生成建议。";
        resumeCategorySelect.add(option);
        resumeCategorySelect.disabled = true;
        activeCategoryId = "none";
        renderCachedAdvice();
        return;
      }
      resumeCategorySelect.disabled = false;
      for (const category of jdCategories) {
        const option = new Option(category.label, category.id);
        option.title = category.summary || category.label;
        resumeCategorySelect.add(option);
      }
      activeCategoryId = jdCategories.some(item => item.id === previousId) ? previousId : jdCategories[0].id;
      resumeCategorySelect.value = activeCategoryId;
      renderCachedAdvice();
    }

    function updateAnalysisModeLabel() {
      const count = resumeSkillSelect.selectedOptions.length;
      analysisModeSummary.textContent = count ? `分析模式 · ${count} 个 Skill` : "分析模式 · 默认策略";
      resumeSkillDefault.hidden = count > 0;
    }

    function renderCachedAdvice() {
      const cached = adviceCache[activeCategoryId];
      if (!cached || cached.category_id !== activeCategoryId || cached.advice?.category_id !== activeCategoryId) {
        renderResumeReadyView();
        return;
      }
      renderAdvice(cached.advice);
    }

    function renderAdvice(advice) {
      resumeEmptyState.hidden = true;
      resumeReadyView.hidden = true;
      adviceOutput.hidden = false;
      adviceOutput.replaceChildren();
      if (!advice) { adviceOutput.appendChild(renderAdviceEmpty("没有生成建议。")); return; }
      if (typeof advice.source_markdown === "string") currentResumeMarkdown = advice.source_markdown;
      const decision = advice.delivery_decision || {};
      const overview = document.createElement("article"); overview.className = "review-summary";
      const pill = document.createElement("span"); pill.className = `decision-pill ${decision.decision === "recommend_apply" ? "recommend" : "revise"}`; pill.textContent = decision.label || "建议修改"; overview.appendChild(pill);
      const copy = document.createElement("div"); copy.className = "review-summary-copy";
      const summaryText = advice.review_summary || cleanSuggestedName(advice.resume_version?.suggested_name || "简历评审");
      const summaryPoints = summaryText.split(/[。；;]+/).map(value => value.trim()).filter(Boolean);
      const summaryLine = advice.resume_version?.reason || decision.reason || advice.resume_version?.positioning || summaryPoints.shift() || "整体建议";
      const title = document.createElement("h3"); title.textContent = summaryLine; copy.appendChild(title);
      if (summaryPoints.length) {
        const points = document.createElement("ul"); points.className = "review-summary-points";
        summaryPoints.forEach(value => { const item = document.createElement("li"); item.textContent = value; points.appendChild(item); });
        copy.appendChild(points);
      }
      overview.appendChild(copy);
      adviceOutput.appendChild(overview);
      const workspace = document.createElement("section"); workspace.className = "resume-review-workspace";
      const documentView = document.createElement("div"); documentView.className = "resume-review-document";
      const documentSection = document.createElement("article"); documentSection.className = "resume-review-section"; documentSection.id = "resume-markdown-document";
      currentResumeAnnotationMap = buildResumeAnnotationMap(currentResumeMarkdown, advice.comments || []);
      const content = renderResumeMarkdown(currentResumeMarkdown, advice.comments || [], currentResumeAnnotationMap); content.classList.add("resume-section-content"); documentSection.appendChild(content);
      documentView.appendChild(documentSection);
      workspace.appendChild(documentView);
      const proposals = document.createElement("div"); proposals.className = "comment-list"; proposals.id = "resumeProposals";
      refreshProposalList(advice, proposals, currentResumeAnnotationMap); workspace.appendChild(proposals); adviceOutput.appendChild(workspace);
      documentView.addEventListener("scroll", () => {
        if (resumeScrollSyncPaused || resumeScrollSyncFrame) return;
        resumeScrollSyncFrame = requestAnimationFrame(() => {
          resumeScrollSyncFrame = 0;
          if (documentView.isConnected && !resumeScrollSyncPaused) syncActiveProposalFromDocument(documentView);
        });
      }, { passive: true });
    }

    function findOccurrences(text, quote) {
      if (!quote) return [];
      const result = []; let from = 0;
      while (from <= text.length - quote.length) { const at = text.indexOf(quote, from); if (at < 0) break; result.push(at); from = at + quote.length; }
      return result;
    }

    function proposalQuote(comment) {
      if (comment.status === "accepted" && comment.applied_text) return comment.applied_text;
      return comment.rewrite?.original || comment.target_quote || "";
    }

    function selectProposal(comment, occurrence = null, source = "proposal", scrollProposalCard = true) {
      activeAnchorId = comment.anchor_id;
      activeCommentId = comment.id;
      const entry = currentResumeAnnotationMap?.entries.get(comment.id);
      const hits = entry?.hits || [];
      if (occurrence !== null && hits[occurrence]) comment.selected_occurrence = occurrence;
      else if (hits.length === 1) comment.selected_occurrence = 0;
      else if (!hits[comment.selected_occurrence]) comment.selected_occurrence = undefined;
      document.querySelectorAll(".proposal-card").forEach(card => card.classList.toggle("is-selected", card.id === `proposal-${comment.id}`));
      document.querySelectorAll(".quote-highlight").forEach(mark => {
        const isSelected = mark.dataset.commentId === comment.id && Number(mark.dataset.occurrence) === comment.selected_occurrence;
        mark.classList.toggle("is-selected", isSelected);
      });
      refreshProposalSelectionControls(comment);
      const proposalList = document.querySelector("#resumeProposals");
      const proposalCard = document.getElementById(`proposal-${comment.id}`);
      if (source === "scroll") {
        // Advancing to a different annotation aligns its heading to the top of the pane.
        if (scrollProposalCard && proposalList && proposalCard) {
          const group = proposalCard.closest("details"); if (group) group.open = true;
          scrollWithin(proposalList, proposalCard.querySelector("h3"), "start");
        }
      } else if (source === "highlight") {
        // A deliberate click on a highlighted quote jumps to the proposal heading.
        if (proposalList && proposalCard) {
          const group = proposalCard.closest("details"); if (group) group.open = true;
          scrollWithin(proposalList, proposalCard.querySelector("h3"), "start");
        }
      } else if (Number.isInteger(comment.selected_occurrence)) {
        // A deliberate click on a proposal jumps back to its selected source quote.
        const documentScroller = document.querySelector(".resume-review-document");
        const mark = document.getElementById(`quote-${comment.id}-${comment.selected_occurrence}`);
        if (documentScroller && mark) {
          resumeScrollSyncPaused = true;
          clearTimeout(resumeScrollSyncTimer);
          if (resumeScrollEndContainer && resumeScrollEndHandler) resumeScrollEndContainer.removeEventListener("scrollend", resumeScrollEndHandler);
          const resumeSync = () => {
            clearTimeout(resumeScrollSyncTimer);
            if (resumeScrollEndContainer && resumeScrollEndHandler) resumeScrollEndContainer.removeEventListener("scrollend", resumeScrollEndHandler);
            resumeScrollEndContainer = null;
            resumeScrollEndHandler = null;
            resumeScrollSyncPaused = false;
            if (documentScroller.isConnected) syncActiveProposalFromDocument(documentScroller);
          };
          resumeScrollEndContainer = documentScroller;
          resumeScrollEndHandler = resumeSync;
          documentScroller.addEventListener("scrollend", resumeScrollEndHandler, { once: true });
          scrollWithin(documentScroller, mark, "start");
          resumeScrollSyncTimer = setTimeout(resumeSync, 900);
        }
      }
    }

    function refreshProposalSelectionControls(comment) {
      const card = document.getElementById(`proposal-${comment.id}`);
      if (!card) return;
      const entry = currentResumeAnnotationMap?.entries.get(comment.id);
      const matches = entry?.hits || [];
      const selected = Number.isInteger(comment.selected_occurrence) ? comment.selected_occurrence : -1;
      card.querySelectorAll(".proposal-location-list button").forEach(button => {
        const isSelected = Number(button.dataset.occurrence) === selected;
        button.classList.toggle("is-selected", isSelected);
        button.setAttribute("aria-pressed", String(isSelected));
      });
      const quote = proposalQuote(comment);
      const isLocated = matches.length > 0;
      const stale = comment.status === "stale" || (comment.status === "pending" && !!quote && !isLocated);
      const noChange = comment.status === "pending" && !!comment.rewrite?.original && comment.rewrite.original === comment.rewrite?.suggested;
      const status = card.querySelector(".proposal-status");
      if (status && comment.status === "pending" && !stale && isLocated) {
        status.textContent = noChange ? "建议文本与原文相同，无需应用。" : (matches.length > 1 && selected < 0 ? "待选择位置" : "待处理");
      }
      const apply = card.querySelector('[data-action="apply-rewrite"]');
      if (apply) {
        apply.disabled = stale || noChange || !isLocated || comment.status !== "pending" || !comment.rewrite?.original || !comment.rewrite?.suggested || (matches.length > 1 && selected < 0);
      }
    }

    function syncActiveProposalFromDocument(documentScroller) {
      const marks = Array.from(documentScroller.querySelectorAll(".quote-highlight"));
      if (!marks.length) return;
      const visibleTop = documentScroller.getBoundingClientRect().top + documentScroller.clientTop;
      const readingLine = visibleTop + Math.min(48, documentScroller.clientHeight * 0.12);
      let currentMark = null;
      let lastMark = null;
      for (const mark of marks) {
        lastMark = mark;
        const rects = Array.from(mark.getClientRects());
        if (rects.some(rect => rect.bottom >= readingLine)) { currentMark = mark; break; }
      }
      currentMark ||= lastMark;
      if (!currentMark) return;
      const comment = currentResumeAnnotationMap?.entries.get(currentMark.dataset.commentId)?.comment;
      if (!comment) return;
      const occurrence = Number(currentMark.dataset.occurrence);
      if (activeCommentId === comment.id && comment.selected_occurrence === occurrence) return;
      const advancesToNextComment = activeCommentId !== comment.id;
      selectProposal(comment, occurrence, "scroll", advancesToNextComment);
    }

    function scrollWithin(container, target, alignment = "nearest") {
      const containerRect = container.getBoundingClientRect();
      const targetRect = target.getBoundingClientRect();
      const visibleTop = containerRect.top + container.clientTop;
      const visibleBottom = visibleTop + container.clientHeight;
      let offset = 0;
      if (alignment === "center") offset = targetRect.top - visibleTop - (container.clientHeight - targetRect.height) / 2;
      else if (alignment === "start") offset = targetRect.top - visibleTop - 14;
      else if (targetRect.top < visibleTop) offset = targetRect.top - visibleTop;
      else if (targetRect.bottom > visibleBottom) offset = targetRect.bottom - visibleBottom;
      if (offset) container.scrollBy({ top: offset, behavior: "smooth" });
    }

    function renderResumeSection(section, content, tools, editing, advice) {
      content.replaceChildren(); tools.replaceChildren();
      const current = section.current_text ?? section.raw_text ?? "";
      if (!editing) {
        const rendered = renderResumeMarkdown(resumeDisplayText(section, current), advice.comments.filter(item => item.anchor_id === section.anchor_id));
        rendered.classList.add("resume-section-content");
        content.appendChild(rendered);
        tools.appendChild(renderSmallButton("编辑段落", () => renderResumeSection(section, content, tools, true, advice), `编辑${section.title}`));
        return;
      }
      const form = document.createElement("div"); form.className = "resume-section-edit";
      const editor = document.createElement("textarea"); editor.value = current; editor.setAttribute("aria-label", `${section.title} 当前简历内容`); form.appendChild(editor);
      const actions = document.createElement("div"); actions.className = "resume-section-edit-actions";
      const save = renderSmallButton("保存修改", () => {
        const updated = editor.value;
        section.current_text = updated;
        currentResumeByAnchor[section.anchor_id] = updated;
        for (const cached of Object.values(adviceCache)) {
          const matching = cached.advice.sections.find(item => item.anchor_id === section.anchor_id);
          if (matching) matching.current_text = updated;
          for (const proposal of cached.advice.comments.filter(item => item.anchor_id === section.anchor_id && item.status === "pending")) {
            if (updated !== (matching?.baseline_text ?? matching?.raw_text ?? "") || (proposal.rewrite?.original && !updated.includes(proposal.rewrite.original))) proposal.status = "stale";
          }
        }
        renderAdvice(advice);
      }, "保存当前简历段落");
      const cancel = renderSmallButton("取消", () => renderResumeSection(section, content, tools, false, advice), "取消本次编辑");
      actions.append(save, cancel); form.appendChild(actions); content.appendChild(form);
      editor.focus();
    }

    function refreshProposalList(advice, list, annotationMap = currentResumeAnnotationMap) {
      list.replaceChildren();
      const all = advice.comments || [];
      const discarded = Number(advice.discarded_comment_count || 0);
      if (!all.length) {
        const message = discarded
          ? `模型返回的 ${discarded} 条建议均无法在当前简历中安全定位，已自动忽略。请重新分析。`
          : "本次分析没有返回修改批注，因此没有对应高亮。请重新分析。";
        appendParagraphWithClass(list, message, "proposal-empty-state");
        return;
      }
      if (discarded) appendParagraphWithClass(list, `已自动忽略 ${discarded} 条无法准确定位原文的建议，其余建议仍可正常使用。`, "proposal-empty-state");
      const active = all.filter(comment => !["rejected", "ignored"].includes(comment.status));
      const ordered = annotationMap?.orderedComments || active;
      const visible = ordered.filter(comment => active.includes(comment));
      visible.slice(0, 5).forEach(comment => renderProposalCard(advice, comment, list, false, annotationMap));
      const overflow = visible.slice(5);
      if (overflow.length) {
        const details = document.createElement("details"); details.className = "proposal-history";
        const summary = document.createElement("summary"); summary.textContent = `其余建议（${overflow.length}）`; details.appendChild(summary);
        overflow.forEach(comment => renderProposalCard(advice, comment, details, false, annotationMap)); list.appendChild(details);
      }
      const processed = all.filter(comment => ["rejected", "ignored"].includes(comment.status));
      if (processed.length) {
        const details = document.createElement("details"); details.className = "proposal-history";
        const summary = document.createElement("summary"); summary.textContent = `已处理（${processed.length}）`; details.appendChild(summary);
        processed.forEach(comment => renderProposalCard(advice, comment, details, true, annotationMap)); list.appendChild(details);
      }
    }

    function renderProposalCard(advice, comment, list, processed = false, annotationMap = currentResumeAnnotationMap) {
      const entry = annotationMap?.entries.get(comment.id);
      const isLocated = !!entry?.hits?.length;
      const card = document.createElement("article"); card.className = "comment-card proposal-card"; card.id = `proposal-${comment.id}`;
      if (comment.status === "stale") card.classList.add("is-stale"); if (comment.status === "accepted") card.classList.add("is-accepted");
      if (comment.id === activeCommentId) card.classList.add("is-selected");
      card.addEventListener("click", event => { if (!event.target.closest("button")) selectProposal(comment); });
      const heading = document.createElement("h3"); heading.textContent = `${!isLocated ? processed ? "已处理 · " : "未定位 · " : ""}${comment.title || "修改建议"}`; card.appendChild(heading);
      const quote = proposalQuote(comment); const matches = entry?.hits || [];
      const stale = comment.status === "stale" || (comment.status === "pending" && !!quote && matches.length === 0);
      const noChange = comment.status === "pending" && !!comment.rewrite?.original && comment.rewrite.original === comment.rewrite?.suggested;
      if (stale && !["accepted", "rejected", "ignored"].includes(comment.status)) comment.status = "stale";
      appendParagraphWithClass(card, `${priorityLabel(comment.priority)} · ${comment.summary || ""}`, "comment-summary");
      if (comment.rewrite?.original || comment.rewrite?.suggested) {
        appendLabel(card, "原文"); const old = document.createElement("pre"); old.textContent = comment.rewrite.original || "未提供可精确替换的原句"; card.appendChild(old);
        appendLabel(card, "建议文本"); const next = document.createElement("pre"); next.textContent = comment.rewrite.suggested || "无改写提案"; card.appendChild(next);
      }
      appendLabel(card, "修改理由"); appendParagraphWithClass(card, comment.reason || comment.summary || "", "comment-detail");
      for (const [label, values] of [["JD 依据", comment.details?.jd_evidence], ["简历事实依据", comment.details?.resume_evidence], ["待补证据", comment.missing_evidence], ["面试追问", comment.interview_questions]]) if (values?.length) { appendLabel(card, label); card.appendChild(renderBulletList(values)); }
      if (comment.details?.risk) { appendLabel(card, "事实风险"); appendParagraphWithClass(card, comment.details.risk, "comment-detail"); }
      const selected = Number.isInteger(comment.selected_occurrence) ? comment.selected_occurrence : -1;
      if (matches.length > 1 && selected < 0) {
        appendParagraphWithClass(card, `原文出现 ${matches.length} 次，请选择要修改的位置。`, "comment-detail");
        const locations = document.createElement("div"); locations.className = "proposal-location-list";
        matches.forEach((hit, matchIndex) => {
          const location = renderSmallButton(`位置 ${matchIndex + 1}：${hit.context}`, () => selectProposal(comment, matchIndex));
          location.dataset.occurrence = String(matchIndex);
          location.setAttribute("aria-pressed", "false");
          locations.appendChild(location);
        }); card.appendChild(locations);
      }
      const labels = { accepted: "已应用", rejected: "已忽略", ignored: "已忽略", stale: "已过期" };
      const status = document.createElement("p"); status.className = "comment-detail proposal-status";
      status.textContent = stale ? "提案已过期或无法定位：对应原文已变化，请重新分析。" : noChange ? "建议文本与原文相同，无需应用。" : (!isLocated && !labels[comment.status] ? "无法定位原文，请重新分析。" : (labels[comment.status] || (matches.length > 1 && selected < 0 ? "待选择位置" : "待处理"))); card.appendChild(status);
      const actions = document.createElement("div"); actions.className = "comment-actions";
      if (comment.status === "accepted") {
        const undo = renderSmallButton("↶", undoResumeEdit, "撤销此条修改"); undo.classList.add("icon-action", "proposal-undo-button"); undo.disabled = resumeUndo.length === 0 || resumeUndo.at(-1)?.comment !== comment; actions.appendChild(undo);
      } else if (processed) {
        actions.appendChild(renderSmallButton("恢复建议", () => { comment.status = "pending"; comment.selected_occurrence = undefined; renderAdvice(advice); }));
      } else {
        const apply = renderSmallButton("应用改写", () => acceptProposal(advice, comment), "先核对原文与建议文本，再应用到当前简历");
        apply.dataset.action = "apply-rewrite";
        apply.disabled = stale || noChange || !isLocated || comment.status !== "pending" || !comment.rewrite?.original || !comment.rewrite?.suggested || (matches.length > 1 && selected < 0);
        const ignore = renderSmallButton("忽略", () => { comment.status = "ignored"; if (activeCommentId === comment.id) activeCommentId = ""; renderAdvice(advice); }); ignore.disabled = comment.status !== "pending";
        actions.append(apply, ignore);
      }
      card.appendChild(actions); list.appendChild(card);
    }

    function acceptProposal(advice, comment) {
      const original = comment.rewrite?.original || "";
      const mappedHits = currentResumeAnnotationMap?.entries.get(comment.id)?.hits || [];
      if (!original || !comment.rewrite?.suggested || !mappedHits.length) { comment.status = "stale"; renderAdvice(advice); return; }
      if (original === comment.rewrite.suggested) { setStatus("建议文本与原文相同，没有可应用的变化。", "无需修改", "is-warning"); return; }
      if (mappedHits.length > 1 && !Number.isInteger(comment.selected_occurrence)) { selectProposal(comment); return; }
      const index = mappedHits.length > 1 ? comment.selected_occurrence : 0;
      const hit = mappedHits[index];
      if (!hit || !Number.isInteger(hit.sourceStart) || !Number.isInteger(hit.sourceEnd)) { comment.status = "stale"; renderAdvice(advice); return; }
      const start = hit.sourceStart;
      const updated = currentResumeMarkdown.slice(0, start) + comment.rewrite.suggested + currentResumeMarkdown.slice(hit.sourceEnd);
      if (updated === currentResumeMarkdown) { setStatus("未产生文本变化，请重新分析该建议。", "未修改", "is-warning"); return; }
      resumeUndo.push({
        original_text: currentResumeMarkdown,
        applied_text: updated,
        comment,
        word_operation_count: wordRewriteOperations.length,
      });
      if (originalResumeDocxBase64) {
        wordRewriteOperations.push({type: "rewrite", original, suggested: comment.rewrite.suggested, occurrence: index});
      }
      currentResumeMarkdown = uploadedResumeText = updated; advice.source_markdown = updated; comment.status = "accepted"; comment.applied_text = comment.rewrite.suggested;
      comment.applied_occurrence = index;
      comment.selected_occurrence = 0;
      for (const cached of Object.values(adviceCache)) {
        cached.advice.source_markdown = updated;
        refreshPendingProposalStates(cached.advice, updated);
      }
      activeCommentId = comment.id; renderAdvice(advice);
      setStatus(`已应用改写：第 ${index + 1} 个匹配位置已更新。`, "已应用", "is-success");
      requestAnimationFrame(() => {
        const documentScroller = document.querySelector(".resume-review-document");
        const appliedMark = document.getElementById(`quote-${comment.id}-${Math.max(0, comment.selected_occurrence)}`);
        if (documentScroller && appliedMark) scrollWithin(documentScroller, appliedMark, "start");
      });
    }

    function undoResumeEdit() {
      const edit = resumeUndo.at(-1); if (!edit) return;
      if (currentResumeMarkdown !== edit.applied_text) { setStatus("接受后的文本已变化，无法安全撤销。请重新分析。", "需确认", "is-warning"); return; }
      resumeUndo.pop();
      if (Number.isInteger(edit.word_operation_count)) wordRewriteOperations.length = edit.word_operation_count;
      currentResumeMarkdown = uploadedResumeText = edit.original_text; edit.comment.status = "pending"; edit.comment.selected_occurrence = undefined; delete edit.comment.applied_text;
      for (const cached of Object.values(adviceCache)) {
        cached.advice.source_markdown = currentResumeMarkdown;
        refreshPendingProposalStates(cached.advice, currentResumeMarkdown, true);
      }
      const cached = adviceCache[activeCategoryId]; if (cached) renderAdvice(cached.advice);
      setStatus("已撤销本次修改，简历已恢复到修改前内容。", "已撤销", "is-success");
    }

    function syncAdviceWithCurrentResume(advice) {
      advice.source_markdown = currentResumeMarkdown;
      refreshPendingProposalStates(advice, currentResumeMarkdown);
    }

    function refreshPendingProposalStates(advice, text, reviveStale = false) {
      const comments = advice.comments || [];
      if (reviveStale) for (const comment of comments.filter(item => item.status === "stale")) comment.status = "pending";
      const positions = buildResumeAnnotationMap(text, comments);
      for (const comment of comments.filter(item => item.status === "pending")) {
        comment.selected_occurrence = undefined;
        const entry = positions.entries.get(comment.id);
        if (!entry?.hits.length) comment.status = "stale";
      }
    }

    function renderResumePaper(annotatedSections, comments, pageIndex) {
      const block = document.createElement("article");
      block.className = "resume-paper";
      if (!annotatedSections.length) {
        appendParagraph(block, "暂无批注页");
        return block;
      }
      const section = annotatedSections[pageIndex] || annotatedSections[0];
      const sectionComments = comments.filter(comment => comment.anchor_id === section.anchor_id);

      const header = document.createElement("div");
      header.className = "resume-page-header";
      const titleBlock = document.createElement("div");
      titleBlock.className = "resume-page-title";
      const heading = document.createElement("h3");
      heading.textContent = sectionDisplayTitle(section);
      titleBlock.appendChild(heading);
      if (section.subtitle) {
        const subtitle = document.createElement("p");
        subtitle.className = "section-subtitle";
        subtitle.textContent = section.subtitle;
        titleBlock.appendChild(subtitle);
      }
      header.appendChild(titleBlock);
      block.appendChild(header);

      const card = document.createElement("section");
      card.className = "resume-doc-section is-active";
      card.appendChild(renderResumeMarkdown(section.raw_text || "", sectionComments));
      block.appendChild(card);
      return block;
    }

    function renderPageNav(advice, annotatedSections, pageIndex) {
      const nav = document.createElement("div");
      nav.className = "annotation-toolbar";
      if (!annotatedSections.length) return nav;
      const prev = renderSmallButton("‹", () => {
        const target = annotatedSections[Math.max(0, pageIndex - 1)];
        activeAnchorId = target.anchor_id;
        activeCommentId = "";
        renderAdvice(advice);
      }, "上一页");
      prev.disabled = pageIndex <= 0;
      nav.appendChild(prev);
      for (const item of pageItems(pageIndex, annotatedSections.length)) {
        if (item === "ellipsis") {
          const ellipsis = document.createElement("span");
          ellipsis.className = "page-ellipsis";
          ellipsis.textContent = "...";
          nav.appendChild(ellipsis);
          continue;
        }
        const pageButton = renderSmallButton(String(item + 1), () => {
          activeAnchorId = annotatedSections[item].anchor_id;
          activeCommentId = "";
          renderAdvice(advice);
        }, `第 ${item + 1} 页`);
        if (item === pageIndex) pageButton.setAttribute("aria-current", "page");
        nav.appendChild(pageButton);
      }
      const next = renderSmallButton("›", () => {
        const target = annotatedSections[Math.min(annotatedSections.length - 1, pageIndex + 1)];
        activeAnchorId = target.anchor_id;
        activeCommentId = "";
        renderAdvice(advice);
      }, "下一页");
      next.disabled = pageIndex >= annotatedSections.length - 1;
      nav.appendChild(next);
      return nav;
    }

    function pageItems(current, total) {
      if (total <= 7) return Array.from({ length: total }, (_item, index) => index);
      const pages = new Set([0, total - 1, current - 1, current, current + 1]);
      if (current <= 2) {
        pages.add(1);
        pages.add(2);
        pages.add(3);
      }
      if (current >= total - 3) {
        pages.add(total - 2);
        pages.add(total - 3);
        pages.add(total - 4);
      }
      const sorted = [...pages].filter(index => index >= 0 && index < total).sort((a, b) => a - b);
      const result = [];
      for (const page of sorted) {
        if (result.length && page - result[result.length - 1] > 1) result.push("ellipsis");
        result.push(page);
      }
      return result;
    }

    function renderCommentPanel(advice, annotatedSections, comments) {
      const block = document.createElement("article");
      block.className = "advice-item comment-panel";
      const activeSection = annotatedSections.find(section => section.anchor_id === activeAnchorId);
      const pageComments = activeSection
        ? comments.filter(comment => comment.anchor_id === activeSection.anchor_id)
        : [];
      const activeIndex = pageComments.findIndex(comment => comment.id === activeCommentId);
      const active = activeIndex >= 0 ? pageComments[activeIndex] : null;
      if (active) {
        const row = document.createElement("div");
        row.className = "comment-title-row";
        const title = document.createElement("h3");
        title.textContent = "批注";
        row.appendChild(title);
        row.appendChild(renderSmallButton("全部", () => {
          activeCommentId = "";
          renderAdvice(advice);
        }, "查看全部批注"));
        block.appendChild(row);
        block.appendChild(renderCommentCard(advice, active));
        return block;
      }

      const title = document.createElement("h3");
      title.textContent = "批注";
      block.appendChild(title);
      if (!pageComments.length) {
        appendParagraph(block, "暂无批注");
        return block;
      }
      const list = document.createElement("div");
      list.className = "comment-list";
      for (const comment of pageComments) {
        const item = document.createElement("div");
        item.className = "comment-card";
        if (comment.status === "done") item.classList.add("is-done");
        if (comment.status === "ignored") item.classList.add("is-ignored");
        item.addEventListener("click", () => {
          activeAnchorId = comment.anchor_id;
          activeCommentId = comment.id;
          renderAdvice(advice);
        });
        item.tabIndex = 0;
        item.setAttribute("role", "button");
        item.setAttribute("aria-label", `查看批注：${comment.title || "批注"}`);
        item.addEventListener("keydown", event => {
          if (event.key !== "Enter" && event.key !== " ") return;
          event.preventDefault();
          item.click();
        });
        const row = document.createElement("div");
        row.className = "comment-title-row";
        const meta = document.createElement("div");
        meta.className = "comment-meta";
        const heading = document.createElement("h3");
        heading.textContent = comment.title || "批注";
        meta.appendChild(heading);
        row.appendChild(meta);
        const badge = document.createElement("span");
        badge.className = `comment-badge ${comment.priority || "should"}`;
        badge.textContent = priorityLabel(comment.priority);
        row.appendChild(badge);
        item.appendChild(row);
        appendParagraphWithClass(item, comment.summary || "", "comment-summary");
        list.appendChild(item);
      }
      block.appendChild(list);
      return block;
    }

    function renderCommentCard(advice, comment) {
      const card = document.createElement("div");
      card.className = "comment-card";
      if (comment.status === "done") card.classList.add("is-done");
      if (comment.status === "ignored") card.classList.add("is-ignored");

      const row = document.createElement("div");
      row.className = "comment-title-row";
      const meta = document.createElement("div");
      meta.className = "comment-meta";
      const heading = document.createElement("h3");
      heading.textContent = comment.title || "批注";
      meta.appendChild(heading);
      row.appendChild(meta);
      const badge = document.createElement("span");
      badge.className = `comment-badge ${comment.priority || "should"}`;
      badge.textContent = priorityLabel(comment.priority);
      row.appendChild(badge);
      card.appendChild(row);

      appendLabel(card, "问题");
      appendParagraphWithClass(card, comment.summary || "", "comment-summary");
      if ((comment.actions || []).length) {
        appendLabel(card, "建议");
        card.appendChild(renderBulletList(comment.actions || []));
      }
      if (comment.rewrite?.suggested) {
        appendLabel(card, "建议改写");
        const rewrite = document.createElement("div");
        rewrite.className = "rewrite-block";
        rewrite.textContent = comment.rewrite.suggested;
        card.appendChild(rewrite);
      }
      if (comment.details?.risk) {
        appendLabel(card, "风险");
        appendParagraphWithClass(card, comment.details.risk, "comment-detail");
      }

      const actions = document.createElement("div");
      actions.className = "comment-actions";
      if (comment.rewrite?.suggested) {
        actions.appendChild(renderSmallButton("复制改写", () => copyText(comment.rewrite.suggested), "复制改写"));
      }
      actions.appendChild(renderSmallButton("✓", () => updateCommentStatus(advice, comment.id, "done"), "解决", "icon-action"));
      actions.appendChild(renderSmallButton("×", () => updateCommentStatus(advice, comment.id, "ignored"), "忽略", "icon-action"));
      card.appendChild(actions);
      return card;
    }

    function renderSmallButton(label, onClick, title = "", className = "") {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      if (title) button.title = title;
      if (className) button.className = className;
      button.addEventListener("click", onClick);
      return button;
    }

    function updateCommentStatus(advice, commentId, status) {
      for (const comment of advice.comments || []) {
        if (comment.id === commentId) comment.status = status;
      }
      if (adviceCache[activeCategoryId]) {
        adviceCache[activeCategoryId].advice = advice;
      }
      renderAdvice(advice);
    }

    function cleanSuggestedName(name) {
      return String(name || "")
        .replace(/^[一-龥]{2,4}\s*[-—|｜]\s*/, "")
        .replace(/^[一-龥]{2,4}\s+/, "")
        .trim() || "方向简历建议";
    }

    function sectionDisplayTitle(section) {
      const title = String(section?.title || "未命名段落");
      if (section?.kind === "basic") return section.subtitle || title;
      if (section?.kind === "internship_project") {
        return title.split(/\s+-\s+/, 2)[1] || title;
      }
      return title;
    }

    function sectionDisplaySubtitle(section) {
      if (section?.kind === "basic") return section.title || "";
      if (section?.kind === "internship_project") return [section.title.split(/\s+-\s+/, 2)[0], section.subtitle].filter(Boolean).join(" · ");
      return section?.subtitle || "";
    }

    function resumeDisplayText(section, text) {
      if (!["internship_project", "project"].includes(section?.kind)) return text;
      const expected = section.kind === "internship_project" ? section.title.split(/\s+-\s+/, 2)[1] : section.title;
      const lines = String(text || "").split("\n");
      const first = lines.findIndex(line => line.trim());
      if (first < 0) return text;
      const match = lines[first].trim().match(/^\*\*(.+?)\*\*$/);
      const found = match?.[1].replace(/^\d+[、.]\s*/, "").trim();
      if (found && found === expected) lines.splice(first, 1);
      return lines.join("\n").trim();
    }

    function isHiddenResumeSection(section) {
      return !section || section.kind === "basic" || section.anchor_id === "basic:info";
    }

    function appendLabel(parent, text) {
      const label = document.createElement("p");
      label.className = "comment-section-label";
      label.textContent = text;
      parent.appendChild(label);
    }

    function renderBulletList(items) {
      const list = document.createElement("ul");
      list.className = "comment-bullets";
      for (const item of items) {
        const li = document.createElement("li");
        li.textContent = item;
        list.appendChild(li);
      }
      return list;
    }

    function parseResumeMarkdownBlocks(text) {
      const blocks = [];
      const source = String(text || "");
      const linePattern = /[^\r\n]+/g;
      let lineMatch;
      while ((lineMatch = linePattern.exec(source))) {
        const rawLine = lineMatch[0];
        const trimmed = rawLine.trim();
        if (!trimmed) continue;
        const leading = rawLine.length - rawLine.trimStart().length;
        const lineStart = lineMatch.index + leading;
        const heading = trimmed.match(/^(#{1,4}\s+)(.+)$/);
        if (heading) blocks.push({ type: "heading", text: heading[2], sourceStart: lineStart + heading[1].length });
        else {
          const bullet = trimmed.match(/^([-*]\s+)(.+)$/);
          const ordered = trimmed.match(/^(\d+[.)]\s+)(.+)$/);
          if (bullet) blocks.push({ type: "ul", text: bullet[2], sourceStart: lineStart + bullet[1].length });
          else if (ordered) blocks.push({ type: "ol", text: ordered[2], sourceStart: lineStart + ordered[1].length });
          else blocks.push({ type: "p", text: trimmed, sourceStart: lineStart });
        }
      }
      return blocks;
    }

    function buildResumeAnnotationMap(text, comments) {
      const blocks = parseResumeMarkdownBlocks(text);
      const allComments = (comments || []).filter(comment => !["ignored", "rejected"].includes(comment.status));
      const sourceOrder = allComments.filter(comment => comment.status !== "stale");
      const entries = new Map(allComments.map((comment, originalIndex) => [comment.id, { comment, originalIndex, hits: [], conflict: false }]));
      for (let blockIndex = 0; blockIndex < blocks.length; blockIndex++) {
        const block = blocks[blockIndex];
        const searchable = markdownSearchText(block.text);
        for (const comment of sourceOrder) {
          const entry = entries.get(comment.id);
          const quote = unescapeMarkdown(proposalQuote(comment) || comment.target_quote || "").trim().replace(/^#{1,4}\s+/, "").replace(/^(?:[-*]|\d+[.)])\s+/, "");
          const searchableQuote = markdownSearchText(quote).text.replace(/^(?:#{1,4}\s+|(?:[-*•]|\d+[、.)])\s+)/, "").trim();
      if (!searchableQuote) continue;
          let from = 0;
          while (from <= searchable.text.length - searchableQuote.length) {
            const visibleStart = searchable.text.indexOf(searchableQuote, from);
            if (visibleStart < 0) break;
            const visibleEnd = visibleStart + searchableQuote.length;
            const start = searchable.offsets[visibleStart];
            const end = searchable.offsets[visibleEnd - 1] + 1;
            const bounds = expandHighlightBounds(block.text, start, end);
            const context = block.text.slice(Math.max(0, start - 24), Math.min(block.text.length, end + 24)).replace(/\s+/g, " ");
            entry.hits.push({
              comment, blockIndex, start: bounds.start, end: bounds.end, visibleStart, context,
              sourceStart: block.sourceStart + start,
              sourceEnd: block.sourceStart + end,
            });
            from = visibleStart + 1;
          }
        }
      }

      const orderedComments = [...allComments].sort((a, b) => {
        const ah = entries.get(a.id)?.hits[0], bh = entries.get(b.id)?.hits[0];
        if (ah && bh) return ah.blockIndex - bh.blockIndex || ah.start - bh.start || entries.get(a.id).originalIndex - entries.get(b.id).originalIndex;
        if (ah) return -1;
        if (bh) return 1;
        return entries.get(a.id).originalIndex - entries.get(b.id).originalIndex;
      });
      for (const comment of orderedComments) {
        const entry = entries.get(comment.id);
        entry.hits.sort((a, b) => a.blockIndex - b.blockIndex || a.start - b.start);
        entry.hits.forEach((hit, occurrence) => { hit.occurrence = occurrence; });
      }
      const hitsByBlock = blocks.map(() => []);
      for (const entry of entries.values()) for (const hit of entry.hits) hitsByBlock[hit.blockIndex].push(hit);
      for (const hits of hitsByBlock) hits.sort((a, b) => a.start - b.start || b.end - a.end);
      return { blocks, entries, orderedComments, hitsByBlock };
    }

    function renderResumeMarkdown(text, comments, annotationMap = null) {
      const container = document.createElement("div");
      container.className = "resume-doc-text";
      const map = annotationMap || buildResumeAnnotationMap(text, comments || []);
      let list = null;
      let listType = "";
      const closeList = () => {
        if (list) {
          container.appendChild(list);
          list = null;
          listType = "";
        }
      };
      for (let blockIndex = 0; blockIndex < map.blocks.length; blockIndex++) {
        const block = map.blocks[blockIndex];
        if (block.type === "heading") {
          closeList();
          const h = document.createElement("h4");
          h.appendChild(renderHighlightedText(block.text, map.hitsByBlock[blockIndex]));
          container.appendChild(h);
          continue;
        }
        if (block.type === "ul") {
          if (!list || listType !== "ul") {
            closeList();
            list = document.createElement("ul");
            listType = "ul";
          }
          const li = document.createElement("li");
          li.appendChild(renderHighlightedText(block.text, map.hitsByBlock[blockIndex]));
          list.appendChild(li);
          continue;
        }
        if (block.type === "ol") {
          if (!list || listType !== "ol") {
            closeList();
            list = document.createElement("ol");
            listType = "ol";
          }
          const li = document.createElement("li");
          li.appendChild(renderHighlightedText(block.text, map.hitsByBlock[blockIndex]));
          list.appendChild(li);
          continue;
        }
        closeList();
        const p = document.createElement("p");
        p.appendChild(renderHighlightedText(block.text, map.hitsByBlock[blockIndex]));
        container.appendChild(p);
      }
      closeList();
      if (!container.childNodes.length) appendParagraph(container, "暂无原文");
      return container;
    }

    function unescapeMarkdown(text) {
      return String(text || "").replace(/\\([\-*_[\]()`])/g, "$1");
    }

    function markdownSearchText(text) {
      const source = String(text || "");
      let visible = "";
      const offsets = [];
      let bold = false;
      let code = false;
      for (let i = 0; i < source.length;) {
        const link = source.slice(i).match(/^\[([^\]]+)\]\(https?:\/\/[^)]+\)/);
        if (link) {
          for (let j = 0; j < link[1].length; j++) { visible += link[1][j]; offsets.push(i + 1 + j); }
          i += link[0].length;
          continue;
        }
        if (source[i] === "\\" && i + 1 < source.length) {
          visible += source[i + 1]; offsets.push(i + 1); i += 2; continue;
        }
        if (source[i] === "`" && (code || source.indexOf("`", i + 1) >= 0)) { code = !code; i++; continue; }
        if (!code && source.startsWith("**", i) && (bold || source.indexOf("**", i + 2) >= 0)) { bold = !bold; i += 2; continue; }
        visible += source[i]; offsets.push(i); i++;
      }
      let normalized = "";
      const normalizedOffsets = [];
      for (let index = 0; index < visible.length; index++) {
        const char = visible[index];
        if (/\s/.test(char)) {
          if (normalized && !normalized.endsWith(" ")) { normalized += " "; normalizedOffsets.push(offsets[index]); }
          continue;
        }
        if (char === ":" || char === "：") {
          while (normalized.endsWith(" ")) { normalized = normalized.slice(0, -1); normalizedOffsets.pop(); }
          normalized += ":"; normalizedOffsets.push(offsets[index]);
          while (index + 1 < visible.length && /\s/.test(visible[index + 1])) index++;
          continue;
        }
        normalized += char; normalizedOffsets.push(offsets[index]);
      }
      if (normalized.endsWith(" ")) { normalized = normalized.slice(0, -1); normalizedOffsets.pop(); }
      return { text: normalized, offsets: normalizedOffsets };
    }

    function renderHighlightedText(text, hits = []) {
      const fragment = document.createDocumentFragment();
      let cursor = 0;
      for (const hit of hits) {
        if (hit.start < cursor) continue;
        appendInlineMarkdown(fragment, text.slice(cursor, hit.start));
      const mark = document.createElement("span");
      mark.className = `quote-highlight${hit.comment.id === activeCommentId && Number(hit.comment.selected_occurrence) === hit.occurrence ? " is-selected" : ""}`;
      mark.id = `quote-${hit.comment.id}-${hit.occurrence}`;
      mark.dataset.commentId = hit.comment.id; mark.dataset.occurrence = String(hit.occurrence);
      mark.tabIndex = 0; mark.setAttribute("role", "button"); mark.setAttribute("aria-label", `定位到批注：${hit.comment.title || "修改建议"}`);
      mark.addEventListener("click", event => { event.stopPropagation(); selectProposal(hit.comment, hit.occurrence, "highlight"); });
        appendInlineMarkdown(mark, text.slice(hit.start, hit.end));
        fragment.appendChild(mark);
        cursor = hit.end;
      }
      appendInlineMarkdown(fragment, text.slice(cursor));
      return fragment;
    }

    function expandHighlightBounds(text, start, end) {
      let expandedStart = start;
      let expandedEnd = end;
      const delimiters = [];
      for (let index = 0; index < text.length - 1; index++) {
        if (text.startsWith("**", index)) { delimiters.push(index); index++; }
      }
      for (let index = 0; index + 1 < delimiters.length; index += 2) {
        const open = delimiters[index];
        const close = delimiters[index + 1];
        const contentStart = open + 2;
        if (expandedStart < close && expandedEnd > contentStart) {
          expandedStart = Math.min(expandedStart, open);
          expandedEnd = Math.max(expandedEnd, close + 2);
        }
      }
      return { start: expandedStart, end: expandedEnd };
    }

    function appendInlineMarkdown(parent, text) {
      let cursor = 0;
      while (cursor < text.length) {
        const tokenPattern = /\*\*|`|\[[^\]]+\]\(https?:\/\/[^)]+\)/g;
        tokenPattern.lastIndex = cursor;
        const token = tokenPattern.exec(text);
        if (!token) {
          parent.appendChild(document.createTextNode(text.slice(cursor)));
          return;
        }
        const start = token.index;
        if (start > cursor) parent.appendChild(document.createTextNode(text.slice(cursor, start)));
        if (token[0] === "**") {
          const end = text.indexOf("**", start + 2);
          if (end < 0) { parent.appendChild(document.createTextNode(text.slice(start))); return; }
          const strong = document.createElement("strong"); strong.textContent = text.slice(start + 2, end); parent.appendChild(strong); cursor = end + 2;
        } else if (token[0] === "`") {
          const end = text.indexOf("`", start + 1);
          if (end < 0) { parent.appendChild(document.createTextNode(text.slice(start))); return; }
          const code = document.createElement("code"); code.textContent = text.slice(start + 1, end); parent.appendChild(code); cursor = end + 1;
        } else {
          const match = token[0].match(/^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/);
          const link = document.createElement("a"); link.textContent = match[1]; link.href = match[2]; link.target = "_blank"; link.rel = "noopener noreferrer"; parent.appendChild(link); cursor = start + token[0].length;
        }
      }
    }

    async function copyText(text) {
      try {
        await navigator.clipboard.writeText(text);
        setStatus("已复制改写", "已复制", "is-success");
      } catch (_error) {
        setStatus("复制失败，请手动选择文本", "失败", "is-error");
      }
    }

    function priorityLabel(priority) {
      if (priority === "must") return "必改";
      if (priority === "optional") return "可选";
      return "建议";
    }

    function renderAdviceEmpty(message) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = message;
      return empty;
    }

    function appendParagraph(parent, text) {
      if (!text) return;
      const p = document.createElement("p");
      p.textContent = text;
      parent.appendChild(p);
    }

    function appendParagraphWithClass(parent, text, className) {
      if (!text) return;
      const p = document.createElement("p");
      p.className = className;
      p.textContent = text;
      parent.appendChild(p);
    }

    function clearLegacyAdviceCache() {
      try {
        for (const key of LEGACY_ADVICE_CACHE_KEYS) {
          localStorage.removeItem(key);
        }
      } catch (_error) {
      }
    }

    /* 本地体检：不依赖模型服务，对当前简历做确定性检查并统计 JD 关键词覆盖。 */
    const localChecksButton = document.querySelector("#localChecksButton");
    const RESUME_CHECK_CATEGORY_LABELS = { contact: "联系方式", basics: "基本信息", dates: "时间段", sections: "段落结构" };
    const RESUME_CHECK_SEVERITY_LABELS = { blocker: "阻断", warning: "警告", tip: "建议" };

    function resumeCheckScoreTone(score) {
      if (score >= 80) return "";
      if (score >= 55) return "is-warning";
      return "is-error";
    }
    function renderCheckSeverityBadge(severity, textOverride) {
      const badge = document.createElement("span");
      badge.className = `severity-badge ${severity}`;
      badge.textContent = textOverride || RESUME_CHECK_SEVERITY_LABELS[severity] || severity;
      return badge;
    }
    function renderCheckChips(container, terms, className, label) {
      const heading = document.createElement("p");
      heading.className = "coverage-group-label";
      heading.textContent = label;
      container.appendChild(heading);
      if (!terms || !terms.length) return;
      const chips = document.createElement("div");
      chips.className = "coverage-chips";
      for (const term of terms) {
        const chip = document.createElement("span");
        chip.className = `coverage-chip ${className}`;
        chip.textContent = term;
        chips.appendChild(chip);
      }
      container.appendChild(chips);
    }
    function renderLocalCheckReport(report, jdCoverage) {
      const root = document.createElement("section");
      root.className = "check-report";
      const scoreCard = document.createElement("div");
      scoreCard.className = "check-score";
      const number = document.createElement("div");
      number.className = `check-score-number ${resumeCheckScoreTone(report.score)}`;
      number.textContent = String(report.score);
      const meta = document.createElement("div");
      meta.className = "check-score-meta";
      const title = document.createElement("strong");
      title.textContent = `本地体检完成：${report.passed_checks}/${report.applicable_checks} 项检查通过`;
      const note = document.createElement("small");
      note.textContent = report.capped_by.length
        ? `总分被「${report.capped_by.join("、")}」问题限制封顶；文风类建议不计入评分。`
        : "评分按维度加权计算；文风类建议只提示、不计入评分。";
      meta.append(title, note);
      scoreCard.append(number, meta);
      root.appendChild(scoreCard);

      const categories = document.createElement("div");
      categories.className = "check-categories";
      for (const entry of report.categories) {
        const card = document.createElement("div");
        card.className = "check-category";
        const head = document.createElement("div");
        head.className = "check-category-head";
        const name = document.createElement("span");
        name.textContent = RESUME_CHECK_CATEGORY_LABELS[entry.category] || entry.category;
        const value = document.createElement("span");
        value.textContent = String(entry.score);
        head.append(name, value);
        const bar = document.createElement("div");
        bar.className = "check-category-bar";
        const fill = document.createElement("i");
        fill.style.width = `${entry.score}%`;
        fill.className = resumeCheckScoreTone(entry.score);
        bar.appendChild(fill);
        const detail = document.createElement("small");
        detail.textContent = `${entry.passed}/${entry.applicable} 项通过 · 权重 ${entry.weight}%`;
        card.append(head, bar, detail);
        categories.appendChild(card);
      }
      root.appendChild(categories);

      if (!report.findings.length) {
        const clean = document.createElement("div");
        clean.className = "check-finding";
        const head = document.createElement("div");
        head.className = "check-finding-head";
        const strong = document.createElement("strong");
        strong.textContent = "没有发现可机检的问题";
        head.append(renderCheckSeverityBadge("pass", "通过"), strong);
        clean.appendChild(head);
        root.appendChild(clean);
      }
      for (const finding of report.findings) {
        const card = document.createElement("div");
        card.className = "check-finding";
        const head = document.createElement("div");
        head.className = "check-finding-head";
        const strong = document.createElement("strong");
        strong.textContent = finding.title;
        head.append(renderCheckSeverityBadge(finding.severity), strong);
        const body = document.createElement("p");
        body.textContent = finding.body;
        card.append(head, body);
        root.appendChild(card);
      }

      if (jdCoverage && jdCoverage.total_terms > 0) {
        const coverage = document.createElement("div");
        coverage.className = "check-coverage";
        const heading = document.createElement("h4");
        heading.textContent = `JD 关键词覆盖（${jdCategories.find(item => item.id === activeCategoryId)?.label || "当前分类"}）`;
        const summary = document.createElement("p");
        summary.textContent = `命中 ${jdCoverage.matched_count}/${jdCoverage.total_terms} 个术语` +
          (jdCoverage.stuffed_terms?.length ? `；以下词出现频率远高于 JD 本身，有堆砌嫌疑：${jdCoverage.stuffed_terms.join("、")}` : "") +
          "。覆盖数与体检分数分开统计，覆盖不代表匹配度。";
        coverage.append(heading, summary);
        renderCheckChips(coverage, jdCoverage.missing_terms, "is-missing", "简历中未出现");
        renderCheckChips(coverage, jdCoverage.matched_terms, "", "简历已覆盖");
        root.appendChild(coverage);
      }
      return root;
    }
    async function runLocalChecks() {
      const text = currentResumeMarkdown || uploadedResumeText;
      if (!text || !text.trim()) { setStatus("请先上传简历文件", "待上传", "is-warning"); return; }
      localChecksButton.disabled = true;
      setStatus("正在本地体检", "检查中", "");
      try {
        const response = await fetch(DashboardApiRoutes.resumeChecks, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ resume_text: text, category_id: activeCategoryId || "" }),
        });
        const result = await readJsonResponse(response, "本地体检失败");
        if (!response.ok || !result.ok) throw new Error(result.error || "本地体检失败");
        adviceOutput.replaceChildren(renderLocalCheckReport(result.report, result.jd_coverage || null));
        adviceOutput.hidden = false;
        resumeReadyView.hidden = true;
        setStatus("本地体检完成，内容未离开本机。", "已完成", "is-success");
      } catch (error) {
        setStatus(error.message || "本地体检失败", "失败", "is-error");
      } finally {
        localChecksButton.disabled = Boolean(generateAdviceButton.disabled);
      }
    }
    localChecksButton.addEventListener("click", runLocalChecks);
    const syncLocalChecksButton = () => { localChecksButton.disabled = generateAdviceButton.disabled; };
    new MutationObserver(syncLocalChecksButton).observe(generateAdviceButton, {attributes: true, attributeFilter: ["disabled"]});
    syncLocalChecksButton();
