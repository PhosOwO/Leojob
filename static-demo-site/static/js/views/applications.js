    function applicationFeedCategory(progress, syncStatus) {
      const status = String(progress || "");
      const sync = String(syncStatus || "");
      if (/面试/.test(status)) return "interview";
      if (/笔试|测评/.test(status)) return "exam";
      if (/未能解析|认证失败|需手动更新|暂不可查询|不可查询/.test(`${status} ${sync}`)) return "needs-attention";
      return "other";
    }

    function applicationFeedNeedsAttention(progress, syncStatus) {
      return /未能解析|认证失败|需手动更新|暂不可查询|不可查询/.test(`${String(progress || "")} ${String(syncStatus || "")}`);
    }

    function applicationFeedProgressTone(progress) {
      const status = String(progress || "");
      if (/未能解析|认证失败|需手动更新|暂不可查询|不可查询/.test(status)) return "attention";
      if (/拒绝|淘汰|不通过|未录用|流程结束|已结束/.test(status)) return "closed";
      if (/offer|录用|入职|薪资|背调/i.test(status)) return "offer";
      if (/面试/.test(status)) return "interview";
      if (/笔试|测评/.test(status)) return "exam";
      if (/初筛|筛选|简历评估/.test(status)) return "screening";
      return "neutral";
    }

    function applicationFeedIsActive(progress) {
      return !/流程结束|已结束|不通过|淘汰|未录用/.test(String(progress || ""));
    }

    function applicationDate(value) {
      const text = String(value || "").trim();
      if (!text) return null;
      const parsed = new Date(text.includes("T") ? text : text.replace(" ", "T"));
      return Number.isNaN(parsed.getTime()) ? null : parsed;
    }

    function applicationDateLabel(date) {
      if (!date) return "时间未记录";
      const now = new Date();
      const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
      const day = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
      const delta = Math.round((today - day) / 86400000);
      if (delta === 0) return "今天";
      if (delta === 1) return "昨天";
      return `${date.getMonth() + 1} 月 ${date.getDate()} 日`;
    }

    function renderApplicationFeed(table) {
      if (!applicationFeed) return;
      if (applicationFeed.dataset.pointerFocusHandler !== "true") {
        applicationFeed.addEventListener("click", event => {
          if (!event.isTrusted || event.detail === 0) return;
          event.target.closest("button")?.blur();
        });
        applicationFeed.dataset.pointerFocusHandler = "true";
      }
      const headers = table.headers || [];
      const companyIndex = headers.indexOf("公司");
      const roleIndex = headers.indexOf("岗位");
      const progressIndex = headers.indexOf("官网进度");
      const syncIndex = headers.indexOf("同步状态");
      const entries = (table.rows || []).map((values, index) => {
        const sourceIndex = table.rowIndexes?.[index] ?? index;
        const progress = String(values[progressIndex] || "");
        const syncStatus = String(values[syncIndex] || "");
        const lastQuery = table.lastQueries?.[index] || "";
        return {
          company: String(values[companyIndex] || "未命名公司"),
          role: String(values[roleIndex] || "岗位未记录"),
          progress: progress || "暂无官网进度",
          active: applicationFeedIsActive(progress),
          syncStatus,
          needsAttention: applicationFeedNeedsAttention(progress, syncStatus),
          lastQuery,
          date: applicationDate(lastQuery),
          category: applicationFeedCategory(progress, syncStatus),
          sourceIndex,
          siteUrl: table.site_urls?.[sourceIndex] || "",
          companyKey: table.company_keys?.[sourceIndex] || "",
          companyUuid: table.company_uuids?.[sourceIndex] || "",
          queryEnabled: table.query_enabled?.[sourceIndex] === true,
          recordUuid: currentTable.row_uuids?.[sourceIndex] || "",
          appliedAt: table.applied_dates?.[sourceIndex] || "",
          historyCount: table.history_counts?.[sourceIndex] || 1,
        };
      });
      // The server provides rows in stable company-created order. Keep that order
      // here so querying a company cannot move its card ahead of the others.
      renderCompanyFavoriteLists(entries);

      const counts = {all: entries.length, interview: 0, exam: 0, attention: 0, active: 0, closed: 0, stale: 0};
      const now = Date.now();
      for (const entry of entries) {
        if (entry.category === "interview") counts.interview++;
        if (entry.category === "exam") counts.exam++;
        if (entry.needsAttention) counts.attention++;
        if (entry.active) counts.active++;
        else counts.closed++;
        if (entry.date && now - entry.date.getTime() > 7 * 86400000) counts.stale++;
      }
      document.querySelector("#feedAllCount").textContent = counts.all;
      document.querySelector("#feedActiveFilterCount").textContent = counts.active;
      document.querySelector("#feedInterviewCount").textContent = counts.interview;
      document.querySelector("#feedExamCount").textContent = counts.exam;
      document.querySelector("#feedAttentionCount").textContent = counts.attention;
      document.querySelector("#feedActiveCount").textContent = counts.active;
      document.querySelector("#feedOverviewInterviewExamCount").textContent = counts.interview + counts.exam;
      document.querySelector("#feedAsideActiveCount").textContent = counts.active;
      document.querySelector("#feedAsideClosedCount").textContent = counts.closed;
      document.querySelector("#feedAsideSummaryAttentionCount").textContent = counts.attention;
      document.querySelector("#feedAsideAttentionCount").textContent = counts.attention;
      const attentionList = document.querySelector("#feedAttentionList");
      attentionList.replaceChildren();
      const attentionEntries = entries.filter(entry => entry.needsAttention);
      if (attentionEntries.length) {
        for (const entry of attentionEntries) {
          const item = document.createElement("div");
          item.className = "feed-attention-item";
          const icon = document.createElement("span");
          icon.className = "feed-attention-icon";
          icon.setAttribute("aria-hidden", "true");
          icon.textContent = "!";
          const copy = document.createElement("div");
          copy.className = "feed-attention-copy";
          const company = document.createElement("span");
          company.textContent = entry.company;
          const note = document.createElement("small");
          note.textContent = `${entry.syncStatus || entry.progress} · ${applicationDateLabel(entry.date)}`;
          copy.append(company, note);
          item.append(icon, copy);
          attentionList.appendChild(item);
        }
      } else {
        const empty = document.createElement("p");
        empty.className = "feed-attention-empty";
        empty.textContent = "暂时没有需要留意的同步。";
        attentionList.appendChild(empty);
      }

      const term = applicationSearch.value.trim().toLocaleLowerCase();
      const filtered = entries.filter(entry => {
        const searchable = `${entry.company} ${entry.role} ${entry.progress} ${entry.syncStatus}`.toLocaleLowerCase();
        const matchesFilter = activeFeedFilter === "all"
          || (activeFeedFilter === "active" ? entry.active
            : activeFeedFilter === "needs-attention" ? entry.needsAttention
              : entry.category === activeFeedFilter);
        return (!term || searchable.includes(term)) && matchesFilter && (!focusedApplicationCompany || entry.company === focusedApplicationCompany);
      });
      document.querySelector("#applicationFeedCount").textContent = String(filtered.length);
      applicationFeed.replaceChildren();
      for (const [feedPosition, entry] of filtered.entries()) {
        const feedKey = normalize(entry.companyUuid || entry.companyKey || `record:${entry.recordUuid || entry.sourceIndex}`);
        const expanded = false;
        const card = document.createElement("article");
        card.className = `application-feed-item${expanded ? " is-expanded" : ""}`;
        card.dataset.feedKey = feedKey;
        card.dataset.feedPosition = String(feedPosition);
        const time = document.createElement("time");
        time.className = "application-feed-time";
        if (entry.date) {
          time.dateTime = entry.date.toISOString();
          time.textContent = `${applicationDateLabel(entry.date)} ${entry.date.toLocaleTimeString("zh-CN", {hour: "2-digit", minute: "2-digit", hour12: false})}`;
        } else {
          time.textContent = "—";
        }
        const initials = document.createElement("span");
        initials.className = "application-company-mark";
        initials.textContent = Array.from(entry.company.replace(/\s/g, "")).slice(0, 2).join("") || "?";
        const body = document.createElement("div");
        body.className = "application-feed-content";
        const infoRow = document.createElement("div");
        infoRow.className = "application-feed-info-row";
        const company = document.createElement("h4");
        company.textContent = entry.company;
        company.title = entry.company;
        infoRow.appendChild(company);
        const syncStatus = document.createElement("span");
        syncStatus.className = "application-feed-sync-status";
        syncStatus.textContent = entry.syncStatus || "官网状态记录";
        syncStatus.title = entry.syncStatus || "官网当前进度记录";
        if (/可查询/.test(entry.syncStatus)) syncStatus.classList.add("is-ready");
        else if (/手动|认证失败|不可查询|查询失败|暂不可/.test(entry.syncStatus)) syncStatus.classList.add("needs-attention");
        infoRow.append(syncStatus);
        const role = document.createElement("p");
        role.className = "application-feed-role";
        role.textContent = entry.role;
        role.title = entry.role;
        const roleLine = document.createElement("div");
        roleLine.className = "application-feed-role-line";
        roleLine.appendChild(role);
        const progressTag = document.createElement("span");
        progressTag.className = "application-feed-progress-tag";
        progressTag.classList.add(`progress-tone-${applicationFeedProgressTone(entry.progress)}`);
        const progressLabel = document.createElement("span");
        progressLabel.className = "application-feed-progress-label";
        progressLabel.textContent = "进度";
        const progressValue = document.createElement("span");
        progressValue.className = "application-feed-progress-value";
        progressValue.textContent = entry.progress;
        progressValue.title = `官网进度：${entry.progress}`;
        progressTag.append(progressLabel, progressValue);
        roleLine.appendChild(progressTag);
        const info = document.createElement("div");
        info.className = "application-feed-content-main";
        info.append(infoRow, roleLine);
        body.append(info);

        const actionBar = document.createElement("div");
        actionBar.className = "application-feed-actions";
        const rowActions = renderRowActions(
          entry.siteUrl,
          entry.companyKey,
          entry.company,
          entry.syncStatus,
          entry.queryEnabled,
          entry.recordUuid,
          false,
        );
        actionBar.append(time, rowActions);

        const more = document.createElement("div");
        more.className = "application-feed-more";
        if (entry.recordUuid) {
          const moreButton = document.createElement("button");
          moreButton.type = "button";
          moreButton.className = "application-feed-more-button";
          moreButton.textContent = "···";
          moreButton.title = "更多操作";
          moreButton.setAttribute("aria-label", `${entry.company}更多操作`);
          moreButton.setAttribute("aria-expanded", "false");
          const menu = document.createElement("div");
          menu.className = "application-feed-more-menu";
          menu.hidden = true;
          const rename = document.createElement("button");
          rename.type = "button";
          rename.className = "rename-company";
          rename.textContent = "\u91cd\u547d\u540d";
          rename.title = "\u91cd\u547d\u540d\u516c\u53f8\u663e\u793a\u540d\u79f0";
          rename.addEventListener("click", () => {
            menu.hidden = true;
            card.classList.remove("is-menu-open");
            document.querySelector(".progress-main")?.classList.remove("is-feed-menu-open");
            moreButton.setAttribute("aria-expanded", "false");
            renameCompanyLabel(entry.recordUuid, entry.sourceIndex, entry.company, rename);
          });
          const remove = document.createElement("button");
          remove.type = "button";
          remove.className = "delete-record";
          remove.textContent = "删除记录";
          remove.addEventListener("click", () => {
            menu.hidden = true;
            card.classList.remove("is-menu-open");
            document.querySelector(".progress-main")?.classList.remove("is-feed-menu-open");
            moreButton.setAttribute("aria-expanded", "false");
            deleteRecord(entry.recordUuid, remove);
          });
          menu.append(rename, remove);
          moreButton.addEventListener("click", () => {
            const open = menu.hidden;
            document.querySelectorAll(".application-feed-item.is-menu-open").forEach(item => {
              item.classList.remove("is-menu-open");
            });
            const progressMain = document.querySelector(".progress-main");
            progressMain?.classList.toggle("is-feed-menu-open", open);
            menu.hidden = !open;
            card.classList.toggle("is-menu-open", open);
            moreButton.setAttribute("aria-expanded", String(open));
          });
          more.append(moreButton, menu);
        }
        rowActions.append(more);

        const disclosure = document.createElement("button");
        disclosure.type = "button";
        disclosure.className = "application-feed-disclosure";
        disclosure.setAttribute("aria-expanded", String(expanded));
        disclosure.setAttribute("aria-label", `${entry.company} JD 与历史投递`);
        disclosure.setAttribute("aria-controls", `application-details-${entry.sourceIndex}`);
        const disclosureLabel = document.createElement("span");
        disclosureLabel.textContent = "JD 与历史投递";
        const disclosureChevron = document.createElement("span");
        disclosureChevron.className = "application-feed-chevron";
        disclosureChevron.setAttribute("aria-hidden", "true");
        disclosure.append(disclosureLabel, disclosureChevron);

        let details = document.createElement("section");
        details.className = "application-feed-details";
        details.id = `application-details-${entry.sourceIndex}`;
        details.setAttribute("aria-label", `${entry.company}岗位与历史投递`);
        details.dataset.loaded = "false";
        details.hidden = !expanded;
        if (expanded) details = renderApplicationFeedDetails(entry, table);
        disclosure.addEventListener("click", event => {
          const open = details.hidden;
          if (open && details.dataset.loaded !== "true") {
            const populated = renderApplicationFeedDetails(entry, table);
            details.replaceWith(populated);
            details = populated;
          }
          if (open) moveExpandedFeedCardToRowStart(card);
          card.classList.toggle("is-expanded", open);
          disclosure.setAttribute("aria-expanded", String(open));
          animateFeedDisclosure(details, open);
          if (!open) restoreApplicationFeedOrder();
        });
        body.append(info);
        const entryTop = document.createElement("div");
        entryTop.className = "application-feed-entry-top";
        entryTop.append(initials, body, actionBar);
        const cardBody = document.createElement("div");
        cardBody.className = "application-feed-card";
        cardBody.append(entryTop, disclosure, details);
        card.append(cardBody);
        applicationFeed.appendChild(card);
      }
      applicationFeedEmpty.hidden = filtered.length > 0;
    }

    function moveExpandedFeedCardToRowStart(card) {
      const previousCard = card.previousElementSibling;
      if (!previousCard?.classList.contains("application-feed-item")) return;
      const cardRect = card.getBoundingClientRect();
      const previousRect = previousCard.getBoundingClientRect();
      const sharesRow = Math.abs(cardRect.top - previousRect.top) < 2;
      if (sharesRow && cardRect.left > previousRect.left) applicationFeed.insertBefore(card, previousCard);
    }

    function restoreApplicationFeedOrder() {
      const cards = [...applicationFeed.querySelectorAll(".application-feed-item")];
      cards.sort((left, right) => Number(left.dataset.feedPosition) - Number(right.dataset.feedPosition));
      for (const card of cards) applicationFeed.appendChild(card);
    }

    function renderApplicationFeedDetails(entry, table) {
      const details = document.createElement("section");
      details.className = "application-feed-details";
      details.setAttribute("aria-label", `${entry.company}岗位与历史投递`);
      details.id = `application-details-${entry.sourceIndex}`;
      details.dataset.loaded = "true";
      const tabs = document.createElement("div");
      tabs.className = "application-feed-detail-tabs";
      tabs.setAttribute("role", "tablist");
      tabs.setAttribute("aria-label", `${entry.company}岗位详情`);
      const currentTab = document.createElement("button");
      currentTab.type = "button";
      currentTab.className = "application-feed-detail-tab is-active";
      currentTab.setAttribute("role", "tab");
      currentTab.setAttribute("aria-selected", "true");
      currentTab.tabIndex = 0;
      currentTab.setAttribute("aria-controls", `${details.id}-current`);
      currentTab.textContent = "当前岗位";
      const historyTab = document.createElement("button");
      historyTab.type = "button";
      historyTab.className = "application-feed-detail-tab";
      historyTab.setAttribute("role", "tab");
      historyTab.setAttribute("aria-selected", "false");
      historyTab.tabIndex = -1;
      historyTab.setAttribute("aria-controls", `${details.id}-history`);
      historyTab.textContent = "历史岗位";
      tabs.append(currentTab, historyTab);

      const currentView = document.createElement("div");
      currentView.className = "application-feed-detail-view";
      currentView.id = `${details.id}-current`;
      currentView.setAttribute("role", "tabpanel");
      currentView.setAttribute("aria-labelledby", currentTab.id || `${details.id}-current-tab`);
      currentTab.id = `${details.id}-current-tab`;
      currentView.appendChild(renderJdPanel(
        findMatch(table.headers, [entry.company, entry.role], entry.companyKey),
        entry.recordUuid,
        {heading: "岗位资料", unifiedFields: true},
      ));
      const historyView = document.createElement("div");
      historyView.className = "application-feed-detail-view";
      historyView.hidden = true;
      historyView.id = `${details.id}-history`;
      historyView.setAttribute("role", "tabpanel");
      historyView.setAttribute("aria-labelledby", `${details.id}-history-tab`);
      historyTab.id = `${details.id}-history-tab`;
      const historyKey = normalize(entry.companyUuid || entry.companyKey || `record:${entry.recordUuid || entry.sourceIndex}`);
      const matchedHistoryKey = Object.keys(table.histories || {}).find(key => normalize(key) === historyKey);
      const history = matchedHistoryKey ? table.histories[matchedHistoryKey] : [];
      const previousEntries = history
        .filter(item => item.record_uuid !== entry.recordUuid)
        .sort((left, right) => (applicationDate(right.applied_at)?.getTime() || 0) - (applicationDate(left.applied_at)?.getTime() || 0));
      historyTab.textContent = `历史岗位（${previousEntries.length}）`;
      if (previousEntries.length) {
        const list = document.createElement("div");
        list.className = "application-feed-history-list";
        for (const item of previousEntries) {
          const row = document.createElement("article");
          row.className = "application-feed-history-item";
          const date = document.createElement("time");
          date.className = "application-feed-history-date";
          date.textContent = applicationDateLabel(applicationDate(item.applied_at));
          const job = document.createElement("strong");
          job.className = "application-feed-history-role";
          job.textContent = item.job_title || "未命名岗位";
          job.title = job.textContent;
          const progress = document.createElement("span");
          progress.className = "application-feed-history-progress";
          progress.textContent = item.official_progress || "暂无官网进度";
          row.append(date, job, progress);
          const historyMatch = findMatch(table.headers, [item.company, item.job_title], item.company_key || entry.companyKey);
          const jdToggle = document.createElement("button");
          jdToggle.type = "button";
          jdToggle.className = "application-feed-history-jd-toggle";
          jdToggle.textContent = "查看岗位 JD";
          jdToggle.setAttribute("aria-expanded", "false");
          const jd = document.createElement("div");
          jd.className = "application-feed-history-jd";
          jd.id = `history-jd-${item.record_uuid || entry.sourceIndex}`;
          jdToggle.setAttribute("aria-controls", jd.id);
          jd.hidden = true;
          jd.appendChild(renderJdPanel(historyMatch, item.record_uuid, {heading: "岗位资料", unifiedFields: true}));
          jdToggle.addEventListener("click", () => {
            const open = jd.hidden;
            animateFeedDisclosure(jd, open);
            jdToggle.setAttribute("aria-expanded", String(open));
            jdToggle.textContent = open ? "收起岗位 JD" : "查看岗位 JD";
          });
          row.append(jdToggle, jd);
          list.appendChild(row);
        }
        historyView.appendChild(list);
      } else {
        const empty = document.createElement("p");
        empty.className = "application-feed-history-empty";
        empty.textContent = "暂无其他历史投递记录。";
        historyView.appendChild(empty);
      }
      const selectTab = selected => {
        currentTab.classList.toggle("is-active", selected);
        currentTab.setAttribute("aria-selected", String(selected));
        currentTab.tabIndex = selected ? 0 : -1;
        historyTab.classList.toggle("is-active", !selected);
        historyTab.setAttribute("aria-selected", String(!selected));
        historyTab.tabIndex = selected ? -1 : 0;
        currentView.hidden = !selected;
        historyView.hidden = selected;
      };
      currentTab.addEventListener("click", () => selectTab(true));
      historyTab.addEventListener("click", () => selectTab(false));
      tabs.addEventListener("keydown", event => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const tabButtons = [currentTab, historyTab];
        const currentIndex = tabButtons.indexOf(document.activeElement);
        const nextIndex = event.key === "Home" ? 0
          : event.key === "End" ? tabButtons.length - 1
            : (currentIndex + (event.key === "ArrowRight" ? 1 : -1) + tabButtons.length) % tabButtons.length;
        selectTab(nextIndex === 0);
        tabButtons[nextIndex].focus();
      });
      details.append(tabs, currentView, historyView);
      return details;
    }

    function updateProgressViewControls() {
      applicationFeed.hidden = false;
      applicationFeedEmpty.hidden = applicationFeed.children.length > 0;
      progressTableView.hidden = true;
      tablePagination.hidden = true;
    }

    function renderTable(table) {
      table = applyDraftCompanyLabels(table);
      tableHead.replaceChildren();
      tableBody.replaceChildren();
      const statusIndex = (table.headers || []).indexOf("同步状态");
      const availableStatuses = [...new Set((table.rows || []).map(values => String(values[statusIndex] || "不可查询")))]
        .sort((left, right) => left.localeCompare(right, "zh-CN"));
      if (!availableStatuses.includes(activeSyncStatus) && activeSyncStatus) {
        activeSyncStatus = "";
        syncStatusMenuOpen = false;
      }
      table = visibleTable(table);
      renderApplicationFeed(table);
      const totalPages = Math.max(1, Math.ceil(table.rows.length / TABLE_PAGE_SIZE));
      tablePage = Math.min(Math.max(1, tablePage), totalPages);
      const start = (tablePage - 1) * TABLE_PAGE_SIZE;
      const visibleRows = table.rows.slice(start, start + TABLE_PAGE_SIZE);
      renderTablePagination(table.rows.length, totalPages);

      const headerRow = document.createElement("tr");
      for (const header of table.headers) {
        const th = document.createElement("th");
        if (header === "同步状态") {
          th.classList.add("sync-status-th");
          const label = document.createElement("div");
          label.className = "sync-status-header";
          const text = document.createElement("span");
          text.textContent = header;
          const toggle = document.createElement("button");
          toggle.className = "sync-status-filter-toggle";
          if (activeSyncStatus) toggle.classList.add("is-filtered");
          toggle.type = "button";
          toggle.textContent = "▾";
          toggle.title = activeSyncStatus ? `按同步状态筛选：${activeSyncStatus}` : "按同步状态筛选";
          toggle.setAttribute("aria-label", toggle.title);
          toggle.setAttribute("aria-haspopup", "true");
          toggle.setAttribute("aria-expanded", String(syncStatusMenuOpen));
          toggle.addEventListener("click", event => {
            event.stopPropagation();
            syncStatusMenuOpen = !syncStatusMenuOpen;
            renderTable(currentTable);
          });
          const menu = document.createElement("div");
          menu.className = "sync-status-menu";
          menu.setAttribute("role", "menu");
          menu.hidden = !syncStatusMenuOpen;
          const options = [{ label: "全部状态", value: "" }, ...availableStatuses.map(status => ({ label: status, value: status }))];
          for (const option of options) {
            const item = document.createElement("button");
            item.type = "button";
            item.setAttribute("role", "menuitemradio");
            item.setAttribute("aria-checked", String(activeSyncStatus === option.value));
            const check = document.createElement("span");
            check.className = "sync-status-menu-check";
            check.textContent = activeSyncStatus === option.value ? "✓" : "";
            const optionLabel = document.createElement("span");
            optionLabel.textContent = option.label;
            item.append(check, optionLabel);
            item.addEventListener("click", event => {
              event.stopPropagation();
              activeSyncStatus = option.value;
              syncStatusMenuOpen = false;
              tablePage = 1;
              renderTable(currentTable);
            });
            menu.appendChild(item);
          }
          label.append(text, toggle, menu);
          th.appendChild(label);
        } else {
          th.textContent = header;
        }
        th.style.width = `${columnWeight(header, table.headers)}%`;
        headerRow.appendChild(th);
      }
      const actionsHeader = document.createElement("th");
      actionsHeader.textContent = "操作";
      actionsHeader.style.width = `${columnWeight("操作", table.headers)}%`;
      headerRow.appendChild(actionsHeader);
      tableHead.appendChild(headerRow);

      if (!table.rows.length) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.className = "empty";
        cell.colSpan = Math.max(table.headers.length + 1, 1);
        cell.textContent = activeSyncStatus ? "没有符合此同步状态的记录" : "暂无投递行";
        row.appendChild(cell);
        tableBody.appendChild(row);
        tablePagination.dataset.hasPages = "false";
        updateProgressViewControls();
        return;
      }

      visibleRows.forEach((values, pageIndex) => {
        const originalIndex = table.rowIndexes[start + pageIndex];
        const rowKey = rowIdentity(table.headers, values, originalIndex);
        const match = findMatch(table.headers, values, table.company_keys?.[originalIndex] || "");
        const row = document.createElement("tr");
        row.dataset.recordUuid = table.row_uuids?.[originalIndex] || "";
        row.tabIndex = -1;
        if (expandedKey === rowKey) row.classList.add("is-selected");

        values.forEach((value, valueIndex) => {
          const td = document.createElement("td");
          if (table.headers[valueIndex] === "公司") {
            const companyCell = document.createElement("div");
            companyCell.className = "company-cell-wrap";
            companyCell.appendChild(renderCompanyCell(value, originalIndex, table.row_uuids?.[originalIndex] || ""));
            const historyToggle = renderHistoryToggle(
              table.company_uuids?.[originalIndex] || table.company_keys?.[originalIndex] || "", table.history_counts?.[originalIndex] || 1
            );
            if (historyToggle) companyCell.appendChild(historyToggle);
            td.appendChild(companyCell);
          } else if (table.headers[valueIndex] === "岗位") {
            td.appendChild(renderJobCell(value, rowKey, match, table.applied_dates?.[originalIndex] || ""));
          } else if (table.headers[valueIndex] === "同步状态") {
            td.appendChild(renderSiteState(value, table.lastQueries?.[start + pageIndex] || ""));
          } else if (table.headers[valueIndex] === "官网进度") {
            td.appendChild(renderOfficialProgress(value, table.site_urls?.[originalIndex] || ""));
          } else {
            td.textContent = value;
            if (value) td.title = value;
          }
          row.appendChild(td);
        });
        const actionsCell = document.createElement("td");
        actionsCell.appendChild(renderRowActions(
          table.site_urls?.[originalIndex] || "",
          table.company_keys?.[originalIndex] || "",
          valueByHeader(table.headers, values, "公司"),
          valueByHeader(table.headers, values, "同步状态"),
          table.query_enabled?.[originalIndex] === true,
          table.row_uuids?.[originalIndex] || ""
        ));
        row.appendChild(actionsCell);
        tableBody.appendChild(row);

        if (expandedKey === rowKey) {
          tableBody.appendChild(renderJdRow(visibleColumnCount(table) + 1, match, table.row_uuids?.[originalIndex] || ""));
        }

        const historyKey = normalize(table.company_uuids?.[originalIndex] || table.company_keys?.[originalIndex] || `record:${table.row_uuids?.[originalIndex] || originalIndex}`);
        const historyCount = table.history_counts?.[originalIndex] || 1;
        if (expandedHistoryKey === historyKey && historyCount > 1) {
          const historyMapKey = Object.keys(table.histories || {}).find(key => normalize(key) === historyKey);
          const history = historyMapKey ? table.histories[historyMapKey] : [];
          const historyRow = document.createElement("tr");
          const historyCell = document.createElement("td");
          historyCell.className = "application-history-cell";
          historyCell.colSpan = visibleColumnCount(table) + 1;
          const panel = document.createElement("section");
          panel.className = "application-history-panel";
          const heading = document.createElement("p");
          heading.className = "application-history-heading";
          heading.textContent = `共 ${historyCount} 条投递记录`;
          const list = document.createElement("div");
          list.className = "application-history-list";
          history.forEach(item => {
            if (item.record_uuid === table.row_uuids?.[originalIndex]) return;
            const historyItem = document.createElement("div");
            historyItem.className = "application-history-item";
            const historyMatch = findMatch(table.headers, [item.company, item.job_title], item.company_key || "");
            const companySpacer = document.createElement("div");
            companySpacer.className = "application-history-spacer";
            historyItem.appendChild(companySpacer);
            historyItem.appendChild(renderJobCell(item.job_title || "未命名岗位", `history:${item.record_uuid}`, historyMatch, item.applied_at || ""));
            const progress = document.createElement("div");
            progress.className = "application-history-progress";
            progress.appendChild(renderOfficialProgress(item.official_progress, table.site_urls?.[originalIndex] || ""));
            historyItem.appendChild(progress);
            if (expandedKey === `history:${item.record_uuid}`) {
              const jd = document.createElement("div");
              jd.className = "application-history-jd";
              jd.appendChild(renderJdPanel(historyMatch, item.record_uuid));
              historyItem.appendChild(jd);
            }
            list.appendChild(historyItem);
          });
          panel.append(heading, list);
          historyCell.appendChild(panel);
          historyRow.appendChild(historyCell);
          tableBody.appendChild(historyRow);
        }
      });
      updateProgressViewControls();
    }

    function renderHistoryToggle(companyKey, count) {
      if (count < 2) return null;
      const key = normalize(companyKey);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "history-toggle";
      button.textContent = expandedHistoryKey === key ? "收起" : `+${count - 1}`;
      button.setAttribute("aria-expanded", String(expandedHistoryKey === key));
      button.setAttribute("aria-label", expandedHistoryKey === key ? "收起投递历史" : `查看 ${count} 条投递历史`);
      button.addEventListener("click", () => {
        expandedHistoryKey = expandedHistoryKey === key ? "" : key;
        renderTable(currentTable);
      });
      return button;
    }

    const COMPANY_LABEL_DRAFTS_KEY = "jat.dashboard.company-label-drafts.v1";

    function readCompanyLabelDrafts() {
      try {
        const drafts = JSON.parse(localStorage.getItem(COMPANY_LABEL_DRAFTS_KEY) || "{}");
        return drafts && typeof drafts === "object" && !Array.isArray(drafts) ? drafts : {};
      } catch (_error) {
        return {};
      }
    }

    function removeCompanyLabelDraft(recordUuid) {
      if (!recordUuid) return;
      const drafts = readCompanyLabelDrafts();
      if (!Object.hasOwn(drafts, recordUuid)) return;
      delete drafts[recordUuid];
      try { localStorage.setItem(COMPANY_LABEL_DRAFTS_KEY, JSON.stringify(drafts)); } catch (_error) {}
    }

    async function persistCompanyLabelDrafts() {
      if (!currentTable?.row_uuids?.length) return;
      const drafts = readCompanyLabelDrafts();
      const savedCompanies = new Set();
      for (let index = 0; index < currentTable.row_uuids.length; index++) {
        const recordUuid = currentTable.row_uuids[index];
        const label = String(drafts[recordUuid] || "").trim();
        const companyUuid = String(currentTable.company_uuids?.[index] || "");
        if (!label || !companyUuid || savedCompanies.has(companyUuid)) continue;
        const response = await fetch(DashboardApiRoutes.tableCompany, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ row_index: index, record_uuid: recordUuid, company_label: label }),
        });
        const result = await response.json();
        if (!response.ok || !result.ok) throw new Error(result.error || "\u65e0\u6cd5\u4fdd\u5b58\u516c\u53f8\u663e\u793a\u540d\u79f0");
        savedCompanies.add(companyUuid);
        removeCompanyLabelDraft(recordUuid);
        jdMatches = result.jd_matches.matches || [];
        currentTable = applyDraftCompanyLabels(result.table);
      }
      if (savedCompanies.size) {
        renderTable(currentTable);
        renderOpportunities();
      }
    }

    async function renameCompanyLabel(recordUuid, rowIndex, currentLabel, buttonEl) {
      const nextLabel = window.prompt("\u4fee\u6539\u516c\u53f8\u663e\u793a\u540d\u79f0\uff1b\u4f1a\u5e94\u7528\u5230\u8be5\u516c\u53f8\u5173\u8054\u7684\u5168\u90e8\u6295\u9012\u8bb0\u5f55\u3002", currentLabel);
      if (nextLabel === null) return;
      const label = nextLabel.trim();
      if (!label || label === currentLabel) return;
      buttonEl.disabled = true;
      try {
        const response = await fetch(DashboardApiRoutes.tableCompany, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ row_index: rowIndex, record_uuid: recordUuid, company_label: label }),
        });
        const result = await response.json();
        if (!response.ok || !result.ok) throw new Error(result.error || "\u91cd\u547d\u540d\u5931\u8d25");
        jdMatches = result.jd_matches.matches || [];
        currentTable = applyDraftCompanyLabels(result.table);
        renderTable(currentTable);
        renderOpportunities();
        setStatus(`\u5df2\u66f4\u65b0\u516c\u53f8\u663e\u793a\u540d\u79f0\uff1a${label}`, "\u5df2\u4fdd\u5b58", "is-success");
      } catch (error) {
        setStatus(error.message || "\u91cd\u547d\u540d\u5931\u8d25", "\u5931\u8d25", "is-error");
      } finally {
        buttonEl.disabled = false;
      }
    }

    function applyDraftCompanyLabels(table) {
      const drafts = readCompanyLabelDrafts();
      if (!Object.keys(drafts).length) return table;
      const companyIndex = (table.headers || []).indexOf("公司");
      if (companyIndex < 0) return table;
      return {
        ...table,
        rows: (table.rows || []).map((row, index) => {
          const draft = drafts[table.row_uuids?.[index]];
          if (typeof draft !== "string" || !draft.trim()) return row;
          const updated = [...row];
          updated[companyIndex] = draft;
          return updated;
        }),
      };
    }

    function columnWeight(header, headers) {
      const weights = {
        "公司": 1.0,
        "岗位": 2.0,
        "城市": 0.9,
        "投递阶段": 1.1,
        "投递日期": 0.9,
        "官网进度": 0.9,
        "同步状态": 1.6,
        "最近同步时间": 1.4,
        "操作": 1.25,
      };
      const total = [...headers, "操作"]
        .reduce((sum, name) => sum + (weights[name] || 1), 0);
      return ((weights[header] || 1) / Math.max(total, 1)) * 100;
    }

    function renderRowActions(siteUrl, companyKey, companyLabel, syncState, queryEnabled, recordUuid, includeDelete = true) {
      const actions = document.createElement("div");
      actions.className = "row-actions";
      const integrationSiteUrl = siteUrl || companyWebsiteFromLabel(companyLabel);
      const isNotIntegrated = syncState === "未接入";
      const needsBrowserRefresh = syncState === "认证失败" || syncState === "需手动更新" || !queryEnabled;
      if (queryEnabled && recordUuid && !needsBrowserRefresh) {
        const query = document.createElement("button");
        query.type = "button";
        query.textContent = ["暂不可查询", "查询失败", "不可查询"].includes(syncState) ? "重试" : "查状态";
        query.title = ["暂不可查询", "查询失败", "不可查询"].includes(syncState) ? "重新查询官网并更新这条投递记录" : "只查询并更新这条投递记录";
        query.addEventListener("click", () => queryRecordStatus(recordUuid, query));
        actions.appendChild(query);
      }
      if ((isNotIntegrated || integrationSiteUrl) && needsBrowserRefresh) {
        const login = document.createElement("button");
        login.type = "button";
        if (isNotIntegrated) {
          login.className = "integrate-company";
          login.textContent = "接入";
          login.title = "使用本机已保存的捕获自动解析并配置进度查询；当前仅支持首页记录";
        } else {
          login.textContent = "登录并更新";
          login.title = syncState === "需手动更新"
            ? "在 Chrome 中打开个人投递记录页，重新捕获当前官网响应并更新"
            : "在 Chrome 中打开个人投递记录页；登录后浏览时自动重新采集并更新";
        }
        login.addEventListener("click", () => {
          if (isNotIntegrated) integrateSavedCapture(companyKey, companyLabel, login);
          else startLoginCapture(integrationSiteUrl, companyKey, login);
        });
        actions.appendChild(login);
      }
      if (recordUuid && includeDelete) {
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "delete-record";
        remove.textContent = "删除";
        remove.title = "归档该公司的全部投递记录";
        remove.setAttribute("aria-label", "删除投递记录");
        remove.addEventListener("click", () => deleteRecord(recordUuid, remove));
        actions.appendChild(remove);
      }
      return actions;
    }

    function companyWebsiteFromLabel(companyLabel) {
      const host = String(companyLabel || "").trim().toLowerCase();
      if (!host || !/^[a-z0-9.-]+$/.test(host) || !host.includes(".")) return "";
      try {
        const url = new URL(`https://${host}/`);
        return url.hostname === host ? url.href : "";
      } catch {
        return "";
      }
    }

    async function integrateSavedCapture(companyKey, companyLabel, buttonEl) {
      buttonEl.disabled = true;
      buttonEl.textContent = "解析中…";
      setStatus(`正在解析本机已保存的 ${companyLabel || "公司"} 捕获…`, "接入中", "");
      try {
        const response = await fetch(DashboardApiRoutes.tableIntegrate, {
          method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ company_key: companyKey }),
        });
        const result = await response.json();
        if (result.table) {
          jdMatches = result.jd_matches?.matches || [];
          currentTable = result.table;
          renderTable(currentTable);
          renderOpportunities();
        }
        if (!result.ok) {
          setStatus(result.message || result.error || "自动接入未完成。", "接入未完成", "is-warning");
          return;
        }
        const completed = result.status === "enabled";
        setStatus(result.message || (completed ? "接入完成。" : "接入仍在后台处理。"),
          completed ? "已接入" : "接入中", completed ? "is-success" : "is-warning");
      } catch (error) {
        setStatus(error.message || "无法解析本机已保存的捕获。", "接入失败", "is-error");
      } finally {
        if (buttonEl.isConnected) {
          buttonEl.disabled = false;
          buttonEl.textContent = "接入";
        }
      }
    }

    async function deleteRecord(recordUuid, buttonEl) {
      const rowIndex = currentTable?.row_uuids?.indexOf(recordUuid) ?? -1;
      const row = rowIndex >= 0 ? currentTable.rows[rowIndex] : [];
      const company = valueByHeader(currentTable.headers, row, "公司") || "该公司";
      if (!window.confirm(`确定归档${company}的全部投递记录吗？归档后该公司的历史记录也不会继续显示。`)) return;
      buttonEl.disabled = true;
      try {
        const response = await fetch(DashboardApiRoutes.tableDelete, {
          method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ record_uuid: recordUuid }),
        });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "删除失败");
        jdMatches = result.jd_matches?.matches || [];
        currentTable = result.table;
        tablePage = Math.min(tablePage, Math.max(1, Math.ceil(currentTable.rows.length / TABLE_PAGE_SIZE)));
        renderTable(currentTable);
        renderOpportunities();
        setStatus(`${company}的投递记录已全部归档。`, "已归档", "is-success");
      } catch (error) {
        buttonEl.disabled = false;
        setStatus(error.message || "删除失败", "失败", "is-error");
      }
    }

    async function queryRecordStatus(recordUuid, buttonEl) {
      buttonEl.disabled = true;
      buttonEl.textContent = "查询中…";
      try {
        const response = await fetch(DashboardApiRoutes.tableQuery, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ record_uuid: recordUuid }),
        });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "查询失败");
        jdMatches = result.jd_matches.matches || [];
        currentTable = result.table;
        renderTable(currentTable);
        renderOpportunities();
        const updated = Number(result.summary?.rows_updated || 0);
        const queriedIndex = result.table.row_uuids?.indexOf(recordUuid) ?? -1;
        const statusIndex = result.table.headers?.indexOf("同步状态") ?? -1;
        const queryState = queriedIndex >= 0 && statusIndex >= 0
          ? result.table.rows?.[queriedIndex]?.[statusIndex]
          : "";
        const failures = result.summary?.failure_details || [];
        const writeFailures = Number(result.summary?.database_write_failures || 0);
        if (failures.length || writeFailures || result.summary?.result_status === "failed") {
          const firstFailure = failures[0];
          const company = firstFailure?.company || "该公司";
          const reason = firstFailure?.user_reason || "暂时无法查询官网进度";
          const writeNote = writeFailures ? "部分结果未能保存；原有进度已保留。" : "原有进度已保留。";
          const stateNote = queryState ? `卡片状态：${queryState}。` : "";
          setStatus(`${company}：${reason}。${stateNote}${writeNote}`, "查询未完成", "is-error");
          return;
        }
        if (["不可查询", "暂不可查询", "查询失败", "需手动更新", "认证失败"].includes(queryState)) {
          setStatus("当前不可查询，进度保持原值。请查看本地诊断日志确认原因。", "不可查询", "is-error");
          return;
        }
        setStatus(
          updated ? `查询完成，已更新 ${updated} 条记录。` : "查询完成，没有发现可更新的投递记录。",
          updated ? "已更新" : "查询完成",
          "is-success"
        );
      } catch (error) {
        buttonEl.disabled = false;
        buttonEl.textContent = "查状态";
        setStatus(error.message || "查询失败", "失败", "is-error");
      }
    }

    function startLoginCapture(siteUrl, companyKey, buttonEl, intentId = "", companyLabel = "") {
      let parsedUrl;
      try { parsedUrl = new URL(siteUrl); } catch { return; }
      if (parsedUrl.protocol !== "https:") {
        window.open(parsedUrl.href, "_blank", "noopener,noreferrer");
        if (intentId) updateOpportunityIntent(intentId, "需要处理", "投递链接不是安全的 HTTPS 地址，无法启动自动捕获。");
        setApplicationButtonPending(buttonEl, false);
        setStatus("官网已打开；Tracker 自动捕获仅支持 HTTPS，投递后可用插件手动捕获。", "仅打开官网", "is-warning");
        return;
      }
      if (document.documentElement.dataset.jatCaptureExtension !== "connected") {
        window.open(parsedUrl.href, "_blank", "noopener,noreferrer");
        setApplicationButtonPending(buttonEl, false);
        if (intentId) updateOpportunityIntent(intentId, "需要处理", "未检测到 Chrome 扩展；官网已打开，进入个人投递记录页后可用扩展手动捕获。");
        setStatus("已打开官网，但没有检测到 Chrome 扩展。登录并投递后，可从个人投递记录页用扩展手动捕获或重试。", "需要处理", "is-error");
        return;
      }

      const requestId = crypto.randomUUID();
      setApplicationButtonPending(buttonEl, true);
      const timeout = window.setTimeout(() => {
        setApplicationButtonPending(buttonEl, false);
        window.open(parsedUrl.href, "_blank", "noopener,noreferrer");
        if (intentId) updateOpportunityIntent(intentId, "需要处理", "扩展没有响应；确认扩展已启用后重新打开官网。");
        setStatus("扩展没有响应。请确认已启用 Tracker Chrome 扩展后重试。", "需要处理", "is-error");
      }, 8000);
      const onResult = event => {
        if (event.source !== window || event.origin !== window.location.origin) return;
        const result = event.data;
        if (result?.source !== "job-application-tracker-capture-extension"
          || result.type !== "jat:open-site-and-capture-result"
          || result.requestId !== requestId) return;
        window.clearTimeout(timeout);
        window.removeEventListener("message", onResult);
        setApplicationButtonPending(buttonEl, false);
        if (result.ok) {
          if (result.siteIdentityStatus === "conflict") {
            const detail = result.siteIdentityMessage || "官网已打开，但 Tracker 识别到的网址与当前机会不一致；自动写入已暂停。你仍可继续投递，核对后可用扩展手动捕获。";
            updateOpportunityIntent(intentId, "需要处理", detail, result.tabId);
            setStatus(detail, "需要处理", "is-warning");
          } else if (result.captureReady === false) {
            const detail = result.siteIdentityMessage ? `${result.siteIdentityMessage}扩展捕获脚本未启动；可登录后用插件手动捕获。` : "官网已打开，但扩展捕获脚本未启动；可先登录，随后用插件手动捕获。";
            updateOpportunityIntent(intentId, "需要处理", detail, result.tabId);
            setStatus(detail, "需要处理", "is-warning");
          } else {
            const detail = result.siteIdentityMessage ? `${result.siteIdentityMessage}登录投递后进入个人记录页，Tracker 会继续尝试同步。` : "官网已打开并开始后台尝试；登录投递后进入个人记录页，Tracker 会继续同步。";
            updateOpportunityIntent(intentId, "待确认", detail, result.tabId);
            setStatus(detail, "待确认", result.siteIdentityStatus === "recognized" ? "is-success" : "is-warning");
          }
        } else {
          window.open(parsedUrl.href, "_blank", "noopener,noreferrer");
          if (intentId) updateOpportunityIntent(intentId, "需要处理", result.error || "扩展无法启动自动捕获。");
          setStatus(`官网已打开，但自动捕获未启动：${result.error || "请确认扩展已启用"}。投递后可从个人记录页使用扩展手动捕获。`, "仅打开官网", "is-warning");
        }
      };
      window.addEventListener("message", onResult);
      window.postMessage({
        source: "job-application-tracker-dashboard",
        type: "jat:open-site-and-capture",
        requestId,
        siteUrl: parsedUrl.href,
        company: companyKey,
        companyLabel,
        intentId,
      }, window.location.origin);
    }

    window.addEventListener("message", event => {
      if (event.source !== window || event.origin !== window.location.origin) return;
      const result = event.data;
      if (result?.source !== "job-application-tracker-capture-extension"
        || result.type !== "jat:auto-capture-finished") return;
      if (result.uploaded) {
        const proposedState = result.status || (result.ok ? "已记录" : "需要处理");
        updateOpportunityIntent(result.intentId, proposedState, result.message || "官网捕获流程已完成。", result.tabId).then(saved => loadProgressTable().then(() => {
          loadOpportunities();
          const state = saved?.status || proposedState;
          setStatus(saved?.detail || result.message || "官网信息已采集。", state, state === "已记录" ? "is-success" : state === "待确认" ? "" : "is-error");
        })).catch(() => setStatus("官网采集已结束；读取投递表失败，请稍后重试。", "需要处理", "is-error"));
      } else if (!result.ok) {
        updateOpportunityIntent(result.intentId, "需要处理", result.message || "自动采集未完成。", result.tabId);
        setStatus(result.message || "自动采集暂时无法提交，请确认本地助手是否运行。", "提交失败", "is-error");
      } else {
        updateOpportunityIntent(result.intentId, result.status || "待确认", result.message || "正在验证官网记录。", result.tabId);
        setStatus(result.message || "已采集官网信息，正在尝试更新投递进度。", "采集中", "");
      }
    });

    async function updateOpportunityIntent(intentId, state, detail, tabId = null) {
      if (!intentId) return null;
      try {
        const response = await fetch(DashboardApiRoutes.jobCatalogIntentUpdate, {method:"POST", headers:{"content-type":"application/json"}, body:JSON.stringify({intent_id:intentId,status:state,detail,tab_id:tabId})});
        const result = await response.json();
        return result.ok ? result : null;
      } catch { return null; }
    }

    function renderSiteState(value, lastQuery) {
      const wrap = document.createElement("div");
      wrap.className = "site-state";
      const label = document.createElement("span");
      label.className = "site-state-label";
      if (value === "可查询") label.classList.add("is-queryable");
      if (value === "不可查询") label.classList.add("is-failed");
      label.textContent = value || "不可查询";
      wrap.appendChild(label);
      if (lastQuery) {
        const detail = document.createElement("span");
        detail.className = "site-state-detail";
        detail.textContent = `更新于 ${lastQuery}`;
        wrap.appendChild(detail);
      }
      return wrap;
    }

    function renderOfficialProgress(value, siteUrl) {
      if (value !== "官网查看") {
        const text = document.createElement("span");
        text.textContent = value;
        if (value) text.title = value;
        return text;
      }
      const link = document.createElement("a");
      link.textContent = "官网查看";
      try {
        const target = new URL(siteUrl);
        if (target.protocol !== "https:") throw new Error("unsupported protocol");
        link.href = target.href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
      } catch {
        link.removeAttribute("href");
        link.title = "请先使用“登录并更新”打开官网个人投递页";
      }
      return link;
    }

    function renderTablePagination(total, totalPages) {
      const currentPage = Math.min(tablePage, Math.max(totalPages, 1));
      tablePagination.dataset.hasPages = String(total > 0);
      tablePagination.hidden = total === 0;
      tablePageNumbers.replaceChildren();
      for (const item of tablePageItems(currentPage, totalPages)) {
        if (item === "…") {
          const ellipsis = document.createElement("span");
          ellipsis.className = "table-page-ellipsis";
          ellipsis.textContent = item;
          ellipsis.setAttribute("aria-hidden", "true");
          tablePageNumbers.appendChild(ellipsis);
          continue;
        }
        const pageButton = document.createElement("button");
        pageButton.className = "table-page-number";
        pageButton.type = "button";
        pageButton.textContent = String(item);
        pageButton.dataset.page = String(item);
        if (item === currentPage) pageButton.setAttribute("aria-current", "page");
        pageButton.setAttribute("aria-label", `第 ${item} 页`);
        tablePageNumbers.appendChild(pageButton);
      }
      tablePrevPage.disabled = tablePage <= 1;
      tableNextPage.disabled = tablePage >= totalPages;
    }

    function tablePageItems(currentPage, totalPages) {
      if (totalPages <= 7) return Array.from({ length: totalPages }, (_, index) => index + 1);
      const pages = new Set([1, totalPages, currentPage, currentPage - 1, currentPage + 1]);
      const result = [];
      let previous = 0;
      for (const page of [...pages].filter(page => page >= 1 && page <= totalPages).sort((a, b) => a - b)) {
        if (previous && page - previous > 1) result.push("…");
        result.push(page);
        previous = page;
      }
      return result;
    }

    function renderCompanyCell(value, rowIndex, recordUuid) {
      const input = document.createElement("input");
      input.className = "company-input";
      input.type = "text";
      input.value = value;
      input.title = "点击修改公司显示名称";
      input.setAttribute("aria-label", "公司");
      input.addEventListener("keydown", event => {
        if (event.key === "Enter") {
          event.preventDefault();
          input.blur();
        }
        if (event.key === "Escape") {
          input.value = value;
          input.blur();
        }
      });
      input.addEventListener("blur", () => {
        const next = input.value.trim();
        if (!next || next === value) {
          input.value = value;
          return;
        }
        updateCompanyLabel(rowIndex, recordUuid, next, input);
      });
      return input;
    }

    async function updateCompanyLabel(rowIndex, recordUuid, companyLabel, input) {
      input.disabled = true;
      try {
        const response = await fetch(DashboardApiRoutes.tableCompany, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ row_index: rowIndex, record_uuid: recordUuid, company_label: companyLabel }),
        });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "保存失败");
        jdMatches = result.jd_matches.matches || [];
        currentTable = result.table;
        renderTable(currentTable);
        renderOpportunities();
        setStatus("已保存", "已保存", "is-success");
      } catch (error) {
        input.disabled = false;
        setStatus(error.message, "失败", "is-error");
      }
    }

    function renderJobCell(value, rowKey, match, appliedAt = "") {
      const wrap = document.createElement("div");
      wrap.className = "job-cell";
      const title = document.createElement("span");
      title.className = "job-title";
      title.textContent = value;
      title.title = value;

      const content = document.createElement("div");
      content.className = "job-cell-content";
      content.appendChild(title);
      const appliedDate = String(appliedAt || "").match(/^(\d{4}-\d{2}-\d{2})/);
      if (appliedDate) {
        const dateTag = document.createElement("span");
        dateTag.className = "job-date-tag";
        dateTag.textContent = `投递于 ${appliedDate[1]}`;
        content.appendChild(dateTag);
      }

      const toggle = document.createElement("button");
      toggle.className = "jd-toggle";
      if (match) toggle.classList.add("has-match");
      toggle.type = "button";
      const isExpanded = expandedKey === rowKey;
      toggle.textContent = isExpanded ? "▾" : "▸";
      toggle.setAttribute("aria-expanded", String(isExpanded));
      toggle.title = isExpanded ? "收起 JD" : match ? "展开 JD" : "展开 JD 状态";
      toggle.setAttribute("aria-label", isExpanded ? "收起 JD" : "展开 JD");
      toggle.addEventListener("click", () => {
        expandedKey = expandedKey === rowKey ? "" : rowKey;
        renderTable(currentTable);
      });
      wrap.appendChild(toggle);
      wrap.appendChild(content);
      return wrap;
    }

    function renderJdRow(colSpan, match, recordUuid) {
      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.className = "jd-panel-cell";
      cell.colSpan = colSpan;
      cell.appendChild(renderJdPanel(match, recordUuid));
      row.appendChild(cell);
      return row;
    }

    function renderJdPanel(match, recordUuid, options = {}) {
      const panel = document.createElement("section");
      panel.className = "jd-panel";

      if (!match) {
        const empty = document.createElement("p");
        empty.className = "jd-text";
        empty.textContent = jdMatches.length
          ? "暂无该岗位的 JD 匹配结果。"
          : "暂无 JD 匹配数据。可以上传官网岗位列表 JSON，按岗位名称匹配并解析 JD。";
        panel.appendChild(empty);
        panel.appendChild(renderJdUpload(recordUuid));
        return panel;
      }

      if (match.status === "not_found" || match.status === "error" || match.status === "matched_application_only") {
        const status = document.createElement("p");
        status.className = "jd-text";
        status.textContent = match.status === "matched_application_only"
          ? "已找到投递岗位，但还没有 JD 正文。"
          : match.status === "error"
            ? "JD 获取失败，请重新运行 collect-jds。"
            : "没有找到匹配的 JD。";
        panel.appendChild(status);
        if (match.candidates?.length) {
          const candidate = match.candidates[0];
          if (candidate.title) appendSection(panel, "相近岗位", candidate.title);
        }
        panel.appendChild(renderJdUpload(recordUuid));
        return panel;
      }

      if (match.status === "ambiguous") {
        const status = document.createElement("p");
        status.className = "jd-text";
        status.textContent = "找到多个相近岗位，暂时无法确认匹配结果。";
        panel.appendChild(status);
        panel.appendChild(renderJdUpload(recordUuid));
        return panel;
      }

      const header = document.createElement("div");
      header.className = "jd-panel-header";
      const titleWrap = document.createElement("div");
      if (options.heading || !options.hideTitle) {
        const title = document.createElement("h2");
        title.className = "jd-title";
        title.textContent = options.heading || match.matched_title || match.applied_title || "未命名岗位";
        titleWrap.appendChild(title);
      }
      titleWrap.appendChild(renderMeta(match));
      header.appendChild(titleWrap);
      if (match.job_url) {
        const link = document.createElement("a");
        link.className = "jd-link";
        link.href = match.job_url;
        link.target = "_blank";
        link.rel = "noreferrer";
        link.textContent = "打开官网";
        header.appendChild(link);
      }
      panel.appendChild(header);

      const fields = [
        ["岗位描述", match.description],
        ["工作职责", match.responsibilities],
        ["任职要求", match.requirements],
        ["加分项", match.bonus],
        ["地点", match.location],
        ["部门", match.department],
        ["项目", match.project],
      ].filter(([, value]) => String(value || "").trim());
      const displayFields = options.unifiedFields
        ? fields.filter(([label]) => !["地点", "部门", "项目"].includes(label))
        : fields;
      if (displayFields.length) {
        if (options.unifiedFields) {
          const content = document.createElement("div");
          content.className = "jd-unified-content";
          displayFields.forEach(([labelText, valueText]) => {
            const section = document.createElement("section");
            section.className = "jd-unified-section";
            const heading = document.createElement("h3");
            heading.className = "jd-unified-heading";
            heading.textContent = labelText;
            const value = document.createElement("div");
            value.className = "jd-unified-value";
            value.textContent = valueText;
            section.append(heading, value);
            content.appendChild(section);
          });
          panel.appendChild(content);
        } else {
          const table = document.createElement("div");
          table.className = "jd-table";
          for (const [labelText, valueText] of fields) {
            const label = document.createElement("strong");
            label.className = "jd-table-label";
            label.textContent = labelText;
            const value = document.createElement("div");
            value.className = "jd-table-value";
            value.textContent = valueText;
            table.append(label, value);
          }
          panel.appendChild(table);
        }
      } else {
        const empty = document.createElement("p");
        empty.className = "jd-text";
        empty.textContent = "已匹配岗位，但暂无 JD 正文内容。";
        panel.appendChild(empty);
      }
      panel.appendChild(renderJdUpload(recordUuid));

      return panel;
    }

    function animateFeedDisclosure(panel, open) {
      const currentHeight = panel.hidden ? 0 : panel.getBoundingClientRect().height;
      panel._feedAnimation?.cancel();
      const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      if (reducedMotion || typeof panel.animate !== "function") {
        panel.hidden = !open;
        panel.style.height = "";
        panel.style.opacity = "";
        panel.style.overflow = "";
        return;
      }
      if (open) {
        panel.hidden = false;
        panel.style.height = "0px";
        panel.style.opacity = "0";
        panel.style.overflow = "hidden";
        const animation = panel.animate(
          [{height: "0px", opacity: 0, transform: "translateY(-4px)"}, {height: `${panel.scrollHeight}px`, opacity: 1, transform: "translateY(0)"}],
          {duration: 240, easing: "cubic-bezier(.2,.7,.2,1)"},
        );
        panel._feedAnimation = animation;
        animation.onfinish = () => {
          panel.style.height = "auto";
          panel.style.opacity = "";
          panel.style.overflow = "";
          panel.style.transform = "";
        };
        return;
      }
      panel.style.overflow = "hidden";
      const animation = panel.animate(
        [{height: `${currentHeight}px`, opacity: 1, transform: "translateY(0)"}, {height: "0px", opacity: 0, transform: "translateY(-4px)"}],
        {duration: 190, easing: "cubic-bezier(.4,0,.8,.3)"},
      );
      panel._feedAnimation = animation;
      animation.onfinish = () => {
        panel.hidden = true;
        panel.style.height = "";
        panel.style.opacity = "";
        panel.style.overflow = "";
        panel.style.transform = "";
      };
    }

    function renderJdUpload(recordUuid) {
      const wrap = document.createElement("div");
      wrap.className = "jd-upload";
      const actions = document.createElement("div");
      actions.className = "jd-upload-actions";
      const openButton = document.createElement("button");
      openButton.type = "button";
      openButton.textContent = "手动上传 JD";
      const hint = document.createElement("p");
      hint.className = "jd-upload-hint";
      hint.textContent = "粘贴岗位JD；自动识别当前投递岗位并解析内容。";
      const editor = document.createElement("div");
      editor.className = "jd-upload-editor";
      editor.hidden = true;
      const textarea = document.createElement("textarea");
      textarea.maxLength = 100_000;
      textarea.setAttribute("aria-label", "粘贴岗位信息");
      textarea.placeholder = "请粘贴岗位信息，可包含公司、岗位名称、职责和任职要求……";
      const parseButton = document.createElement("button");
      parseButton.type = "button";
      parseButton.textContent = "解析并保存";
      const status = document.createElement("p");
      status.className = "jd-upload-status";
      status.setAttribute("aria-live", "polite");
      openButton.addEventListener("click", () => {
        editor.hidden = !editor.hidden;
        openButton.setAttribute("aria-expanded", String(!editor.hidden));
        if (!editor.hidden) textarea.focus();
      });
      parseButton.addEventListener("click", async () => {
        const text = textarea.value.trim();
        if (!text) {
          status.textContent = "请先粘贴岗位信息。";
          return;
        }
        try {
          parseButton.disabled = true;
          status.textContent = "正在识别岗位并解析 JD…";
          const response = await fetch(DashboardApiRoutes.jdManualUpload, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ record_uuid: recordUuid, text }),
          });
          const result = await response.json();
          if (!result.ok) throw new Error(result.error || "岗位解析失败");
          jdMatches = result.jd_matches?.matches || [];
          currentTable = result.table || currentTable;
          renderTable(currentTable);
          renderOpportunities();
          setStatus("JD 已匹配并保存。", "已保存", "is-success");
        } catch (error) {
          status.textContent = error.message || "解析失败，请检查内容后重试。";
        } finally {
          parseButton.disabled = false;
        }
      });
      actions.append(openButton, hint);
      editor.append(textarea, parseButton, status);
      wrap.append(actions, editor);
      return wrap;
    }

    function renderMeta(match) {
      const meta = document.createElement("div");
      meta.className = "jd-meta";
      const items = [
        match.project || "",
        match.location || "",
        match.department || "",
      ].filter(Boolean);
      for (const item of items) {
        const span = document.createElement("span");
        span.textContent = item;
        meta.appendChild(span);
      }
      return meta;
    }

    function appendSection(parent, headingText, bodyText) {
      if (!bodyText) return;
      const section = document.createElement("div");
      section.className = "jd-section";
      const heading = document.createElement("h3");
      heading.textContent = headingText;
      const body = document.createElement("p");
      body.className = "jd-text";
      body.textContent = bodyText;
      section.appendChild(heading);
      section.appendChild(body);
      parent.appendChild(section);
    }

    function findMatch(headers, values, companyKey = "") {
      const company = valueByHeader(headers, values, "公司");
      const title = valueByHeader(headers, values, "岗位");
      const displayKey = normalize(`${company}|${title}`);
      const stableKey = normalize(`${companyKey}|${title}`);
      return jdMatches.find(match => normalize(`${match.company || ""}|${match.applied_title}`) === stableKey)
        || jdMatches.find(match => normalize(`${match.company_label || ""}|${match.applied_title}`) === displayKey)
        || jdMatches.find(match => normalize(`${match.company_label || match.company}|${match.matched_title || ""}`) === displayKey);
    }

    function valueByHeader(headers, values, name) {
      const index = headers.indexOf(name);
      return index >= 0 ? values[index] || "" : "";
    }

    function visibleColumnCount(table) {
      return (table.headers || []).filter(header => !(table.headers.includes("同步状态") && table.headers.includes("上次查询") && header === "上次查询")).length;
    }

    function visibleTable(table) {
      const headers = table.headers || [];
      const combinesSiteState = headers.includes("同步状态") && headers.includes("上次查询");
      const lastQueryIndex = headers.indexOf("上次查询");
      const syncStatusIndex = headers.indexOf("同步状态");
      const sourceRows = table.rows || [];
      const rowIndexes = sourceRows
        .map((values, index) => ({ values, index }))
        .filter(({ values }) => !activeSyncStatus || syncStatusIndex < 0 || String(values[syncStatusIndex] || "不可查询") === activeSyncStatus)
        .map(({ index }) => index);
      const visibleIndexes = headers
        .map((header, index) => ({ header: String(header || "").trim(), index }))
        .filter(item => !item.header.startsWith("__") && !(combinesSiteState && item.header === "上次查询"))
        .map(item => item.index);
      return {
        ...table,
        headers: visibleIndexes.map(index => String(headers[index] || "").trim()),
        rows: rowIndexes.map(rowIndex => visibleIndexes.map(index => sourceRows[rowIndex][index] || "")),
        rowIndexes,
        lastQueries: combinesSiteState ? rowIndexes.map(rowIndex => sourceRows[rowIndex][lastQueryIndex] || "") : [],
      };
    }

    function isCapturedOpportunity(item) {
      const company = normalize(item.company);
      if (!company || !currentTable.headers.length) return false;
      return currentTable.rows.some(values => normalize(valueByHeader(currentTable.headers, values, "公司")) === company);
    }

    function rowIdentity(headers, values, index) {
      return `${index}:${valueByHeader(headers, values, "公司")}:${valueByHeader(headers, values, "岗位")}`;
    }

    function normalize(value) {
      return String(value || "").toLowerCase().replace(/\s+/g, "");
    }
