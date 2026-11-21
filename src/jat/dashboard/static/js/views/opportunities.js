async function syncNow() {
  button.disabled = true;
  setStatus("同步中...", "同步中", "");
  try {
    try {
      await persistCompanyLabelDrafts();
    } catch (error) {
      error.userMessage = "无法保存公司显示名称偏好，未启动同步；请刷新页面后重试。";
      throw error;
    }
    const response = await fetch(DashboardApiRoutes.sync, { method: "POST" });
    let result = await response.json();
    if (!response.ok || !result.ok) {
      const error = new Error(result.error || "同步失败");
      error.diagnosticsSaved = result.diagnostics_saved;
      error.diagnosticsId = result.diagnostics_id;
      throw error;
    }
    if (result.job_id) {
      const jobId = result.job_id;
      while (true) {
        await new Promise(resolve => window.setTimeout(resolve, 650));
        const pollResponse = await fetch(DashboardApiRoutes.syncJob(jobId));
        const pollResult = await pollResponse.json();
        if (!pollResponse.ok || !pollResult.ok) throw new Error(pollResult.error || "无法读取同步进度");
        const job = pollResult.job;
        if (job.state === "completed") {
          result = { ok: true, ...job.result };
          break;
        }
        if (job.state === "failed") {
          const error = new Error(job.error || "同步失败");
          error.diagnosticsSaved = job.diagnostics_saved;
          error.diagnosticsId = job.diagnostics_id;
          throw error;
        }
        const progress = job.progress || {};
        const done = Number(progress.completed || 0);
        const total = Number(progress.total || 0);
        const company = progress.company ? `：${progress.company}` : "";
        setStatus(
          total ? `正在查询 ${done}/${total} 家公司${company}` : "正在准备同步任务…",
          "同步中", ""
        );
      }
    }
    jdMatches = result.jd_matches.matches || [];
    currentTable = result.table;
    tablePage = 1;
    renderTable(currentTable);
    renderOpportunities();
    const status = result.summary?.result_status || "success";
    const partial = status === "partial" || status === "warning";
    const failed = status === "failed";
    const logMissing = result.summary?.diagnostics_saved === false;
    const failures = result.summary?.failure_details || [];
    const totalCompanies = Number(result.summary?.total_companies || 0);
    const distinctFailures = new Set(failures.map(item => String(item.company || "")).filter(Boolean)).size;
    const reportedFailures = Number(result.summary?.failed_companies || 0);
    const failedCount = Math.max(distinctFailures, reportedFailures, failed ? 1 : 0);
    const handledCount = Math.max(0, totalCompanies - failedCount);
    const displayFailures = failures.length ? failures : (failed || partial) ? [{
      company: "本地记录",
      user_reason: "部分查询结果未能保存",
      user_suggestion: "未更新的记录保留原值；请查看本地诊断日志。",
    }] : [];
    const statusMessage = failed
      ? `同步未完成：${failedCount} 家未能查询，原有进度已保留。${logMissing ? "诊断日志未能保存。" : ""}`
      : partial
        ? `同步部分完成：${handledCount} 家已处理，${failedCount} 家未完成。${logMissing ? "诊断日志未能保存。" : "失败项的原有进度已保留。"}`
        : logMissing
          ? "官网进度已更新，但诊断日志未能保存。"
          : "官网进度查询完成，数据库已更新。";
    setStatus(
      statusMessage,
      failed ? "同步失败" : partial ? "部分完成" : logMissing ? "已更新" : "完成",
      failed ? "is-error" : partial || logMissing ? "is-warning" : "is-success"
    );
    if ((failed || partial) && displayFailures.length) {
      addSyncFailureAction(displayFailures, {
        title: failed ? "同步未完成" : "同步部分完成",
        handledCount,
        failedCount: failedCount || displayFailures.length,
        logMissing,
      });
    }
  } catch (error) {
    const message = error.userMessage || (error.diagnosticsSaved === true
      ? "同步失败，详情已记入本地日志。"
      : error.diagnosticsSaved === false
        ? "同步失败，日志未能保存；请检查本地存储。"
        : "无法连接本地助手，请确认 Dashboard 正在运行。");
    setStatus(message, "同步失败", "is-error");
  } finally {
    button.disabled = false;
  }
}

