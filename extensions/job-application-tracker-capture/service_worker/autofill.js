/** autofill helpers. */
async function autofillCurrentPage(tabId, overwrite) {
  const tab = await getFillableTab(tabId);
  const result = await getResumeProfile();
  const filled = await sendAutofill(tabId, { type: "jatAutofillV119", profile: result.profile.profile, module: "other",
    scanOnly: overwrite === undefined, overwrite: overwrite === true });
  if (overwrite === undefined) return { ok: true, scan: filled };
  return filled;
}

async function collectPageProfileFields(tabId) {
  const tab = await getFillableTab(tabId);
  const result = await getResumeProfile();
  const collected = await sendAutofill(tabId, { type: "jatCollectProfileFields", profile: result.profile.profile });
  // Preserve repeated candidates for review. Backend storage applies the
  // section-aware identity rule; dropping rows here hides what was found.
  const fields = (collected.fields || []).map(field => ({ ...field, frameHost: field.frameHost || "" }));
  return { ok: true, fields, missingCount: Number(collected.missingCount) || 0,
    scanCounts: collected.scanCounts || null, frameFailures: collected.frameFailures || [], host: new URL(tab.url).hostname };
}

async function saveCollectedProfileFields(tabId, fields) {
  const tab = await getFillableTab(tabId);
  if (!Array.isArray(fields) || !fields.length || fields.length > 200) throw new Error("没有可保存的字段，或字段数量过多。");
  const token = await requestHelperToken(DEFAULT_HELPER_URL);
  const response = await fetch(`${DEFAULT_HELPER_URL}/resume-profile/collect`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Job-Application-Tracker-Token": token,
      "X-JAT-Protocol-Version": "2"
    },
    body: JSON.stringify({ source_host: new URL(tab.url).hostname, fields })
  });
  const result = await readJsonResponse(response);
  if (!response.ok || !result.ok) throw new Error(result.error || "本机资料保存失败");
  return result;
}

