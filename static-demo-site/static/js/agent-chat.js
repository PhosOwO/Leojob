(() => {
  const panel = document.getElementById("agentChat");
  const form = document.getElementById("agentChatForm");
  const input = document.getElementById("agentChatInput");
  const log = document.getElementById("agentChatLog");
  const jumpLatest = document.getElementById("agentChatJumpLatest");
  const starters = document.getElementById("agentChatStarters");
  const button = document.getElementById("agentChatSend");
  const stop = document.getElementById("agentChatStop");
  const close = document.getElementById("agentChatClose");
  const saveStatus = document.getElementById("agentChatSaveStatus");
  const charCount = document.getElementById("agentChatCharCount");
  const actionDialog = document.getElementById("agentChatActionDialog");
  const actionTitle = document.getElementById("agentChatActionTitle");
  const actionDescription = document.getElementById("agentChatActionDescription");
  const actionInput = document.getElementById("agentChatActionInput");
  const pendingBadge = document.getElementById("agentChatPendingBadge");
  const newConversation = document.getElementById("agentChatNew");
  const historyList = document.getElementById("agentChatHistoryList");
  const historySidebar = document.getElementById("agentChatSidebar");
  const historyToggle = document.getElementById("agentChatHistoryToggle");
  const conversationTitle = document.getElementById("agentChatConversationTitle");
  const quietReadTools = new Set([
    "applications_search", "jobs_search", "jobs_recommend", "job_detail", "diagnostics_summary",
    "resume_analysis", "sync_status",
  ]);
  const welcomeTemplate = document.getElementById("agentChatWelcomeTemplate");
  const launcher = panel?.querySelector("summary");
  if (!panel || !form || !input || !log || !button || !stop || !saveStatus || !newConversation || !historyList || !historySidebar || !historyToggle || !conversationTitle) return;
  const history = [];
  let sessionWritable = false;
  let activeConversationId = null;
  let conversationLoadToken = 0;
  let conversationBusy = false;
  let activeClarification = null;
  let activeClarificationCancel = null;
  let conversations = [];
  button.disabled = true;
  function newMessageId() {
    try { return globalThis.crypto.randomUUID(); }
    catch { return `m-${Date.now()}-${Math.random().toString(36).slice(2)}`; }
  }
  async function conversationAction(action, conversationId, extra = {}) {
    const response = await fetch("/api/agent/conversations", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...(conversationId ? { conversation_id: conversationId } : {}), ...extra }),
      cache: "no-store",
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(typeof payload.error === "string" ? payload.error : "会话操作未能完成。");
      error.status = response.status;
      throw error;
    }
    return payload;
  }
  let activeController = null;
  let activeAssistant = null;
  let activeDialog = null;

  function setStatus(message = "", kind = "") {
    saveStatus.textContent = message;
  }

  function updateComposerCount() {
    if (!charCount) return;
    const length = input.value.length;
    charCount.textContent = `${length} / ${input.maxLength}`;
    charCount.classList.toggle("is-near-limit", length >= input.maxLength * 0.9 && length < input.maxLength);
    charCount.classList.toggle("is-at-limit", length >= input.maxLength);
  }

  function isNearLogBottom() {
    return log.scrollHeight - log.scrollTop - log.clientHeight < 72;
  }

  function followLatestOrNotify(shouldFollow) {
    if (shouldFollow) {
      log.scrollTop = log.scrollHeight;
      if (jumpLatest) jumpLatest.hidden = true;
    } else if (jumpLatest) {
      jumpLatest.hidden = false;
    }
  }

  jumpLatest?.addEventListener("click", () => {
    log.scrollTo({ top: log.scrollHeight, behavior: "smooth" });
    jumpLatest.hidden = true;
  });
  log.addEventListener("scroll", () => {
    if (isNearLogBottom() && jumpLatest) jumpLatest.hidden = true;
  }, { passive: true });

  function refreshPendingBadge() {
    if (!pendingBadge) return;
    const hasPendingAction = Boolean(log.querySelector(
      ".agent-chat-approval:not(.is-approved):not(.is-rejected):not(.is-expired), .agent-chat-clarification-actions:not(.is-completed)"
    ));
    pendingBadge.hidden = !activeController && !hasPendingAction;
    pendingBadge.textContent = activeController ? "处理中" : "待处理";
  }

  function askAgentAction({ title, message, inputValue, confirmLabel }) {
    if (!actionDialog || !actionTitle || !actionDescription || !actionInput) {
      return Promise.resolve(inputValue === undefined ? window.confirm(message) : window.prompt(message, inputValue));
    }
    actionTitle.textContent = title;
    actionDescription.textContent = message;
    actionInput.hidden = inputValue === undefined;
    actionInput.value = inputValue ?? "";
    const confirmButton = actionDialog.querySelector('button[value="confirm"]');
    if (confirmButton) confirmButton.textContent = confirmLabel || (inputValue === undefined ? "确认" : "保存修改");
    activeDialog = actionDialog;
    actionDialog.showModal();
    if (inputValue !== undefined) actionInput.focus();
    else actionDialog.querySelector('button[value="cancel"]')?.focus();
    return new Promise(resolve => {
      actionDialog.addEventListener("close", () => {
        const confirmed = actionDialog.returnValue === "confirm";
        const result = inputValue === undefined ? confirmed : confirmed ? actionInput.value : null;
        activeDialog = null;
        resolve(result);
      }, { once: true });
    });
  }

  function showWelcome() {
    if (welcomeTemplate && !log.querySelector(".agent-chat-welcome")) log.append(welcomeTemplate.content.cloneNode(true));
  }
  showWelcome();
  function setHistorySidebarOpen(open) {
    historySidebar.hidden = !open;
    historyToggle.setAttribute("aria-expanded", String(open));
    historyToggle.setAttribute("aria-label", open ? "关闭历史会话" : "打开历史会话");
  }
  historyToggle.addEventListener("click", () => setHistorySidebarOpen(historySidebar.hidden));
  function renderHistoryList() {
    historyList.replaceChildren();
    for (const conversation of conversations) {
      if (!conversation.message_count) continue;
      const row = document.createElement("div");
      row.className = "agent-chat-history-row";
      const item = document.createElement("button");
      item.type = "button";
      item.className = "agent-chat-history-item";
      item.textContent = conversation.preview || "聊天记录";
      item.title = conversation.preview || "聊天记录";
      item.disabled = !sessionWritable || Boolean(activeController) || conversationBusy;
      if (conversation.conversation_id === activeConversationId) {
        item.classList.add("is-current");
        item.setAttribute("aria-current", "page");
        const current = document.createElement("span");
        current.className = "agent-chat-history-current";
        current.textContent = "当前";
        item.append(current);
      }
      item.addEventListener("click", async () => {
        if (activeController || conversationBusy || conversation.conversation_id === activeConversationId) return;
        try {
          await loadConversation(conversation.conversation_id);
          input.focus();
        }
        catch {
          setStatus("无法打开这段历史会话；当前对话仍保留。请稍后重试。", "error");
        }
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "agent-chat-history-delete";
      remove.title = "删除这段会话";
      remove.setAttribute("aria-label", `删除会话：${conversation.preview || "聊天记录"}`);
      remove.disabled = !sessionWritable || Boolean(activeController) || conversationBusy;
      remove.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 7h16M9 7V4h6v3m3 0-.9 13H6.9L6 7m4 4v5m4-5v5" /></svg>';
      remove.addEventListener("click", async () => {
        if (activeController || conversationBusy || !(await askAgentAction({
          title: "删除这段对话？",
          message: `将永久删除“${conversation.preview || "聊天记录"}”。此操作无法撤销。`,
          confirmLabel: "删除",
        }))) return;
        const wasCurrent = conversation.conversation_id === activeConversationId;
        remove.disabled = true;
        try {
          await conversationAction("delete", conversation.conversation_id);
          conversations = conversations.filter(item => item.conversation_id !== conversation.conversation_id);
          if (wasCurrent) {
            const created = await conversationAction("create");
            const id = created.conversation?.conversation_id;
            if (!id) throw new Error("new conversation missing");
            await loadConversation(id);
          } else {
            renderHistoryList();
          }
        } catch (error) {
          remove.disabled = false;
          setStatus(error instanceof Error ? error.message : "无法删除这段会话，请稍后重试。", "error");
        }
      });
      row.append(item, remove);
      historyList.append(row);
    }
    newConversation.disabled = !sessionWritable || conversationBusy || Boolean(activeController);
  }
  function rememberCurrentConversation() {
    const firstUserMessage = history.find(message => message.role === "user");
    if (!activeConversationId || !firstUserMessage) return;
    const existing = conversations.find(item => item.conversation_id === activeConversationId);
    const current = {
      ...(existing || {}),
      conversation_id: activeConversationId,
      preview: firstUserMessage.content.slice(0, 120),
      message_count: history.length,
      updated_at: new Date().toISOString(),
    };
    conversations = [current, ...conversations.filter(item => item.conversation_id !== activeConversationId)]
      .sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
    conversationTitle.textContent = firstUserMessage.content.slice(0, 48);
    renderHistoryList();
  }
  async function loadConversation(conversationId = null) {
    const loadToken = ++conversationLoadToken;
    conversationBusy = true;
    renderHistoryList();
    const url = conversationId
      ? `/api/agent/conversations?conversation_id=${encodeURIComponent(conversationId)}`
      : "/api/agent/conversations";
    let data;
    try {
      const response = await fetch(url, { cache: "no-store" });
      if (!response.ok) throw new Error("load failed");
      data = await response.json();
      if (!data?.ok || typeof data.conversation?.conversation_id !== "string" || !Array.isArray(data.messages) ||
          !Array.isArray(data.conversations) || !Array.isArray(data.tasks) || !Array.isArray(data.pending_approvals)) {
        throw new Error("invalid conversation response");
      }
      if (loadToken !== conversationLoadToken) return;
    } catch (error) {
      if (loadToken === conversationLoadToken) {
        conversationBusy = false;
        setStatus("无法加载会话；当前内容仍保留。请稍后重试。", "error");
        renderHistoryList();
      }
      throw error;
    }
    activeConversationId = data.conversation.conversation_id;
    conversations = data.conversations;
    const firstUserMessage = data.messages.find(message => message?.role === "user" && typeof message.content === "string");
    conversationTitle.textContent = firstUserMessage ? firstUserMessage.content.slice(0, 48) : "新聊天";
    history.length = 0;
    log.replaceChildren();
      const messageNodes = new Map();
    for (const message of data.messages) {
      if (!message || !["user", "assistant"].includes(message.role) || typeof message.content !== "string") continue;
      history.push({ message_id: message.message_id, role: message.role, content: message.content });
      const node = addMessage(message.role, message.content);
      node.dataset.messageId = message.message_id;
      node.tabIndex = -1;
      node.setAttribute("aria-label", `${message.role === "user" ? "你的消息" : "Agent 回复"}：${message.content.slice(0, 120)}`);
      messageNodes.set(message.message_id, node);
    }
    renderContextSummary(data.context, messageNodes);
    activeClarification = null;
    activeClarificationCancel = null;
    const waitingTask = [...data.tasks].filter(task => task.state === "awaiting_clarification" &&
      task.pending_question && typeof task.pending_question.question_id === "string")
      .sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")))[0];
    if (waitingTask) {
      activeClarification = { task_id: waitingTask.task_id, question_id: waitingTask.pending_question.question_id };
      addClarificationCancel(waitingTask.task_id);
    }
    for (const approval of data.pending_approvals) addApprovalCard(null, approval);
    for (const task of data.tasks) {
      if (Array.isArray(task.plan)) {
        const targetMessageId = task.pending_question?.assistant_question_message_id || task.delivery_message_id;
        renderPlan(task.task_id, task.plan, messageNodes.get(targetMessageId) || null);
      }
    }
    const latestTask = [...data.tasks].sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")))[0];
    const effectMayHaveOccurred = latestTask?.outcome_unknown === true || latestTask?.partial_effects_possible === true;
    if (latestTask?.state === "interrupted") {
      const notice = latestTask.outcome_unknown
        ? "上次运行中断，操作结果尚未确认。请先检查相关投递记录，再决定是否重新操作。"
        : latestTask.partial_effects_possible
          ? "上次运行中断，部分更改可能已经生效。请先检查相关投递记录，再决定下一步。"
        : "上次只读查询未完成；可以重新提问。系统不会自动重放任务。";
      addMessage("assistant", notice).classList.add("is-error");
    } else if (latestTask?.state === "failed") {
      const notice = latestTask.outcome_unknown
        ? "上次操作结果尚未确认。请先检查相关投递记录，再决定是否重试。"
        : latestTask.partial_effects_possible
          ? "上次操作可能已生效，但最终答复未能完成。请先检查相关投递记录。"
          : latestTask.error_code === "clarification_required"
            ? "没有找到唯一的操作目标。请补充准确的公司或岗位信息，再试一次。"
            : ["approval_rejected", "approval_expired", "approval_unavailable"].includes(latestTask.error_code)
              ? "这次操作没有执行。你可以核对目标后重新发起。"
          : "上次查询未能完成；可以检查问题后重新提问。";
      addMessage("assistant", notice).classList.add("is-error");
    } else if (latestTask?.state === "cancelled") {
      const notice = latestTask.outcome_unknown
        ? "任务已取消，但操作结果尚未确认。请先检查相关投递记录。"
        : latestTask.partial_effects_possible
          ? "任务已停止，部分更改可能已经生效。请先检查相关投递记录。"
          : "上次任务已取消，没有生成最终答复。";
      addMessage("assistant", notice).classList.add(effectMayHaveOccurred ? "is-error" : "is-cancelled");
    } else if (latestTask && ["accepted", "running", "awaiting_confirmation"].includes(latestTask.state)) {
      if (!data.pending_approvals.length) {
        addMessage("assistant", "本机会话中仍有运行任务；刷新页面不会自动恢复或重放，请等待服务端结束后重新提问。").classList.add("is-error");
      }
    }
    if (!history.length) showWelcome();
    starters.hidden = history.length > 0;
    sessionWritable = true;
    button.disabled = false;
    conversationBusy = false;
    const hasPendingApproval = data.pending_approvals.length > 0 || latestTask?.state === "awaiting_confirmation" || Boolean(activeClarification);
    setStatus(hasPendingApproval ? "有待处理的操作确认，请在对话中查看。" : "", hasPendingApproval ? "warning" : "");
    refreshPendingBadge();
    renderHistoryList();
  }
  newConversation.addEventListener("click", async () => {
    if (activeController || conversationBusy) return;
    conversationBusy = true;
    renderHistoryList();
    try {
      const created = await conversationAction("create");
      const id = created.conversation?.conversation_id;
      if (!id) throw new Error("new conversation missing");
      await loadConversation(id);
    } catch {
      conversationBusy = false;
      renderHistoryList();
      setStatus("无法创建新聊天，请稍后重试。", "error");
    }
  });
  const sessionLoad = loadConversation().catch(() => {
    sessionWritable = false;
    setStatus("无法打开聊天，请检查服务后重试。", "error");
  }).finally(() => {
    renderHistoryList();
  });
  updateComposerCount();
  input.addEventListener("input", updateComposerCount);

  function addMessage(role, text) {
    const followLatest = role === "user" || isNearLogBottom();
    if (role === "user") log.querySelector(".agent-chat-welcome")?.remove();
    const item = document.createElement("div");
    item.className = `agent-chat-message is-${role}`;
    item._rawText = text;
    if (role === "assistant") renderMarkdown(item, text);
    else item.textContent = text;
    item.setAttribute("aria-label", role === "user" ? "你的消息" : "Agent 回复");
    log.append(item);
    followLatestOrNotify(followLatest);
    return item;
  }

  function renderContextSummary(context, messageNodes) {
    if (!context || !Array.isArray(context.entries) || !context.entries.length) return;
    const card = document.createElement("section");
    card.className = "agent-context-summary";
    card.setAttribute("aria-labelledby", "agentContextSummaryTitle");
    const heading = document.createElement("h3");
    heading.id = "agentContextSummaryTitle";
    heading.textContent = "本会话摘要";
    card.append(heading);
    const note = document.createElement("p");
    note.textContent = "由较早对话压缩，仅供理解上下文，不代表已核实事实或操作授权。你可以查看来源并修正。";
    card.append(note);
    for (const entry of context.entries) {
      if (!entry || typeof entry.text !== "string" || !Array.isArray(entry.source_message_ids)) continue;
      const row = document.createElement("article");
      row.className = "agent-context-summary-entry";
      const label = document.createElement("small");
      const categories = { goal: "目标", constraint: "约束", decision: "决定", open_question: "待确认", context: "背景" };
      label.textContent = `${entry.origin === "user_corrected" ? "你已修正" : "AI 压缩"} · ${categories[entry.category] || "背景"}`;
      const text = document.createElement("p");
      text.textContent = entry.text;
      row.append(label, text);
      const sources = document.createElement("div");
      sources.className = "agent-context-summary-sources";
      const sourceTitle = document.createElement("span"); sourceTitle.textContent = "来源："; sources.append(sourceTitle);
      for (const id of entry.source_message_ids) {
        const source = messageNodes.get(id);
        if (!source) continue;
        const link = document.createElement("button");
        link.type = "button"; link.textContent = "查看消息";
        link.setAttribute("aria-label", `查看来源消息：${source.getAttribute("aria-label") || source._rawText.slice(0, 80)}`);
        link.addEventListener("click", () => {
          source.scrollIntoView({ behavior: "smooth", block: "center" });
          source.focus({ preventScroll: true });
          source.classList.add("is-source-highlight");
          setTimeout(() => source.classList.remove("is-source-highlight"), 1600);
        });
        sources.append(link);
      }
      row.append(sources);
      const correct = document.createElement("button");
      correct.type = "button"; correct.textContent = "修正这条";
      correct.addEventListener("click", async () => {
        const revised = await askAgentAction({ title: "修正会话摘要", message: "修改后的摘要会用于理解后续对话；原始聊天消息仍会保留。", inputValue: entry.text });
        if (revised === null || !revised.trim()) return;
        if (revised.length > 4_000) {
          setStatus("摘要修正最多 4,000 个字符，请精简后重试。", "error");
          return;
        }
        try {
          await conversationAction("correct_summary_entry", activeConversationId, {
            entry_id: entry.entry_id, expected_revision: context.revision, text: revised.trim(),
          });
          await loadConversation(activeConversationId);
          setStatus("摘要已修正。");
        } catch (error) {
          setStatus(error instanceof Error ? `${error.message} 请重新加载摘要后再试。` : "摘要未能修正；请重新加载后再试。", "error");
        }
      });
      row.append(correct);
      card.append(row);
    }
    const clear = document.createElement("button");
    clear.type = "button"; clear.textContent = "清除摘要";
    clear.addEventListener("click", async () => {
      if (!(await askAgentAction({ title: "清除会话摘要？", message: "原始聊天消息仍会保留，后续对话可能再次生成摘要。", confirmLabel: "清除摘要" }))) return;
      try {
        await conversationAction("clear_summary", activeConversationId, { expected_revision: context.revision });
        await loadConversation(activeConversationId);
        setStatus("会话摘要已清除。");
      } catch (error) {
        setStatus(error instanceof Error ? `${error.message} 请重新加载后再试。` : "摘要未能清除；请重新加载后再试。", "error");
      }
    });
    card.append(clear);
    log.prepend(card);
  }

  function addThinking() {
    const followLatest = isNearLogBottom();
    const item = document.createElement("div");
    item.className = "agent-chat-thinking";
    item.setAttribute("role", "status");
    item.setAttribute("aria-label", "Agent 正在处理中");
    const fox = document.createElement("span");
    fox.className = "agent-chat-thinking-fox"; fox.setAttribute("aria-hidden", "true");
    const avatar = document.createElement("img"); avatar.src = "./static/images/little-fox.png"; avatar.alt = "";
    fox.append(avatar);
    const label = document.createElement("span"); label.textContent = "小狸处理中…";
    item.append(fox, label); item._rawText = "";
    item._toolCalls = new Map(); item._lastSeq = 0; item._runId = null; item._conversationId = null;
    item._syncJobIds = [];
    item._receivedTerminal = false; item._receivedMessage = null; item._invalidProtocol = false; item._sequenceGap = false;
    log.append(item); followLatestOrNotify(followLatest);
    return item;
  }

  function promoteToReply(item) {
    if (item.classList.contains("agent-chat-thinking")) {
      item.className = "agent-chat-message is-assistant";
      item.removeAttribute("role");
      item.setAttribute("aria-label", "Agent 回复");
      item.replaceChildren();
    }
  }

  function appendInline(parent, text) {
    text = text.replace(/\]\\+\(/g, "](");
    const pattern = /\[([^\]]+)\]\(((?:https?:\/\/|jat-apply:\/\/)[^\s)]+)\)|(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g;
    let cursor = 0;
    for (const match of text.matchAll(pattern)) {
      parent.append(document.createTextNode(text.slice(cursor, match.index)));
      if (match[1]) {
        const isTrackedApply = match[2].startsWith("jat-apply://");
        const link = document.createElement("a");
        link.href = isTrackedApply ? "#" : match[2];
        link.textContent = match[1];
        if (isTrackedApply) {
          link.addEventListener("click", event => {
            event.preventDefault();
            try {
              const action = new URL(match[2]);
              const params = action.searchParams;
              if (typeof window.beginTrackedJobApplication === "function") {
                window.beginTrackedJobApplication({
                  jobId: params.get("job_id"), company: params.get("company"),
                  job: params.get("job"), button: link,
                });
              }
            } catch (_) { /* Ignore malformed assistant action links. */ }
          });
        } else {
          link.target = "_blank"; link.rel = "noopener noreferrer";
        }
        parent.append(link);
      } else {
        const token = match[3];
        const tag = token.startsWith("**") ? "strong" : token.startsWith("`") ? "code" : "em";
        const element = document.createElement(tag);
        element.textContent = token.slice(tag === "strong" ? 2 : 1, tag === "strong" ? -2 : -1);
        parent.append(element);
      }
      cursor = match.index + match[0].length;
    }
    parent.append(document.createTextNode(text.slice(cursor)));
  }

  function renderMarkdown(container, markdown) {
    container.replaceChildren();
    const lines = markdown.replace(/\r\n?/g, "\n").split("\n");
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim()) { i++; continue; }
      if (/^\s*```/.test(line)) {
        const language = line.trim().slice(3).trim().split(/\s+/)[0];
        const codeLines = []; i++;
        while (i < lines.length && !/^\s*```/.test(lines[i])) codeLines.push(lines[i++]);
        if (i < lines.length) i++;
        const pre = document.createElement("pre"); const code = document.createElement("code");
        if (/^[\w+-]{1,24}$/.test(language)) code.dataset.language = language;
        code.textContent = codeLines.join("\n"); pre.append(code); container.append(pre); continue;
      }
      if (i + 1 < lines.length && line.includes("|") && /^\s*\|?\s*:?-{3,}/.test(lines[i + 1])) {
        const cells = value => value.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(cell => cell.trim());
        const table = document.createElement("table"); const thead = document.createElement("thead"); const header = document.createElement("tr");
        for (const value of cells(line)) { const th = document.createElement("th"); appendInline(th, value); header.append(th); }
        thead.append(header); table.append(thead); i += 2;
        const tbody = document.createElement("tbody");
        while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
          const row = document.createElement("tr");
          for (const value of cells(lines[i++])) { const td = document.createElement("td"); appendInline(td, value); row.append(td); }
          tbody.append(row);
        }
        table.append(tbody); container.append(table); continue;
      }
      const heading = line.match(/^\s{0,3}(#{1,4})\s+(.+)$/);
      if (heading) {
        const h = document.createElement(`h${heading[1].length + 1}`);
        appendInline(h, heading[2].replace(/\s+#+\s*$/, "")); container.append(h); i++; continue;
      }
      const list = line.match(/^\s*(?:([-*+])\s+|(\d+)[.)]\s+)(.+)$/);
      if (list) {
        const ordered = Boolean(list[2]); const listElement = document.createElement(ordered ? "ol" : "ul");
        while (i < lines.length) {
          const item = lines[i].match(/^\s*(?:([-*+])\s+|(\d+)[.)]\s+)(.+)$/);
          if (!item || Boolean(item[2]) !== ordered) break;
          const li = document.createElement("li"); appendInline(li, item[3]); listElement.append(li); i++;
        }
        container.append(listElement); continue;
      }
      if (/^\s*>\s?/.test(line)) {
        const quote = document.createElement("blockquote");
        while (i < lines.length && /^\s*>/.test(lines[i])) { const p = document.createElement("p"); appendInline(p, lines[i++].replace(/^\s*>\s?/, "")); quote.append(p); }
        container.append(quote); continue;
      }
      const paragraph = [];
      while (i < lines.length && lines[i].trim() && !/^\s*```/.test(lines[i]) && !/^\s{0,3}#{1,4}\s/.test(lines[i]) && !/^\s*(?:[-*+]\s+|\d+[.)]\s+)/.test(lines[i])) paragraph.push(lines[i++].trim());
      const p = document.createElement("p"); appendInline(p, paragraph.join(" ")); container.append(p);
    }
  }

  function addToolStatus(assistant, type, data) {
    const followLatest = isNearLogBottom();
    const allowedTools = new Set([
      "applications_search", "jobs_search", "jobs_recommend", "job_detail", "diagnostics_summary",
      "resume_analysis", "application_tracking_update", "job_mark_update", "jd_import", "archive_company_applications",
      "start_batch_sync", "company_status_query", "sync_status",
    ]);
    if (!allowedTools.has(data.tool_name) || typeof data.tool_call_id !== "string") {
      assistant._invalidProtocol = true;
      return;
    }
    const syncStarter = ["start_batch_sync", "company_status_query"].includes(data.tool_name);
    if (syncStarter && type === "tool.completed") {
      if (typeof data.background_job_id !== "string" || !/^[A-Za-z0-9_-]{1,100}$/.test(data.background_job_id)) {
        assistant._invalidProtocol = true;
        return;
      }
      assistant._syncJobIds.push(data.background_job_id);
    } else if (data.background_job_id !== undefined) {
      assistant._invalidProtocol = true;
      return;
    }
    const previous = assistant._toolCalls.get(data.tool_call_id);
    if (type === "tool.started") {
      if (previous) { assistant._invalidProtocol = true; return; }
      assistant._toolCalls.set(data.tool_call_id, "running");
    } else {
      if (previous !== "running") { assistant._invalidProtocol = true; return; }
      assistant._toolCalls.set(data.tool_call_id, type === "tool.completed" ? "completed" : "failed");
    }
    if (quietReadTools.has(data.tool_name) && type !== "tool.failed") return;
    const status = document.createElement("div");
    status.className = `agent-chat-tool ${type === "tool.started" ? "is-running" : type === "tool.completed" ? "is-completed" : "is-error"}`;
    status.setAttribute("role", "status");
    const isUpdate = data.tool_name === "application_tracking_update";
    const isSyncStart = syncStarter;
    const isSyncStatus = data.tool_name === "sync_status";
    const isJDImport = data.tool_name === "jd_import";
    const isJobMark = data.tool_name === "job_mark_update";
    const isCompanyArchive = data.tool_name === "archive_company_applications";
    status.textContent = type === "tool.started"
      ? isUpdate ? "正在准备更新投递跟踪状态…"
        : isSyncStart ? "正在准备官网同步…"
        : isSyncStatus ? "正在读取同步任务状态…"
        : isJDImport ? "正在准备导入 JD…"
        : isJobMark ? "正在准备更新岗位标记…"
        : isCompanyArchive ? "正在核对公司级归档范围…"
        : "正在查询本机求职信息…"
      : type === "tool.completed"
        ? isUpdate ? "投递跟踪状态已更新。"
          : isSyncStart ? "官网同步任务已启动。"
          : isSyncStatus ? "同步任务状态已读取。"
          : isJDImport ? "JD 已导入。"
          : isJobMark ? "岗位标记已更新。"
          : isCompanyArchive ? "公司投递记录已归档。"
          : "本机求职信息查询完成。"
        : isUpdate ? "投递跟踪状态未更新。"
          : isSyncStart ? "官网同步任务未启动。"
          : isSyncStatus ? "同步任务状态读取失败。"
          : isJDImport ? "JD 未导入。"
          : isJobMark ? "岗位标记未更新。"
          : isCompanyArchive ? "公司投递记录未归档。"
          : "本机求职信息查询失败，未生成成功答复。";
    log.insertBefore(status, assistant.parentNode === log ? assistant : null);
    followLatestOrNotify(followLatest);
  }

  function trackSyncJob(assistant, jobId) {
    const syncStatus = document.createElement("div");
    syncStatus.className = "agent-chat-sync-status";
    const status = document.createElement("div");
    status.className = "agent-chat-tool is-running";
    status.setAttribute("role", "status");
    status.textContent = "官网同步已启动，正在读取进度…";
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "agent-chat-sync-cancel";
    cancel.textContent = "停止同步";
    cancel.setAttribute("aria-label", "请求停止官网同步");
    syncStatus.append(status, cancel);
    assistant.append(syncStatus);
    const conversationId = assistant._conversationId;
    const terminal = new Set(["succeeded", "partial_failure", "failed", "outcome_unknown", "cancelled"]);
    const labels = {
      succeeded: "官网同步完成",
      partial_failure: "官网同步部分完成，部分公司失败",
      failed: "官网同步失败",
      outcome_unknown: "同步结果未知；请先检查投递记录，不会自动重跑",
      cancelled: "官网同步已取消",
    };
    let polls = 0;
    const poll = async () => {
      if (polls++ >= 3600) {
        status.className = "agent-chat-tool is-error";
        status.textContent = "进度查询已暂停；可在对话中查询这个同步任务。";
        return;
      }
      try {
        const response = await fetch(
          `/api/agent/sync-jobs/${encodeURIComponent(jobId)}?conversation_id=${encodeURIComponent(conversationId)}`,
          { cache: "no-store", credentials: "same-origin" },
        );
        if (!response.ok) throw new Error("status unavailable");
        const data = await response.json();
        const job = data?.job;
        if (!data?.ok || !job || !Number.isSafeInteger(job.completed_companies) ||
            !Number.isSafeInteger(job.total_companies) || !Number.isSafeInteger(job.rows_updated) ||
            !Number.isSafeInteger(job.failure_count)) throw new Error("status invalid");
        if (terminal.has(job.state)) {
          status.className = `agent-chat-tool ${job.state === "succeeded" ? "is-completed" : "is-error"}`;
          const label = job.state === "partial_failure" && job.error_code === "cancelled"
            ? "官网同步已停止，已有部分结果更新"
            : labels[job.state];
          status.textContent = `${label}；已处理 ${job.completed_companies}/${job.total_companies} 家公司，更新 ${job.rows_updated} 条，失败 ${job.failure_count} 项。`;
          cancel.hidden = true;
          return;
        }
        if (job.state === "cancel_requested" || job.cancel_requested === true) {
          cancel.disabled = true;
          status.textContent = `正在停止；已发出的官网请求会等待结果，已提交的记录不会撤回（${job.completed_companies}/${job.total_companies} 家）。`;
        } else if (job.stage === "database_write") {
          cancel.disabled = true;
          status.textContent = `官网查询已结束，正在核对本地写入；更新和失败数量将在完成后显示。`;
        } else {
          status.textContent = `官网同步进行中：已处理 ${job.completed_companies}/${job.total_companies} 家公司；本地更新和失败数量将在完成后显示。`;
        }
        window.setTimeout(poll, 1500);
      } catch {
        status.className = "agent-chat-tool is-error";
        status.textContent = "暂时无法读取同步进度；可在对话中查询这个任务。";
      }
    };
    cancel.addEventListener("click", async () => {
      cancel.disabled = true;
      status.textContent = "正在请求停止；已发出的官网请求会等待结果，已提交的记录不会撤回。";
      try {
        const response = await fetch("/api/agent/sync-jobs/cancel", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ job_id: jobId, conversation_id: conversationId }),
        });
        const data = await response.json();
        if (!response.ok || !data?.ok) throw new Error(data?.error || "无法停止同步。");
        if (data.state === "cancel_requested") {
          status.textContent = "正在停止；已发出的官网请求会等待结果，已提交的记录不会撤回。";
        } else if (terminal.has(data.state)) {
          status.textContent = `${labels[data.state]}；正在核对最终结果…`;
        }
        window.setTimeout(poll, 100);
      } catch (error) {
        cancel.disabled = false;
        status.textContent = error.message || "停止请求失败；同步可能仍在运行。";
      }
    });
    window.setTimeout(poll, 500);
  }

  function addApprovalCard(assistant, data) {
    const followLatest = isNearLogBottom();
    if (!data || typeof data.approval_id !== "string" || data.approval_id.length > 80 ||
        typeof data.tool_name !== "string" || !["application_tracking_update", "job_mark_update", "jd_import",
          "start_batch_sync", "company_status_query", "archive_company_applications"].includes(data.tool_name) ||
        typeof data.target !== "string" || data.target.length > 500 ||
        typeof data.change !== "string" || data.change.length > 500 || typeof data.expires_at !== "string") {
      if (assistant) assistant._invalidProtocol = true;
      return;
    }
    const card = document.createElement("section");
    card.className = "agent-chat-approval";
    const announcement = document.createElement("div");
    announcement.setAttribute("role", "alert");
    announcement.setAttribute("aria-live", "assertive");
    announcement.setAttribute("aria-atomic", "true");
    const actionLabels = {
      application_tracking_update: ["确认状态更新？", "确认更新", "正在更新状态…"],
      job_mark_update: ["确认更新岗位标记？", "确认标记", "正在更新岗位标记…"],
      jd_import: ["确认导入 JD？", "确认导入", "正在导入 JD…"],
      start_batch_sync: ["确认启动全部官网同步？", "确认启动", "正在启动官网同步…"],
      company_status_query: ["确认查询该公司官网状态？", "确认查询", "正在查询官网状态…"],
      archive_company_applications: ["确认归档该公司的投递记录？", "确认归档", "正在归档公司投递记录…"],
    }[data.tool_name];
    const title = document.createElement("h4"); title.textContent = actionLabels[0];
    const target = document.createElement("p"); target.textContent = data.target;
    const change = document.createElement("p"); change.textContent = data.change;
    const expires = document.createElement("small");
    const expiration = new Date(data.expires_at);
    expires.textContent = Number.isNaN(expiration.valueOf()) ? "确认将在几分钟后失效。" : `请在 ${expiration.toLocaleTimeString()} 前确认。`;
    const status = document.createElement("span"); status.className = "agent-chat-approval-status"; status.setAttribute("role", "status");
    const actions = document.createElement("div"); actions.className = "agent-chat-approval-actions";
    const confirm = document.createElement("button"); confirm.type = "button"; confirm.textContent = actionLabels[1];
    const reject = document.createElement("button"); reject.type = "button"; reject.textContent = "取消";
    announcement.append(title, target, change, expires);
    actions.append(confirm, reject); card.append(announcement, actions, status); log.append(card);
    refreshPendingBadge();
    const expiresAt = Date.parse(data.expires_at);
    if (Number.isFinite(expiresAt)) {
      const expireCard = () => {
        if (card.classList.contains("is-approved") || card.classList.contains("is-rejected")) return;
        confirm.disabled = true;
        reject.disabled = true;
        card.classList.add("is-expired");
        status.textContent = "确认已过期；请重新发起操作。";
        refreshPendingBadge();
      };
      if (expiresAt <= Date.now()) expireCard();
      else window.setTimeout(expireCard, Math.min(expiresAt - Date.now(), 2_147_000_000));
    }
    async function submit(decision) {
      confirm.disabled = true; reject.disabled = true;
      status.textContent = decision === "approved" ? actionLabels[2] : "已取消；没有执行这项操作。";
      try {
        const response = await fetch("/api/agent/v2/approval", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ approval_id: data.approval_id, decision }), cache: "no-store",
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) {
          status.textContent = result.error || "确认已失效，操作未执行。";
          card.classList.add("is-expired");
          refreshPendingBadge();
          return;
        }
        status.textContent = decision === "approved" ? actionLabels[2] : "已取消；没有执行这项操作。";
        card.classList.add(decision === "approved" ? "is-approved" : "is-rejected");
        refreshPendingBadge();
      } catch {
        status.textContent = "无法确认操作状态；请先检查相关投递记录，再决定是否重试。";
        card.classList.add("is-expired");
        refreshPendingBadge();
      }
    }
    confirm.addEventListener("click", () => void submit("approved"));
    reject.addEventListener("click", () => void submit("rejected"));
    followLatestOrNotify(followLatest);
    return card;
  }

  function addClarificationCancel(taskId) {
    if (typeof taskId !== "string" || !taskId) return;
    const wrap = document.createElement("div");
    wrap.className = "agent-chat-clarification-actions";
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.textContent = "取消等待并结束任务";
    const status = document.createElement("span");
    status.setAttribute("role", "status");
    cancel.addEventListener("click", async () => {
      cancel.disabled = true;
      try {
        const response = await fetch("/api/agent/v2/cancel", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task_id: taskId }), cache: "no-store",
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.error || "无法取消等待任务。");
        status.textContent = "已结束等待，可重新提问。";
        wrap.classList.add("is-completed");
        refreshPendingBadge();
        activeClarification = null;
        activeClarificationCancel = null;
      } catch (error) {
        status.textContent = error.message || "无法取消等待任务。";
        cancel.disabled = false;
      }
    });
    wrap.append(cancel, status);
    log.append(wrap);
    activeClarificationCancel = wrap;
    refreshPendingBadge();
    return wrap;
  }

  function renderPlan(taskId, steps, before = null) {
    const allowed = new Set([
      "search_applications", "summarize_verified_records",
      "recommend_jobs", "read_recommended_job_detail", "summarize_verified_results",
    ]);
    const ids = Array.isArray(steps) ? steps.map(step => step && step.step_id) : [];
    const validTemplate = (ids.length === 2 && ids[0] === "search_applications" && ids[1] === "summarize_verified_records") ||
      (ids.length === 3 && ids[0] === "recommend_jobs" && ids[1] === "read_recommended_job_detail" && ids[2] === "summarize_verified_results");
    if (typeof taskId !== "string" || !Array.isArray(steps) || !validTemplate ||
        steps.some(step => !step || !allowed.has(step.step_id) ||
          !["pending", "running", "completed", "failed", "skipped", "cancelled"].includes(step.state || "pending"))) return null;
    let card = [...log.querySelectorAll(".agent-chat-plan")].find(item => item.dataset.taskId === taskId);
    if (!card) {
      card = document.createElement("section");
      card.className = "agent-chat-plan";
      card.dataset.taskId = taskId;
      const heading = document.createElement("h3"); heading.textContent = "执行计划";
      const list = document.createElement("ol");
      card.append(heading, list);
      log.insertBefore(card, before && before.parentNode === log ? before : null);
    }
    const list = card.querySelector("ol");
    const names = {
      search_applications: "查询投递记录",
      summarize_verified_records: "依据验证结果汇总进度",
      recommend_jobs: "推荐符合条件的岗位",
      read_recommended_job_detail: "读取最匹配岗位的职位详情",
      summarize_verified_results: "依据已验证结果整理答复",
    };
    const states = { pending: "等待中", running: "进行中", completed: "已完成", failed: "失败", skipped: "未执行", cancelled: "已取消" };
    list.replaceChildren(...steps.map(step => {
      const item = document.createElement("li");
      item.textContent = `${names[step.step_id]}：${states[step.state || "pending"]}`;
      item.dataset.stepId = step.step_id;
      item.dataset.stepState = step.state || "pending";
      return item;
    }));
    return card;
  }

  async function decodeV2Frame(frame, assistant) {
    const followLatest = isNearLogBottom();
    const lines = frame.split("\n");
    const sseEvent = lines.find(line => line.startsWith("event:"))?.slice(6).trim();
    const dataLine = lines.find(line => line.startsWith("data:"));
    if (!dataLine) return;
    if (sseEvent !== "agent") { assistant._invalidProtocol = true; return; }
    let data;
    try { data = JSON.parse(dataLine.slice(5).trim()); }
    catch { assistant._invalidProtocol = true; return; }
    if (data.schema_version !== 1 || typeof data.conversation_id !== "string" ||
        typeof data.run_id !== "string" || typeof data.task_id !== "string" ||
        !Number.isSafeInteger(data.seq) || data.seq < 1 ||
        data.event_id !== `${data.run_id}:${data.seq}` || typeof data.type !== "string") {
      assistant._invalidProtocol = true;
      return;
    }
    if (data.conversation_id !== activeConversationId ||
        (assistant._conversationId && assistant._conversationId !== data.conversation_id) ||
        (assistant._runId && assistant._runId !== data.run_id)) {
      assistant._invalidProtocol = true;
      return;
    }
    if (data.seq <= assistant._lastSeq || assistant._receivedTerminal) return;
    if (data.seq !== assistant._lastSeq + 1) assistant._sequenceGap = true;
    assistant._lastSeq = data.seq;
    assistant._conversationId = data.conversation_id;
    assistant._runId = data.run_id;
    if (assistant._taskId && assistant._taskId !== data.task_id) {
      assistant._invalidProtocol = true;
      return;
    }
    assistant._taskId = data.task_id;
    if (assistant._cancelPending) {
      assistant._cancelPending = false;
      void requestCancellation(assistant);
    }
    if (data.type === "run.started") {
      if (data.seq !== 1) assistant._invalidProtocol = true;
    } else if (data.type === "assistant.delta") {
      if (typeof data.text !== "string" || data.text.length > 8_000 || assistant._receivedMessage !== null) {
        assistant._invalidProtocol = true;
        return;
      }
      promoteToReply(assistant);
      assistant._rawText += data.text;
      renderMarkdown(assistant, assistant._rawText);
    } else if (data.type === "approval.requested") {
      if (typeof data.approval_id !== "string" || typeof data.tool_name !== "string" ||
          !["application_tracking_update", "job_mark_update", "jd_import", "start_batch_sync",
            "company_status_query", "archive_company_applications"].includes(data.tool_name) ||
          typeof data.approval_target !== "string" ||
          typeof data.approval_change !== "string" || typeof data.approval_expires_at !== "string") {
        assistant._invalidProtocol = true;
        return;
      }
      addApprovalCard(assistant, {
        approval_id: data.approval_id, tool_name: data.tool_name, target: data.approval_target,
        change: data.approval_change, expires_at: data.approval_expires_at,
      });
    } else if (data.type === "question.required") {
      if (typeof data.question_id !== "string" || typeof data.text !== "string" || !data.text.trim() || data.text.length > 500) {
        assistant._invalidProtocol = true;
        return;
      }
      assistant._clarificationQuestion = data.text;
      activeClarification = { task_id: data.task_id, question_id: data.question_id };
      promoteToReply(assistant);
      assistant.textContent = data.text;
      assistant.classList.add("is-clarification-question");
      addClarificationCancel(data.task_id);
    } else if (data.type === "plan.updated") {
      if (!renderPlan(data.task_id, data.plan_steps?.map(step => ({ ...step, state: "pending" })), assistant)) {
        assistant._invalidProtocol = true;
      }
    } else if (data.type === "task.step") {
      const card = [...log.querySelectorAll(".agent-chat-plan")].find(item => item.dataset.taskId === data.task_id);
      const current = card && [...card.querySelectorAll("li")].map(item => ({
        step_id: item.dataset.stepId,
        state: item.dataset.stepId === data.step_id ? data.step_state : item.dataset.stepState,
      }));
      if (!card || !renderPlan(data.task_id, current)) assistant._invalidProtocol = true;
    } else if (["tool.started", "tool.completed", "tool.failed"].includes(data.type)) {
      addToolStatus(assistant, data.type, data);
    } else if (data.type === "assistant.message") {
      if (typeof data.text !== "string" || !data.text.trim() || data.text.length > 8_000 || assistant._receivedMessage !== null ||
          assistant._rawText !== data.text) {
        assistant._invalidProtocol = true;
        return;
      }
      assistant._receivedMessage = data.text;
    } else if (data.type === "run.completed") {
      assistant._receivedTerminal = true;
      assistant._terminalState = "completed";
      if (assistant._cancelRequestSent) setStatus("任务已在取消生效前完成。", "warning");
      const tools = [...assistant._toolCalls.values()];
      if (!assistant._receivedMessage || assistant._invalidProtocol || assistant._sequenceGap ||
          tools.some(state => state !== "completed")) {
        assistant._invalidProtocol = true;
        promoteToReply(assistant);
        assistant._rawText = "收到不完整或无效的查询结果，无法确认本次答复。请刷新记录后重试。";
        assistant.classList.add("is-error");
      } else {
        promoteToReply(assistant);
        assistant._rawText = assistant._receivedMessage;
      }
      renderMarkdown(assistant, assistant._rawText);
      assistant._syncJobIds.forEach(jobId => trackSyncJob(assistant, jobId));
    } else if (data.type === "run.awaiting_input") {
      if (!assistant._clarificationQuestion || !activeClarification || activeClarification.task_id !== assistant._taskId) {
        assistant._invalidProtocol = true;
        return;
      }
      assistant._receivedTerminal = true;
      if (assistant._sequenceGap || assistant._invalidProtocol) {
        assistant._terminalState = "failed";
        activeClarification = null;
        if (activeClarificationCancel) activeClarificationCancel.remove();
        activeClarificationCancel = null;
        assistant.textContent = "等待状态事件不完整，请刷新会话检查任务后再回答。";
        assistant.classList.add("is-error");
      } else {
        assistant._terminalState = "awaiting_input";
      }
    } else if (data.type === "run.failed") {
      assistant._receivedTerminal = true;
      assistant._terminalState = data.error_code === "cancelled" ? "cancelled" : "failed";
      if (data.error_code === "cancelled") {
        activeClarification = null;
        if (activeClarificationCancel) activeClarificationCancel.remove();
        activeClarificationCancel = null;
      }
      if (data.error_code === "cancelled") setStatus("本机已确认取消当前任务。", "warning");
      const messages = {
        model: "模型服务未能完成请求，请检查配置或稍后重试。",
        network: "连接模型服务时遇到网络问题，请稍后重试。",
        parameter: "请求信息不完整或格式无效，请补充后重试。",
        tool: "本机查询或操作未能完成。",
        privacy: "隐私检查阻止了本次请求或结果。",
        approval: "这次操作没有获得有效确认，因此未执行。",
        result_validation: "结果校验失败，未将结果作为成功交付。",
        cancelled: "本次任务已取消，未生成最终答复。",
        privacy_blocked: "隐私检查阻止了本次请求或结果。",
        result_without_tool_evidence: "没有收到可验证的投递记录查询结果。",
        tool_failed: "本机投递记录查询失败。",
        agent_run_failed: "模型或本机 Agent 执行失败。",
        approval_rejected: "你取消了这次操作，未执行任何修改。",
        approval_expired: "确认已过期，未执行任何修改；请重新发起操作。",
        approval_unavailable: "确认服务暂时不可用，未执行任何修改。",
        clarification_required: "没有找到唯一的操作目标。请补充准确的公司或岗位信息，再试一次。",
        outcome_unknown: "操作结果尚未确认。请先检查相关投递记录，再决定是否重试。",
        partial_effects: "操作可能已生效，但最终答复未能完成。请先检查相关投递记录。",
      };
      promoteToReply(assistant);
      assistant._rawText = messages[data.error_code] || "本次请求未能完成，请检查模型服务后重试。";
      assistant.classList.add(data.error_code === "cancelled" ? "is-cancelled" : "is-error");
      renderMarkdown(assistant, assistant._rawText);
    } else {
      assistant._invalidProtocol = true;
    }
    followLatestOrNotify(followLatest);
  }

  async function requestCancellation(assistant) {
    if (assistant._cancelRequestSent || !assistant._taskId) return;
    assistant._cancelRequestSent = true;
    stop.disabled = true;
    setStatus("已请求取消。若操作已经提交，取消无法撤回更改；正在核对任务结果…", "warning");
    try {
      const response = await fetch("/api/agent/v2/cancel", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_id: assistant._taskId }), cache: "no-store",
      });
      if (response.status === 409) {
        setStatus("任务已结束，正在读取最终状态…");
        return;
      }
      if (!response.ok) throw new Error("cancel rejected");
    } catch {
      setStatus("取消请求未确认，查询可能仍在运行。稍后刷新会话查看状态。", "error");
      activeController?.abort();
    }
  }

  function stopRequest() {
    if (!activeController) return;
    if (activeDialog?.open) activeDialog.close();
    if (!activeAssistant) return;
    if (!activeAssistant._taskId) {
      activeAssistant._cancelPending = true;
      stop.disabled = true;
      setStatus("正在准备取消当前任务…", "warning");
      return;
    }
    void requestCancellation(activeAssistant);
  }
  stop.addEventListener("click", () => stopRequest());
  close?.addEventListener("click", () => {
    if (activeController) setStatus("小狸仍在处理中；关闭窗口不会停止任务。重新打开可查看进度。", "warning");
    panel.open = false;
    launcher?.focus();
  });
  starters?.addEventListener("click", event => {
    const starter = event.target.closest("[data-agent-prompt]");
    if (!starter || activeController) return;
    input.value = starter.dataset.agentPrompt;
    form.requestSubmit();
  });
  launcher?.addEventListener("click", () => setTimeout(() => {
    if (!panel.open) return;
    if (activeController || log.querySelector(".agent-chat-message, .agent-chat-approval, .agent-chat-clarification-actions")) close?.focus();
    else input.focus();
  }, 0));
  input.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    form.requestSubmit();
  });

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || activeController || !sessionWritable) return;
    addMessage("user", message);
    input.value = "";
    updateComposerCount();
    const assistant = addThinking();
    activeAssistant = assistant;
    const userEntry = { message_id: newMessageId(), role: "user", content: message };
    history.push(userEntry);
    if (history.length === 1) conversationTitle.textContent = message.slice(0, 48);
    activeController = new AbortController();
    button.disabled = true; button.setAttribute("aria-label", "正在发送"); stop.disabled = false;
    refreshPendingBadge();
    renderHistoryList();
    let processingFrame = false;
    try {
      const resume = activeClarification;
      activeClarification = null;
      if (resume && activeClarificationCancel) {
        activeClarificationCancel.remove();
        activeClarificationCancel = null;
        refreshPendingBadge();
      }
      const response = await fetch("/api/agent/v2/chat", {
        method: "POST", headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({ conversation_id: activeConversationId, message,
          target_category_id: document.querySelector("#resumeCategorySelect")?.value || "",
          ...(resume ? { resume_task_id: resume.task_id, question_id: resume.question_id } : {}) }), cache: "no-store",
        signal: activeController.signal,
      });
      if (!response.ok) {
        const failure = await response.json().catch(() => ({}));
        promoteToReply(assistant);
        assistant.textContent = failure.error || (resume
          ? "澄清答复未能恢复任务，请刷新会话检查等待状态。"
          : "Agent 请求失败，请检查本机服务与模型配置。");
        assistant.classList.add("is-error");
        return;
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let boundary;
        while ((boundary = buffer.indexOf("\n\n")) >= 0) {
          processingFrame = true;
          await decodeV2Frame(buffer.slice(0, boundary), assistant);
          processingFrame = false;
          buffer = buffer.slice(boundary + 2);
        }
      }
      if (buffer.trim()) {
        processingFrame = true;
        await decodeV2Frame(buffer, assistant);
        processingFrame = false;
      }
      if (!assistant._receivedTerminal && !activeController.signal.aborted) throw new Error("Agent stream ended before a terminal event");
      if (assistant._terminalState === "completed" && !assistant._invalidProtocol) {
        history.push({ message_id: newMessageId(), role: "assistant", content: assistant._rawText });
      } else if (assistant._terminalState === "awaiting_input" && assistant._clarificationQuestion && !assistant._invalidProtocol) {
        history.push({ message_id: newMessageId(), role: "assistant", content: assistant._clarificationQuestion });
      }
    } catch (error) {
      promoteToReply(assistant);
      if (error.name === "AbortError") {
        assistant.textContent += "\n显示连接已断开，服务端任务状态尚未确认；查询可能仍在运行，请刷新会话查看。";
        setStatus("连接已断开，任务状态尚未确认。重新打开会话查看进度。", "warning");
      }
      else {
        const notice = processingFrame
          ? "本地 Agent 回复处理失败，请刷新页面后重试。"
          : "本地 Agent 连接中断，请检查服务后重试。";
        assistant.textContent = assistant.textContent
          ? `${assistant.textContent}\n${notice}`
          : notice;
        assistant.classList.add("is-error");
      }
      if (error.name !== "AbortError") setStatus("用户消息已由本机服务记录；未确认完成的答复不会标记为成功。", "error");
    } finally {
      if (activeDialog?.open) activeDialog.close();
      activeController = null; activeAssistant = null;
      refreshPendingBadge();
      button.disabled = !sessionWritable; button.setAttribute("aria-label", "发送消息"); stop.disabled = true;
      if (!panel.open && saveStatus.textContent === "小狸仍在处理中；关闭窗口不会停止任务。重新打开可查看进度。") {
        setStatus("任务已结束；重新打开可查看答复。");
      }
      if (!saveStatus.textContent) setStatus("");
      rememberCurrentConversation();
      renderHistoryList();
      if (panel.open) input.focus();
    }
  });
})();