function addSyncFailureAction(failures, summary) {
  const status = document.querySelector("#status");
  if (!status) return;
  const action = document.createElement("button");
  action.type = "button";
  action.className = "sync-failure-action";
  action.textContent = `查看失败项（${summary.failedCount}）`;
  action.addEventListener("click", () => showSyncFailureDialog(failures, summary));
  status.append(document.createTextNode(" "), action);
}

function showSyncFailureDialog(failures, summary) {
  let dialog = document.querySelector("#syncFailureDialog");
  if (!dialog) {
    dialog = document.createElement("dialog");
    dialog.id = "syncFailureDialog";
    dialog.className = "sync-failure-dialog";
    dialog.setAttribute("aria-labelledby", "syncFailureTitle");
    document.body.appendChild(dialog);
  }
  dialog.replaceChildren();

  const article = document.createElement("article");
  const header = document.createElement("header");
  const title = document.createElement("h2");
  title.id = "syncFailureTitle";
  title.textContent = summary.title;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "sync-failure-close";
  close.textContent = "关闭";
  close.addEventListener("click", () => dialog.close());
  header.append(title, close);

  const overview = document.createElement("p");
  overview.textContent = `${summary.handledCount} 家已处理，${summary.failedCount} 家未完成。失败项的原有进度已保留。`;
  const list = document.createElement("ul");
  for (const item of failures) {
    const row = document.createElement("li");
    const heading = document.createElement("div");
    heading.className = "sync-failure-heading";
    const company = document.createElement("strong");
    company.textContent = item.company || "未识别公司";
    const cardStatus = document.createElement("span");
    cardStatus.className = "sync-failure-card-status";
    cardStatus.textContent = item.card_status ? `卡片状态：${item.card_status}` : "状态未能确认";
    cardStatus.setAttribute("aria-label", cardStatus.textContent);
    const reason = document.createElement("span");
    reason.textContent = item.user_reason || simplifySyncFailure(item.category);
    heading.append(company, cardStatus, reason);
    row.appendChild(heading);

    const suggestionText = item.user_suggestion || "稍后重试；如果继续失败，请查看本地诊断日志。";
    const details = document.createElement("details");
    const summaryText = document.createElement("summary");
    summaryText.textContent = "查看处理建议";
    const suggestion = document.createElement("p");
    suggestion.textContent = suggestionText;
    details.append(summaryText, suggestion);
    row.appendChild(details);
    list.appendChild(row);
  }

  const note = document.createElement("p");
  note.className = "sync-failure-note";
  note.textContent = summary.logMissing
    ? "详细诊断日志未能保存。"
    : "请求方式、HTTP 状态等技术信息已记入本地诊断日志。";
  article.append(header, overview, list, note);
  dialog.appendChild(article);
  dialog.showModal();
}

function simplifySyncFailure(category = "") {
  const text = String(category || "");
  if (/405|请求方式/.test(text)) return "官网不接受当前查询方式";
  if (/认证|登录/.test(text)) return "官网拒绝了当前登录信息";
  if (/超时/.test(text)) return "官网响应超时";
  if (/网络|连接/.test(text)) return "暂时无法连接官网";
  return "暂时无法查询官网进度";
}