async function getFillableTab(tabId) {
  let tab;
  try { tab = await chrome.tabs.get(tabId); }
  catch (error) {
    if (/No tab with id/i.test(error?.message || "")) {
      throw new Error("当前网页标签已关闭或已失效。请在招聘页面重新打开侧栏后重试。");
    }
    throw error;
  }
  if (!tab?.url || !/^https?:\/\//i.test(tab.url)) throw new Error("请在普通网页上使用自动填写");
  return tab;
}

async function getResumeProfile() {
  const helperUrl = DEFAULT_HELPER_URL;
  const token = await requestHelperToken(helperUrl);
  const response = await fetch(`${helperUrl}/resume-profile`, {
    headers: { "X-Job-Application-Tracker-Token": token, "X-JAT-Protocol-Version": "2" }
  });
  const result = await readJsonResponse(response);
  if (!response.ok) {
    const error = new Error(response.status === 426
      ? (result.error || "插件版本过旧或协议不兼容，请升级并重新加载扩展。")
      : (result.error || "读取 Dashboard 资料失败"));
    error.code = response.status === 426 ? "PROTOCOL_INCOMPATIBLE"
      : response.status === 401 ? "HELPER_AUTH_FAILED" : "PROFILE_READ_FAILED";
    throw error;
  }
  if (!result.profile?.profile) {
    const error = new Error("请先在 Dashboard 导入、确认并保存简历资料");
    error.code = "PROFILE_NOT_CONFIRMED";
    throw error;
  }
  return { ok: true, profile: result.profile };
}

async function sendAutofill(tabId, message, targetFrameId = undefined) {
  let targets;
  if (targetFrameId !== undefined) targets = [{ frameId: targetFrameId }];
  else {
    try {
      const frameInfo = await chrome.webNavigation.getAllFrames({ tabId });
      targets = (frameInfo || []).map(({ frameId, url }) => ({ frameId, url }));
    } catch { targets = []; }
    if (!targets.length) targets = [{ frameId: undefined }];
  }
  const probe = () => {
    const controls = [...document.querySelectorAll("input, textarea, select")];
    const visibleControls = controls.filter(element => {
      const type = String(element.getAttribute("type") || "text").toLowerCase();
      if (["hidden", "button", "submit", "reset", "image"].includes(type) || element.disabled
        || element.getAttribute("aria-disabled") === "true" || !element.getClientRects().length) return false;
      const style = element.ownerDocument.defaultView.getComputedStyle(element);
      return style.display !== "none" && style.visibility !== "hidden" && style.visibility !== "collapse";
    });
    return { host: location.hostname, controls: visibleControls.length, rawControls: controls.length,
      formRoot: Boolean(document.querySelector(".form-root")) };
  };
  const prepareTarget = async target => {
    const probeRows = await chrome.scripting.executeScript({ target, func: probe });
    await chrome.scripting.executeScript({ target, files: ["lib/profile_taxonomy.js", "content/autofill_content.js"] });
    return new Map((probeRows || []).map(row => [row.frameId, row.result]).filter(([frameId]) => Number.isInteger(frameId)));
  };
  let preparedFrames;
  if (targetFrameId !== undefined) {
    try { preparedFrames = await prepareTarget({ tabId, frameIds: [targetFrameId] }); }
    catch { preparedFrames = null; }
  } else {
    try { preparedFrames = await prepareTarget({ tabId, allFrames: true }); }
    catch { preparedFrames = null; }
  }
  const results = await Promise.all(targets.map(async ({ frameId, url }) => {
    try {
      const target = frameId === undefined ? { tabId, allFrames: true } : { tabId, frameIds: [frameId] };
      let frameProbes = preparedFrames;
      if (!frameProbes) frameProbes = await prepareTarget(target);
      const result = await chrome.tabs.sendMessage(tabId, message, frameId === undefined ? undefined : { frameId });
      const frameProbe = frameProbes.get(frameId ?? 0);
      if (message.scanOnly && result && frameProbe) result.domProbe = frameProbe;
      if (message.scanOnly && result && !result.frameHost && url) {
        try { result.frameHost = new URL(url).hostname; } catch {}
      }
      return result;
    } catch {
      let frameHost = "";
      try { frameHost = url ? new URL(url).hostname : ""; } catch {}
      return { ok: false, frameFailure: true, frameId: Number.isInteger(frameId) ? frameId : null, frameHost,
        message: "此页面区域未响应或扩展没有访问权限" };
    }
  }));
  const frameFailures = results.filter(result => result?.frameFailure).map(({ frameId, frameHost, message }) => ({ frameId, frameHost, message }));
  const available = results.filter(result => result && typeof result === "object" && !result.frameFailure);
  if (!available.length) throw new Error("页面脚本未返回响应。请刷新招聘页面后重试；如果仍失败，请重新加载扩展。");
  if (targetFrameId !== undefined) return { ...available[0], frameFailures };
  if (message.type === "jatCollectProfileFields") {
    return {
      ok: true,
      fields: available.flatMap(result => (result.fields || []).map(field => ({ ...field, frameHost: field.frameHost || result.frameHost || "" }))),
      missingCount: available.reduce((total, result) => total + (Number(result.missingCount) || 0), 0),
      scanCounts: available.reduce((total, result) => {
        for (const key of ["candidateCount", "knownCount", "unreadableCount", "unlabeledCount"]) {
          total[key] += Number(result.scanCounts?.[key]) || 0;
        }
        return total;
      }, { candidateCount: 0, knownCount: 0, unreadableCount: 0, unlabeledCount: 0 }),
      frameHosts: [...new Set(available.map(result => result.frameHost).filter(Boolean))],
      frameFailures
    };
  }
  if (message.scanOnly) {
    const scan = available.reduce((total, result) => {
      const item = result.scan || result;
      total.total += Math.max(item.total || 0, item.domProbe?.controls || 0);
      total.rawControls += item.rawControls || 0;
      total.contentDocumentControls += item.contentDocumentControls || 0;
      total.probeControls += item.domProbe?.controls || 0;
      total.probeRawControls += item.domProbe?.rawControls || 0;
      total.unmatched += Math.max(item.unmatched || 0,
        (item.domProbe?.controls || 0) - (item.matched || 0) - (item.manual || 0));
      total.formRoot ||= item.domProbe?.formRoot === true;
      total.iframeCount += item.iframeCount || 0;
      total.matched += item.matched || 0;
      total.manual += item.manual || 0;
      total.alreadyFilled += item.alreadyFilled || 0;
      total.frames += 1;
      if (item.frameHost) total.frameHosts.push(item.frameHost);
      if (item.contentScriptRevision) total.contentScriptRevisions.push(item.contentScriptRevision);
      total.fields.push(...(item.fields || []));
      return total;
    }, { total: 0, rawControls: 0, contentDocumentControls: 0, contentScriptRevisions: [],
      probeControls: 0, probeRawControls: 0, formRoot: false, iframeCount: 0, matched: 0, unmatched: 0,
      manual: 0, alreadyFilled: 0, frames: 0, frameHosts: [], fields: [] });
    return { ok: true, scan: { ...scan, frameFailures }, ...scan, frameFailures };
  }
  const combined = available.reduce((total, result) => {
    for (const key of ["filled", "alreadyFilled", "skipped", "failed"]) total[key] += result[key] || 0;
    if (!total.targetLabel && result.targetLabel) total.targetLabel = result.targetLabel;
    total.semanticMatched += result.semanticMatched || 0;
    total.localMatched += result.localMatched || 0;
    total.semanticCandidateCount += result.semanticCandidateCount || 0;
    total.semanticValidCandidateCount += result.semanticValidCandidateCount || 0;
    total.semanticRequested ||= result.semanticRequested === true;
    if (result.semanticWarning && !total.semanticWarning) total.semanticWarning = result.semanticWarning;
    if (result.message && !total.message) total.message = result.message;
    total.diagnostics.push(...(result.diagnostics || []));
    total.recordDiagnostics.push(...(result.recordDiagnostics || []));
    return total;
  }, { ok: true, filled: 0, alreadyFilled: 0, skipped: 0, failed: 0, targetLabel: "", semanticMatched: 0, localMatched: 0,
    semanticCandidateCount: 0, semanticValidCandidateCount: 0, semanticRequested: false, semanticWarning: "", message: "", diagnostics: [], recordDiagnostics: [], frameFailures });
  combined.ok = combined.filled > 0 || combined.skipped > 0;
  return combined;
}

async function fillProfileValues(tabId, values, overwrite = false) {
  await getFillableTab(tabId);
  if (!Array.isArray(values) || !values.length) throw new Error("没有可填写的资料内容");
  const frameId = manualTargetFrameByTab.get(tabId);
  if (frameId === undefined) throw new Error("请先在网页中点击目标输入框，再点击填写或替换。");
  const result = await sendAutofill(tabId, { type: "jatFillValues", values, overwrite: Boolean(overwrite) }, frameId);
  return result?.ok ? result : { ...result, message: result?.message || "当前页面没有匹配到空字段" };
}

async function semanticFieldMatch(message, sender) {
  const senderUrl = sender?.url || sender?.tab?.url || "";
  if (!sender?.tab?.id || !/^https?:\/\//i.test(senderUrl)) return { ok: false, matches: [] };
  const fields = Array.isArray(message.fields) ? message.fields : [];
  const candidates = Array.isArray(message.candidates) ? message.candidates : [];
  if (!fields.length || !candidates.length || fields.length > 120 || candidates.length > 500) {
    return { ok: false, matches: [] };
  }
  const token = await requestHelperToken(DEFAULT_HELPER_URL);
  const response = await fetch(`${DEFAULT_HELPER_URL}/semantic-field-match`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Job-Application-Tracker-Token": token,
      "X-JAT-Protocol-Version": "2"
    },
    body: JSON.stringify({ fields, candidates })
  });
  const result = await readJsonResponse(response);
  if (!response.ok || !Array.isArray(result.matches)) return { ok: false, matches: [], message: result.error || "AI 匹配暂不可用，已保留本地匹配结果。" };
  return { ok: true, matches: result.matches };
}

async function recognizePage(rawUrl) {
  let url;
  try { url = new URL(rawUrl); } catch { return { recognized: false, label: "无法识别当前网页" }; }
  if (!/^https?:$/.test(url.protocol)) return { recognized: false, label: "此页面不支持捕获" };
  const catalog = await loadCatalog();
  const result = detectCompany(url, catalog);
  return { recognized: Boolean(result), label: result?.company || result?.label || "暂未识别招聘平台", mode: result?.mode || "" };
}