function renderOpportunityState(payload) {
  opportunities = payload.rows || [];
  opportunities = opportunities.filter(item => item.active !== false);
  companyRows = groupOpportunityCompanies(opportunities);
  const companyHas = predicate => companyRows.filter(group => group.records.some(predicate)).length;
  document.querySelector("#opportunityCompanyCount").textContent = String(companyRows.length);
  document.querySelector("#opportunityAsideCompanies").textContent = String(companyRows.length);
  document.querySelector("#opportunityAsidePending").textContent = String(companyHas(item => !item.applied && item.mark !== "不投"));
  document.querySelector("#opportunityAsideReferrals").textContent = String(companyHas(item => Boolean(item.referral)));
  for (const [key, predicate] of Object.entries({
    all: () => true,
    favorite: group => group.records.some(item => item.is_favorite),
    pending: group => group.records.some(item => !item.applied && item.mark !== "不投"),
    applied: group => group.records.some(item => item.applied || item.mark === "已投"),
    skip: group => group.records.some(item => item.mark === "不投"),
  })) document.querySelector(`[data-company-filter-count="${key}"]`).textContent = String(companyRows.filter(predicate).length);
  lastSyncAt = payload.synced_at || "";
  const syncDate = lastSyncAt ? new Date(lastSyncAt).toLocaleString("zh-CN") : "尚未同步";
  jobCatalogSyncInfo.textContent = `腾讯文档岗位表 · 最近同步 ${syncDate} · ${companyRows.length} 家公司`;
  opportunitySummary.textContent = companyRows.length ? `${companyRows.length} 家公司` : "尚无本地快照，请点击“同步岗位表”。";
  renderIndustryTabs();
  const selectedIndustry = opportunityIndustry.value;
  opportunityIndustry.replaceChildren(new Option("全部行业", ""));
  const industries = new Map();
  for (const item of opportunities) {
    const label = String(item.industry || "").trim();
    const key = item.industry_key || industryFilterKey(label);
    if (!label || !key) continue;
    const prior = industries.get(key);
    if (!prior || label.length < prior.length) industries.set(key, label);
  }
  for (const [key, label] of [...industries.entries()].sort((left, right) => left[1].localeCompare(right[1], "zh-CN"))) {
    opportunityIndustry.add(new Option(label, key));
  }
  if (!industries.size) opportunityIndustry.add(new Option("暂无可用行业", "", true, true));
  opportunityIndustry.value = industries.has(selectedIndustry) ? selectedIndustry : "";
  renderOpportunities();
  renderCompanyFavoriteLists();
}

function industryFilterKey(value) {
  const parts = String(value || "").normalize("NFKC").toLocaleLowerCase().split(/[,，、/|]+/).map(part => part.replace(/\s+/g, "")).filter(Boolean);
  return [...new Set(parts)].sort().join("、");
}

function openIndustryMappingDialog() {
  industryMappingRows.replaceChildren();
  const categories = new Map();
  for (const item of opportunities) {
    const source = String(item.industry_source || item.industry || "").trim();
    const key = industryFilterKey(source);
    if (!key) continue;
    const current = categories.get(key);
    if (!current || source.length < current.source.length) categories.set(key, { source, target: item.industry_mapping || item.industry || source });
  }
  for (const { source, target } of [...categories.values()].sort((left, right) => left.source.localeCompare(right.source, "zh-CN"))) {
    const row = document.createElement("label"); row.className = "industry-mapping-row";
    const sourceLabel = document.createElement("span"); sourceLabel.textContent = source; sourceLabel.title = source;
    const arrow = document.createElement("span"); arrow.textContent = "→"; arrow.setAttribute("aria-hidden", "true");
    const input = document.createElement("input"); input.type = "text"; input.value = target; input.maxLength = 80; input.dataset.sourceIndustry = source; input.setAttribute("aria-label", `将${source}归为`);
    row.append(sourceLabel, arrow, input); industryMappingRows.append(row);
  }
  industryMappingDialog.showModal();
}

async function saveIndustryCategoryMappings() {
  const inputs = [...industryMappingRows.querySelectorAll("input[data-source-industry]")];
  saveIndustryMappings.disabled = true;
  try {
    const response = await fetch(DashboardApiRoutes.jobCatalogIndustryMappings, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ mappings: inputs.map(input => ({ source: input.dataset.sourceIndustry, target: input.value.trim() })) }) });
    const result = await readJsonResponse(response, "保存分类失败");
    if (!result.ok) throw new Error(result.error || "保存分类失败");
    industryMappingDialog.close();
    await loadOpportunities();
    setStatus("行业分类已整理并保存到本机。", "已保存", "is-success");
  } catch (error) {
    setStatus(error.message || "保存分类失败", "需要处理", "is-error");
  } finally {
    saveIndustryMappings.disabled = false;
  }
}

function groupOpportunityCompanies(rows) {
  const groups = new Map();
  for (const item of rows) {
    const key = item.company_group_key || normalize(item.company);
    if (!key) continue;
    const label = item.company_display_name || item.company;
    if (!groups.has(key)) groups.set(key, { company: label, records: [] });
    const group = groups.get(key);
    if (label && label.length < group.company.length) group.company = label;
    group.records.push(item);
  }
  return [...groups.values()].sort((a, b) => a.company.localeCompare(b.company, "zh-CN"));
}

function uniqueText(values) {
  return [...new Set(values.map(value => String(value || "").trim()).filter(Boolean))];
}

function renderOpportunityError(message) { opportunitySummary.textContent = message; }

function renderIndustryTabs() {
  document.querySelector("#opportunitiesTitle").textContent = opportunitiesTitleForFilter(activeIndustry);
}

function renderOpportunities() {
  const query = normalize(opportunitySearch.value);
  const filtered = companyRows.map(group => ({ group, records: group.records })).filter(({ group, records }) => {
    if (!records.length) return false;
    if (focusedOpportunityCompany && records[0].company_group_key !== focusedOpportunityCompany) return false;
    if (!focusedOpportunityCompany && activeCompanyFilter === "favorite" && !records.some(item => item.is_favorite)) return false;
    if (!focusedOpportunityCompany && activeCompanyFilter === "pending" && !records.some(item => !item.applied && item.mark !== "不投")) return false;
    if (!focusedOpportunityCompany && activeCompanyFilter === "applied" && !records.some(item => item.applied || item.mark === "已投")) return false;
    if (!focusedOpportunityCompany && activeCompanyFilter === "skip" && !records.some(item => item.mark === "不投")) return false;
    if (opportunityIndustry.value && !records.some(item => (item.industry_key || industryFilterKey(item.industry)) === opportunityIndustry.value)) return false;
    const searchable = `${group.company} ${records.map(item => `${item.company} ${item.job} ${item.location}`).join(" ")}`;
    return !query || normalize(searchable).includes(query);
  });
  const totalPages = Math.max(1, Math.ceil(filtered.length / OPPORTUNITY_PAGE_SIZE));
  opportunityPage = Math.min(Math.max(1, opportunityPage), totalPages);
  const visible = filtered.slice((opportunityPage - 1) * OPPORTUNITY_PAGE_SIZE, opportunityPage * OPPORTUNITY_PAGE_SIZE);
  renderOpportunityPagination(filtered.length, totalPages);
  const wrap = document.createElement("div"); wrap.className = "job-catalog-table-wrap";
  const table = document.createElement("table"); table.className = "job-catalog-table";
  table.innerHTML = "<colgroup><col class=\"job-company-column\"><col class=\"job-location-column\"><col class=\"job-referral-column\"><col class=\"job-actions-column\"></colgroup><thead><tr><th scope=\"col\">公司 / 行业</th><th scope=\"col\">地点</th><th scope=\"col\">内推码</th><th scope=\"col\">操作</th></tr></thead>";
  const body = document.createElement("tbody");
  for (const item of visible) body.appendChild(renderOpportunityItem(item.group, item.records));
  if (!visible.length) { const tr = document.createElement("tr"), td = document.createElement("td"); td.colSpan = 4; td.textContent = activeCompanyFilter === "favorite" ? "还没有收藏公司。可在公司卡片中选择“收藏”。" : "没有匹配的公司"; tr.append(td); body.append(tr); }
  table.append(body); wrap.append(table); opportunityList.replaceChildren(wrap);
}

function renderCompanyFavoriteLists(entries = []) {
  const favorites = companyRows.filter(group => group.records.some(item => item.is_favorite));
  const render = (target, withApplications) => {
    if (!target) return;
    target.replaceChildren();
    if (!favorites.length) {
      const empty = document.createElement("p"); empty.className = "company-favorite-empty";
      empty.textContent = !opportunityCatalogLoaded ? "正在读取收藏公司…" : opportunityCatalogError ? "收藏公司暂时无法读取。" : "收藏的公司会显示在这里。";
      target.append(empty); return;
    }
    for (const group of favorites.slice(0, 6)) {
      const item = group.records[0];
      const row = document.createElement("div"); row.className = "company-favorite-item";
      const name = document.createElement("button"); name.type = "button"; name.className = "company-favorite-name"; name.textContent = group.company;
      let match = withApplications ? entries.find(entry => item.application_company_matches?.includes(entry.company)) : null;
      if (withApplications && !match && currentTable?.headers?.length) {
        const companyIndex = currentTable.headers.indexOf("公司");
        const roleIndex = currentTable.headers.indexOf("岗位");
        const progressIndex = currentTable.headers.indexOf("官网进度");
        const values = currentTable.rows?.find(row => item.application_company_matches?.includes(String(row[companyIndex] || "")));
        if (values) match = { company: String(values[companyIndex] || ""), role: String(values[roleIndex] || "岗位未记录"), progress: String(values[progressIndex] || "暂无官网进度") };
      }
      const note = document.createElement("small");
      note.textContent = withApplications ? (match ? `${match.progress} · ${match.role}` : "尚无对应申请") : `${group.records.length} 个岗位 · ${item.industry || "行业未分类"}`;
      const action = document.createElement("button"); action.type = "button"; action.className = "company-favorite-action";
      action.textContent = withApplications ? (match ? "查看申请" : "查看岗位") : (item.applied ? "查看申请" : "查看岗位");
      name.addEventListener("click", () => focusOpportunityCompany(item.company_group_key));
      action.addEventListener("click", () => {
        if (withApplications && match) focusApplicationCompany(match.company);
        else if (!withApplications && item.applied) {
          const company = item.application_company_matches?.[0];
          if (company) focusApplicationCompany(company); else focusOpportunityCompany(item.company_group_key);
        } else focusOpportunityCompany(item.company_group_key);
      });
      row.append(name, note, action); target.append(row);
    }
    if (favorites.length > 6) {
      const more = document.createElement("button"); more.type = "button"; more.className = "company-favorites-more"; more.textContent = `查看全部 ${favorites.length} 家`;
      more.addEventListener("click", () => { activeCompanyFilter = "favorite"; focusedOpportunityCompany = ""; syncCompanyFilterButtons(); showWorkspace("opportunities"); renderOpportunities(); });
      target.append(more);
    }
  };
  render(document.querySelector("#opportunityFavoriteList"), false);
  render(document.querySelector("#applicationFavoriteList"), true);
}

function renderOpportunityPagination(total, totalPages) {
  opportunityPagination.hidden = total <= OPPORTUNITY_PAGE_SIZE;
  opportunityPageInput.value = String(Math.min(opportunityPage, totalPages));
  opportunityPageInput.max = String(totalPages);
  opportunityPageTotal.textContent = String(totalPages);
  opportunityPrevPage.disabled = opportunityPage <= 1; opportunityNextPage.disabled = opportunityPage >= totalPages;
}

function opportunityTimestamp(item) {
  const raw = item.raw && typeof item.raw === "object" ? item.raw : {};
  const value = item.source_updated_at || raw.updated_at || raw.updatedAt || raw.updated_time || raw.update_time || raw.updateTime || raw.created_at || raw.createdAt || raw.created_time || raw.modified_time || raw.last_modified_time || raw.lastModifiedTime || raw["更新时间"] || raw["更新日期"] || raw["发布时间"] || raw["发布日期"] || raw["创建时间"];
  if (value === null || value === undefined || value === "") return 0;
  if (typeof value === "number" || /^\d{10,13}$/.test(String(value).trim())) {
    const numeric = Number(value);
    return numeric < 100000000000 ? numeric * 1000 : numeric;
  }
  const normalized = String(value).trim().replace(/年|[-/.]/g, "-").replace(/月/g, "-").replace(/日/g, "");
  const parsed = Date.parse(normalized);
  return Number.isFinite(parsed) ? parsed : 0;
}

function renderOpportunityItem(group, records) {
  const tr = document.createElement("tr");
  const company = document.createElement("td");
  const companyName = document.createElement("strong"); companyName.className = "company-name"; companyName.textContent = group.company || "—";
  const industries = uniqueText(records.map(item => item.industry));
  const industry = document.createElement("small"); industry.className = "job-tag"; industry.textContent = industries.join("、") || "行业未分类";
  const sourceTypes = uniqueText(records.map(item => item.type));
  const sourceNotes = uniqueText(records.map(item => item.note));
  company.title = [sourceTypes.length ? `招聘类型：${sourceTypes.join("、")}` : "", sourceNotes.length ? `来源备注：${sourceNotes.join("；")}` : ""].filter(Boolean).join("\n\n") || group.company || "";
  companyName.title = company.title;
  const companyIdentity = document.createElement("div"); companyIdentity.className = "job-company-identity";
  companyIdentity.append(companyName, industry);
  company.append(companyIdentity);

  const cities = uniqueText(records.flatMap(item => String(item.location || "").split(/[、,，;；]/).map(city => city.trim())));
  const location = document.createElement("td"); location.className = "job-location";
  location.title = cities.length > 2 ? `${cities.join("、")}（共 ${cities.length} 个地点）` : cities.join("、") || "未提供地点";
  location.textContent = cities.length ? `${cities.slice(0, 2).join("、")}${cities.length > 2 ? ` 等 ${cities.length} 地` : ""}` : "—";
  location.setAttribute("aria-label", `地点：${cities.join("、") || "未提供"}`);

  const referrals = uniqueText(records.map(item => item.referral));
  const referral = document.createElement("td"); referral.className = "job-referrals";
  const referralList = document.createElement("div"); referralList.className = "job-referral-list";
  if (!referrals.length) referralList.textContent = "—";
  else for (const code of referrals) {
    const copy = document.createElement("button"); copy.type = "button"; copy.className = "referral-copy";
    copy.textContent = code; copy.title = "点击复制内推码"; copy.setAttribute("aria-label", `复制内推码 ${code}`);
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(code);
        setStatus("内推码已复制", "已复制", "is-success");
      } catch (_) {
        const input = document.createElement("textarea"); input.value = code; input.style.position = "fixed"; input.style.opacity = "0";
        document.body.append(input); input.select();
        const copied = document.execCommand("copy"); input.remove();
        setStatus(copied ? "内推码已复制" : "复制失败，请手动选择内推码", copied ? "已复制" : "复制失败", copied ? "is-success" : "is-warning");
      }
    });
    referralList.append(copy);
  }
  referral.append(referralList);

  const actionsCell = document.createElement("td"); actionsCell.className = "job-actions-cell";
  const actionGroup = document.createElement("div"); actionGroup.className = "job-quick-actions";
  const links = uniqueText(records.map(item => item.apply_url).filter(value => /^https?:\/\//i.test(value || "")));
  if (links.length) {
    const latestLinkedRecord = records.filter(item => links.includes(item.apply_url)).reduce((latest, item) => !latest || opportunityTimestamp(item) > opportunityTimestamp(latest) ? item : latest, null);
    const selectedLink = latestLinkedRecord.apply_url;
    const linkedRecords = records.filter(item => item.apply_url === selectedLink);
    const link = document.createElement("button"); link.type = "button"; link.className = "job-apply-button"; link.textContent = "去投递 ↗";
    const linkedRecord = () => linkedRecords.find(item => item.intent) || linkedRecords[0];
    link.title = linkedRecord()?.intent?.detail || "打开招聘官网并跟踪投递进度";
    link.addEventListener("click", () => beginOpportunityApplication(linkedRecord(), selectedLink, link)); actionGroup.append(link);
  } else {
    const noLink = document.createElement("button"); noLink.type = "button"; noLink.className = "job-apply-button"; noLink.textContent = "官网链接未配置"; noLink.disabled = true; noLink.title = "暂无招聘官网链接，当前不可打开官网投递。"; noLink.setAttribute("aria-label", "无法投递：暂无招聘官网链接"); actionGroup.append(noLink);
  }
  const isFavorite = records.some(item => item.is_favorite);
  const favorite = document.createElement("button"); favorite.type = "button"; favorite.className = `job-favorite-button${isFavorite ? " is-active" : ""}`;
  favorite.textContent = isFavorite ? "★ 已收藏" : "☆ 收藏";
  favorite.setAttribute("aria-pressed", String(isFavorite));
  favorite.title = isFavorite ? "取消收藏公司" : "收藏公司";
  favorite.addEventListener("click", async () => {
    favorite.disabled = true;
    try {
      const response = await fetch(DashboardApiRoutes.jobCatalogFavorite, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ company_key: records[0].company_group_key, favorite: !isFavorite }) });
      const result = await readJsonResponse(response, "收藏状态保存失败");
      if (!result.ok) throw new Error(result.error || "收藏状态保存失败");
      await loadOpportunities();
    } catch (error) {
      setStatus(error.message || "收藏状态保存失败", "保存失败", "is-error");
      favorite.disabled = false;
    }
  });
  actionGroup.append(favorite); actionsCell.append(actionGroup);
  tr.append(company, location, referral, actionsCell);
  return tr;
}

function formatDeadline(value) {
  if (!value) return "未提供";
  const normalized = String(value).trim();
  if (/长期|常年|持续|不限/.test(normalized)) return normalized;
  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) return normalized;
  return parsed.getTime() < Date.now() ? `已截止 ${parsed.toLocaleDateString("zh-CN")}` : parsed.toLocaleDateString("zh-CN");
}

async function beginOpportunityApplication(item, siteUrl, button) {
  return window.beginTrackedJobApplication({
    jobId: item.id, company: item.company, applyUrl: siteUrl, button,
  });
}

window.beginTrackedJobApplication = async function ({ jobId, company, button }) {
  if (!jobId || !company || !button || button.dataset.jatPending === "true") return;
  setApplicationButtonPending(button, true);
  try {
    const response = await fetch(DashboardApiRoutes.jobCatalogIntents, {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ job_id: jobId, company }),
    });
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.error || "无法保存本次投递跟踪状态");
    const applyUrl = new URL(result.apply_url || "");
    if (!new Set(["https:", "http:"]).has(applyUrl.protocol) || applyUrl.username || applyUrl.password) {
      throw new Error("该岗位没有可用的招聘链接");
    }
    startLoginCapture(applyUrl.href, result.company_key, button, result.intent_id, company);
  } catch (error) {
    setApplicationButtonPending(button, false);
    setStatus(`小狸没能确认这个岗位的投递入口，因此没有打开链接：${error.message || "请刷新岗位信息后重试"}`, "无法投递", "is-warning");
  }
};

function setApplicationButtonPending(button, pending) {
  if (button instanceof HTMLAnchorElement || button.classList.contains("job-apply-button")) {
    button.dataset.jatPending = String(pending);
    button.style.pointerEvents = pending ? "none" : "";
    button.style.cursor = pending ? "wait" : "";
    button.setAttribute("aria-disabled", String(pending));
    return;
  }
  button.disabled = pending;
}
