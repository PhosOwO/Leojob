importScripts("lib/company_detection.js");

const MAX_REQUESTS_PER_TAB = 80;
const AUTO_CAPTURE_IDLE_MS = 5000;
const AUTO_CAPTURE_RETRY_MS = 10000;
const AUTO_CAPTURE_TIMEOUT_MINUTES = 10;
const DEFAULT_HELPER_URL = "http://127.0.0.1:8765";
const recentRequestsByTab = new Map();
const manualTargetFrameByTab = new Map();
const authHeadersByRequest = new Map();
const captureRevisionByTab = new Map();
const captureWriteQueues = new Map();
const autoCaptureTimers = new Map();
const autoCaptureImports = new Set();
let catalogCache = null;
let diagnosticQueue = Promise.resolve();

function queueDiagnostic(tabId, code, pageUrl = "") {
  diagnosticQueue = diagnosticQueue.catch(() => {}).then(async () => {
    const values = await chrome.storage.local.get("pendingDiagnostics");
    const pending = values.pendingDiagnostics || [];
    if (pending.some(event => event.tabId === tabId && event.code === `capture.${code}`)) return;
    let company = "";
    try { company = companyFromHost(new URL(pageUrl)).company; } catch {}
    pending.push({ id: crypto.randomUUID(), tabId, code: `capture.${code}`, company });
    await chrome.storage.local.set({ pendingDiagnostics: pending.slice(-20) });
  });
  return diagnosticQueue;
}

function acknowledgeDiagnostics(events) {
  const sentIds = new Set(events.map(event => event.id));
  diagnosticQueue = diagnosticQueue.catch(() => {}).then(async () => {
    const values = await chrome.storage.local.get("pendingDiagnostics");
    await chrome.storage.local.set({ pendingDiagnostics: (values.pendingDiagnostics || []).filter(event => !sentIds.has(event.id)) });
  });
  return diagnosticQueue;
}

const USEFUL_HEADER_NAMES = new Set([
  "accept",
  "accept-language",
  "authorization",
  "ajsessionid",
  "content-type",
  "csrftoken",
  "origin",
  "referer",
  "user-agent",
  "sec-fetch-dest",
  "sec-fetch-mode",
  "sec-fetch-site",
  "sec-ch-ua",
  "sec-ch-ua-mobile",
  "sec-ch-ua-platform",
  "x-csrf-token",
  "x-xsrf-token",
  "x-appkey",
  "x-channel",
  "x-csrf",
  "x-usertype",
  "x-requested-with"
]);
const SENSITIVE_REQUEST_HEADER_NAMES = new Set([
  "authorization", "ajsessionid", "csrftoken", "x-csrf-token", "x-xsrf-token", "x-csrf", "x-appkey"
]);
const PERSONAL_ONLY_HEADER_NAMES = new Set(["x-appkey", "x-channel", "x-csrf", "x-usertype"]);
const REPLAY_CONTEXT_HEADER_NAMES = new Set([
  "user-agent", "sec-fetch-dest", "sec-fetch-mode", "sec-fetch-site",
  "sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform"
]);

chrome.webRequest.onBeforeSendHeaders.addListener(
  details => {
    if (details.tabId < 0) {
      return;
    }

    const headers = {};
    let personalApplicationRequest = false;
    try {
      const requestUrl = new URL(details.url);
      personalApplicationRequest = requestUrl.protocol === "https:" && isPersonalApplicationUrl(requestUrl.pathname);
    } catch {}
    for (const header of details.requestHeaders || []) {
      const name = header.name.toLowerCase();
      if (USEFUL_HEADER_NAMES.has(name)
          && (!SENSITIVE_REQUEST_HEADER_NAMES.has(name) || personalApplicationRequest)
          && (!REPLAY_CONTEXT_HEADER_NAMES.has(name) || personalApplicationRequest)
          && (!PERSONAL_ONLY_HEADER_NAMES.has(name) || personalApplicationRequest)) {
        headers[name] = header.value || "";
      }
    }
    const cookie = personalApplicationRequest
      ? (details.requestHeaders || []).find(header => String(header.name).toLowerCase() === "cookie")?.value
      : null;

    const entry = {
      url: details.url,
      method: details.method,
      type: details.type,
      source: "webRequest",
      requestId: details.requestId,
      responseCaptured: false,
      headers,
      requestHeaderNames: personalApplicationRequest
        ? [...new Set((details.requestHeaders || []).map(header => String(header.name).toLowerCase()))].sort()
        : [],
      requestBodyCaptured: false,
      capturedAt: new Date(details.timeStamp).toISOString()
    };

    isRecording(details.tabId).then(recording => {
      if (recording) {
        if (personalApplicationRequest && cookie && String(cookie).length <= 8192) {
          pruneAuthHeaders(details.timeStamp);
          authHeadersByRequest.set(details.requestId, { tabId: details.tabId, url: details.url, headers: { cookie: String(cookie) }, timeStamp: details.timeStamp });
        }
        const requests = recentRequestsByTab.get(details.tabId) || [];
        requests.unshift(entry);
        recentRequestsByTab.set(details.tabId, requests.slice(0, MAX_REQUESTS_PER_TAB));
        upsertCapturedRequest(details.tabId, entry);
      }
    });
  },
  {
    urls: [
      "http://*/*",
      "https://*/*"
    ],
    types: ["xmlhttprequest", "main_frame", "sub_frame"]
  },
  ["requestHeaders", "extraHeaders"]
);

chrome.webRequest.onBeforeRequest.addListener(details => {
  if (details.tabId < 0) return;
  const entry = {
    requestId: details.requestId, url: details.url, method: details.method, type: details.type,
    source: "webRequest", requestBodyCaptured: details.requestBody !== undefined,
    requestBody: normalizeWebRequestBody(details.requestBody), responseCaptured: false,
    capturedAt: new Date(details.timeStamp).toISOString()
  };
  isRecording(details.tabId).then(recording => recording && upsertCapturedRequest(details.tabId, entry));
}, { urls: ["http://*/*", "https://*/*"], types: ["xmlhttprequest", "main_frame", "sub_frame"] }, ["requestBody"]);

chrome.webRequest.onCompleted.addListener(details => {
  if (details.tabId < 0) return;
  updateCapturedRequest(details.tabId, details.requestId, {
    responseStatus: details.statusCode, responseContentType: headerValue(details.responseHeaders, "content-type"),
    responseCaptured: true, responseBodyCaptured: false, responseParseStatus: "body_not_captured"
  });
}, { urls: ["http://*/*", "https://*/*"], types: ["xmlhttprequest", "main_frame", "sub_frame"] }, ["responseHeaders"]);

chrome.webRequest.onErrorOccurred.addListener(details => {
  if (details.tabId < 0) return;
  authHeadersByRequest.delete(details.requestId);
  updateCapturedRequest(details.tabId, details.requestId, {
    responseCaptured: true, responseBodyCaptured: false, responseParseStatus: "network_error"
  });
}, { urls: ["http://*/*", "https://*/*"], types: ["xmlhttprequest", "main_frame", "sub_frame"] });

function headerValue(headers, name) {
  return (headers || []).find(header => String(header.name).toLowerCase() === name)?.value || "";
}

function normalizeWebRequestBody(body) {
  if (!body) return null;
  if (body.formData) return sanitizeStructuredData(Object.fromEntries(Object.entries(body.formData).map(([key, values]) => [key, values.length === 1 ? values[0] : values])));
  if (!body.raw?.length) return null;
  const parts = body.raw.map(part => {
    if (!part.bytes) return "";
    try { return new TextDecoder().decode(part.bytes); } catch { return ""; }
  });
  const text = parts.join("");
  try { return sanitizeStructuredData(JSON.parse(text)); } catch { return text ? { bodyType: "text", size: text.length } : null; }
}

function sanitizeStructuredData(value) {
  if (Array.isArray(value)) return value.map(sanitizeStructuredData);
  if (!value || typeof value !== "object") return value;
  const result = {};
  for (const [key, child] of Object.entries(value)) {
    if (/cookie|authorization|password|passwd|token|secret|credential|captcha|verif(?:y|ication).?code|sms.?code|session.?id/i.test(key)) result[key] = "[redacted]";
    else result[key] = sanitizeStructuredData(child);
  }
  return result;
}

async function updateCapturedRequest(tabId, requestId, updates) {
  if (!(await isRecording(tabId))) return;
  const requests = await getCaptureRequests(tabId);
  const entry = requests.find(item => item.requestId === requestId);
  if (entry) await upsertCapturedRequest(tabId, { ...entry, ...updates });
}

function respondToAsync(sendResponse, operation, onError) {
  let responded = false;
  const reply = value => {
    if (responded) return;
    responded = true;
    try { sendResponse(value); } catch { /* The sender may have closed its message port. */ }
  };
  Promise.resolve().then(operation).then(reply, error => {
    try { reply(onError(error)); }
    catch { reply({ ok: false, message: safeExtensionError(error) }); }
  });
  return true;
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type === "jatManualTargetFocused") {
    const tabId = sender.tab?.id;
    if (Number.isInteger(tabId)) manualTargetFrameByTab.set(tabId, sender.frameId || 0);
    sendResponse({ ok: Number.isInteger(tabId) });
    return false;
  }
  if (message?.type === "syncTencentJobCatalog") {
    return respondToAsync(sendResponse, () => openTencentJobCatalog(sender.tab?.id), error => ({ ok: false, error: error?.message || "无法打开腾讯文档页面" }));
  }
  if (message?.type === "openSiteAndCapture") {
    return respondToAsync(sendResponse, () => openSiteAndCapture(message, sender), error => ({ ok: false, error: error?.message || "无法启动自动采集" }));
  }

  if (message?.type === "startCapture") {
    return respondToAsync(sendResponse, async () => { await startCapture(message.tabId); return { ok: true }; }, error => ({ ok: false, message: safeExtensionError(error) }));
  }

  if (message?.type === "stopCapture") {
    return respondToAsync(sendResponse, async () => ({ ok: true, requests: await stopCapture(message.tabId) }), error => ({ ok: false, message: safeExtensionError(error) }));
  }

  if (message?.type === "getCaptureState") {
    return respondToAsync(sendResponse, () => getCaptureState(message.tabId), error => ({ ok: false, message: safeExtensionError(error) }));
  }

  if (message?.type === "clearCapture") {
    return respondToAsync(sendResponse, async () => { await clearCapture(message.tabId); return { ok: true }; }, error => ({ ok: false, message: safeExtensionError(error) }));
  }

  if (message?.type === "importCapture") {
    return respondToAsync(sendResponse, () => importCapture(message), error => ({ ok: false, message: safeExtensionError(error) }));
  }
  if (message?.type === "autofillCurrentPage") {
    return respondToAsync(sendResponse, () => autofillCurrentPage(message.tabId, message.overwrite), error => ({ ok: false, message: error?.message || "自动填写失败" }));
  }
  if (message?.type === "getResumeProfile") {
    return respondToAsync(sendResponse, () => getResumeProfile(), error => ({ ok: false,
      code: error?.code || (/Failed to fetch|Local helper/i.test(error?.message || "") ? "DASHBOARD_UNAVAILABLE" : "PROFILE_READ_FAILED"),
      message: safeExtensionError(error) }));
  }
  if (message?.type === "checkDashboardConnection") {
    return respondToAsync(sendResponse, () => checkDashboardConnection(), () => ({ ok: false }));
  }
  if (message?.type === "recognizePage") {
    return respondToAsync(sendResponse, () => recognizePage(message.url), () => ({ recognized: false, label: "无法识别当前网页" }));
  }
  if (message?.type === "fillProfileValues") {
    return respondToAsync(sendResponse, () => fillProfileValues(message.tabId, message.values, message.overwrite), error => ({ ok: false, message: safeExtensionError(error) }));
  }
  if (message?.type === "collectPageProfileFields") {
    return respondToAsync(sendResponse, () => collectPageProfileFields(message.tabId), error => ({ ok: false, message: safeExtensionError(error) }));
  }
  if (message?.type === "saveCollectedProfileFields") {
    return respondToAsync(sendResponse, () => saveCollectedProfileFields(message.tabId, message.fields), error => ({ ok: false, message: safeExtensionError(error) }));
  }
  if (message?.type === "jatSemanticFieldMatch") {
    return respondToAsync(sendResponse, () => semanticFieldMatch(message, sender), () => ({ ok: false, matches: [] }));
  }

  if (message?.type === "pageCapturedRequest") {
    const tabId = sender.tab?.id;
    return respondToAsync(sendResponse, async () => { await handlePageCapturedRequest(tabId, message.payload); return { ok: true }; }, error => ({ ok: false, message: safeExtensionError(error) }));
  }

  if (message?.type === "getRecentRequests") {
    sendResponse({
      requests: recentRequestsByTab.get(message.tabId) || []
    });
    return true;
  }

  return false;
});

async function openTencentJobCatalog(dashboardTabId) {
  if (typeof dashboardTabId !== "number") throw new Error("请从本地 Dashboard 页面启动同步");
  const siteUrl = "https://docs.qq.com/smartsheet/DUXJLSnZoTVFhVUVs?tab=tkaHEa&viewId=vKWCWH";
  const tab = await chrome.tabs.create({ url: "about:blank", active: true });
  if (typeof tab.id !== "number") throw new Error("无法打开 Chrome 标签页");
  const tabId = tab.id;
  await chrome.storage.session.set({ [recordingKey(tabId)]: true, [requestsKey(tabId)]: [], [`jobCatalogDashboard:${tabId}`]: dashboardTabId });
  recentRequestsByTab.set(tabId, []);
  captureRevisionByTab.set(tabId, 0);
  const scriptId = `jat-job-catalog-${tabId}`;
  try { await chrome.scripting.unregisterContentScripts({ ids: [scriptId] }); } catch {}
  try { await chrome.scripting.unregisterContentScripts({ ids: [`${scriptId}-main`] }); } catch {}
  await chrome.scripting.registerContentScripts([{ id: scriptId, matches: ["https://docs.qq.com/*"], js: ["content_script.js"], runAt: "document_start", allFrames: true, persistAcrossSessions: false }]);
  await chrome.scripting.registerContentScripts([{ id: `${scriptId}-main`, matches: ["https://docs.qq.com/*"], js: ["page_hook.js"], world: "MAIN", runAt: "document_start", allFrames: true, persistAcrossSessions: false }]);
  await chrome.tabs.update(tabId, { url: siteUrl });
  return { ok: true, captureReady: true };
}

chrome.tabs.onRemoved.addListener(tabId => {
  manualTargetFrameByTab.delete(tabId);
  const timer = autoCaptureTimers.get(tabId);
  if (timer) clearTimeout(timer);
  autoCaptureTimers.delete(tabId);
  captureRevisionByTab.delete(tabId);
  unregisterManualCaptureScripts(tabId);
  for (const [requestId, value] of authHeadersByRequest) if (value.tabId === tabId) authHeadersByRequest.delete(requestId);
  chrome.alarms.clear(intentTimeoutAlarm(tabId));
  chrome.storage.session.get(`autoIntent:${tabId}`).then(values => {
    const intentId = values[`autoIntent:${tabId}`];
    if (intentId) notifyDashboard(tabId, { ok: false, uploaded: false, intentId, status: "需要处理", message: "官网标签页已关闭，投递意图仍已保存；可重新打开个人投递记录页后用插件手动捕获。" });
  }).catch(() => {});
  chrome.storage.session.remove([autoCaptureKey(tabId), autoSessionKey(tabId), autoDashboardKey(tabId), recordingKey(tabId), requestsKey(tabId), `autoIntent:${tabId}`]);
  chrome.scripting.unregisterContentScripts({ ids: [autoCaptureScriptId(tabId)] }).catch(() => {});
});

chrome.alarms.onAlarm.addListener(alarm => {
  if (!alarm.name.startsWith("jat-intent-timeout:")) return;
  const tabId = Number(alarm.name.slice("jat-intent-timeout:".length));
  if (!Number.isInteger(tabId)) return;
  isAutoCapture(tabId).then(active => {
    if (active) notifyDashboard(tabId, { ok: false, uploaded: false, status: "需要处理", message: "暂未检测到个人投递记录接口响应。请继续进入官网个人投递记录页，或使用扩展弹窗手动捕获；本次跟踪仍在运行。" });
  }).catch(() => {});
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status === "complete") {
    injectAutoCaptureForNavigation(tabId).catch(() => {});
  }
});

async function openSiteAndCapture(message, sender) {
  const sourceUrl = new URL(sender.url || "");
  if (sourceUrl.protocol !== "http:" || !["127.0.0.1", "localhost"].includes(sourceUrl.hostname)) {
    throw new Error("请从本地 Tracker 页面启动");
  }

  const siteUrl = new URL(String(message.siteUrl || ""));
  const requestedCompanyKey = String(message.company || "").trim().toLowerCase();
  const catalog = await loadCatalog();
  const detectedCompany = detectCompany(siteUrl, catalog);
  const companyKey = requestedCompanyKey || detectedCompany?.company || companyFromHost(siteUrl).company;
  const catalogCompany = (catalog.companies || []).find(company => company.key === companyKey);
  if (siteUrl.protocol !== "https:" || !companyKey || (detectedCompany?.company && detectedCompany.company !== companyKey)) {
    throw new Error("招聘网站信息无法确认");
  }
  // Shared ATS domains identify a provider but not the employer. The local
  // Dashboard row is the binding authority for this tab's capture company.
  const detectedProvider = detectedCompany?.provider || null;
  const companyInfo = {
    company: companyKey,
    label: catalogCompany?.label || detectedCompany?.label || companyFromHost(siteUrl).label,
    provider: detectedProvider || (catalogCompany?.provider === "custom" ? null : catalogCompany?.provider) || null,
    mode: catalogCompany?.progress?.mode || detectedCompany?.mode || "capture"
  };

  const tab = await chrome.tabs.create({ url: "about:blank", active: true });
  const tabId = tab.id;
  if (typeof tabId !== "number") throw new Error("无法打开 Chrome 标签页");

  await chrome.storage.session.set({
    [autoCaptureKey(tabId)]: true,
    [autoSessionKey(tabId)]: {
      company: companyKey,
      companyLabel: companyInfo.label,
      provider: companyInfo.provider,
      mode: companyInfo.mode,
      siteUrl: siteUrl.origin
    },
    [autoDashboardKey(tabId)]: sender.tab.id,
    [`autoIntent:${tabId}`]: String(message.intentId || ""),
    [recordingKey(tabId)]: true,
    [requestsKey(tabId)]: []
  });
  if (message.intentId) chrome.alarms.create(intentTimeoutAlarm(tabId), { delayInMinutes: AUTO_CAPTURE_TIMEOUT_MINUTES });
  recentRequestsByTab.set(tabId, []);
  captureRevisionByTab.set(tabId, 0);
  const scriptId = autoCaptureScriptId(tabId);
  let captureReady = true;
  try {
    await chrome.scripting.unregisterContentScripts({ ids: [scriptId] });
  } catch {}
  try {
    await chrome.scripting.registerContentScripts([{
      id: scriptId,
      matches: captureMatchesForCompany(companyKey, catalog, siteUrl.hostname),
      js: ["content_script.js"],
      runAt: "document_start",
      allFrames: true,
      persistAcrossSessions: false
    }]);
  } catch {
    captureReady = false;
    await queueDiagnostic(tabId, "LISTENER_FAILED", siteUrl.href);
  }
  await chrome.tabs.update(tabId, { url: siteUrl.href });
  return { ok: true, tabId, captureReady };
}

function captureMatchesForCompany(companyKey, catalog, initialHost) {
  const company = (catalog.companies || []).find(item => item.key === companyKey);
  const domains = new Set(company?.domains || []);
  if (initialHost) domains.add(initialHost);
  const provider = (catalog.providers || []).find(item => item.key === company?.provider);
  for (const domain of provider?.domains || []) domains.add(domain);
  return [...domains].map(domain => `https://*.${domain}/*`).concat([...domains].map(domain => `https://${domain}/*`));
}

async function injectAutoCaptureForNavigation(tabId) {
  if (!(await isAutoCapture(tabId))) return;
  const tab = await chrome.tabs.get(tabId);
  if (!tab.url) return;
  let url;
  try { url = new URL(tab.url); } catch { return; }
  if (url.protocol !== "https:") return;
  const values = await chrome.storage.session.get(autoSessionKey(tabId));
  const session = values[autoSessionKey(tabId)];
  if (!session?.company) return;
  const catalog = await loadCatalog();
  const detected = detectCompany(url, catalog);
  const expectedCompany = (catalog.companies || []).find(item => item.key === session.company);
  if (detected?.company && detected.company !== session.company) return;
  const originalHost = (() => { try { return new URL(session.siteUrl).hostname; } catch { return ""; } })();
  const knownDomain = (expectedCompany?.domains || []).some(domain => url.hostname === domain || url.hostname.endsWith(`.${domain}`));
  const providerDomain = (catalog.providers || []).find(item => item.key === expectedCompany?.provider)?.domains || [];
  const knownProvider = providerDomain.some(domain => url.hostname === domain || url.hostname.endsWith(`.${domain}`));
  if (!detected && !knownDomain && !knownProvider && url.hostname !== originalHost) return;
  try { await injectCaptureScripts(tabId); } catch {}
}

async function injectCaptureScripts(tabId) {
  const target = { tabId, allFrames: true };
  await chrome.scripting.executeScript({ target, files: ["content_script.js"] });
  await chrome.scripting.executeScript({ target, world: "MAIN", files: ["page_hook.js"] });
}

async function startCapture(tabId) {
  await chrome.storage.session.set({
    [recordingKey(tabId)]: true,
    [requestsKey(tabId)]: []
  });
  recentRequestsByTab.set(tabId, []);
  captureRevisionByTab.set(tabId, 0);
  try {
    await registerManualCaptureScripts(tabId);
    await injectCaptureScripts(tabId);
  } catch {
    await queueDiagnostic(tabId, "LISTENER_FAILED");
  }
}

async function registerManualCaptureScripts(tabId) {
  const tab = await chrome.tabs.get(tabId);
  const pageUrl = new URL(String(tab.url || ""));
  if (!new Set(["https:", "http:"]).has(pageUrl.protocol)) {
    throw new Error("Capture requires a regular HTTP(S) page");
  }
  const scriptId = manualCaptureScriptId(tabId);
  try { await chrome.scripting.unregisterContentScripts({ ids: [scriptId, `${scriptId}-main`] }); } catch {}
  const matches = [`${pageUrl.protocol}//${pageUrl.hostname}/*`];
  await chrome.scripting.registerContentScripts([{
    id: scriptId,
    matches,
    js: ["content_script.js"],
    runAt: "document_start",
    allFrames: true,
    persistAcrossSessions: false
  }]);
  await chrome.scripting.registerContentScripts([{
    id: `${scriptId}-main`,
    matches,
    js: ["page_hook.js"],
    world: "MAIN",
    runAt: "document_start",
    allFrames: true,
    persistAcrossSessions: false
  }]);
}

function manualCaptureScriptId(tabId) {
  return `jat-manual-capture-${tabId}`;
}

async function unregisterManualCaptureScripts(tabId) {
  const id = manualCaptureScriptId(tabId);
  await chrome.scripting.unregisterContentScripts({ ids: [id, `${id}-main`] }).catch(() => {});
}

async function stopCapture(tabId) {
  const pendingWrite = captureWriteQueues.get(tabId);
  if (pendingWrite) await pendingWrite.catch(() => {});
  const requests = await getCaptureRequests(tabId);
  await chrome.storage.session.remove(recordingKey(tabId));
  await unregisterManualCaptureScripts(tabId);
  clearAuthHeadersForTab(tabId);
  return requests;
}

async function clearCapture(tabId) {
  await chrome.storage.session.remove([recordingKey(tabId), requestsKey(tabId)]);
  await unregisterManualCaptureScripts(tabId);
  recentRequestsByTab.delete(tabId);
  captureRevisionByTab.delete(tabId);
  clearAuthHeadersForTab(tabId);
}

function clearAuthHeadersForTab(tabId) {
  for (const [requestId, value] of authHeadersByRequest) if (value.tabId === tabId) authHeadersByRequest.delete(requestId);
}

async function getCaptureState(tabId) {
  const values = await chrome.storage.session.get(autoCaptureKey(tabId));
  return {
    recording: await isRecording(tabId),
    automatic: values[autoCaptureKey(tabId)] === true,
    requests: await getCaptureRequests(tabId)
  };
}

async function handlePageCapturedRequest(tabId, payload) {
  if (typeof tabId !== "number" || !(await isRecording(tabId))) {
    return;
  }

  const correlation = await correlatePageHookRequest(tabId, payload);
  const pageHeaders = payload?.headers && typeof payload.headers === "object" ? payload.headers : {};
  await upsertCapturedRequest(tabId, {
    url: payload?.url || "",
    method: payload?.method || "GET",
    type: payload?.type || "page",
    captureKind: payload?.captureKind || "",
    source: correlation ? "page_hook+webRequest" : "page_hook",
    captureId: payload?.captureId || crypto.randomUUID(),
    ...(correlation ? { requestId: correlation.requestId, correlationId: `webRequest:${correlation.requestId}` } : {}),
    headers: { ...(correlation?.headers || {}), ...pageHeaders },
    requestHeaderNames: correlation?.requestHeaderNames || Object.keys(pageHeaders).map(name => name.toLowerCase()).sort(),
    requestBody: payload?.body === undefined ? null : sanitizeStructuredData(payload.body),
    requestBodyCaptured: payload?.bodyCaptured === true,
    responseStatus: payload?.responseStatus === undefined ? null : payload.responseStatus,
    responseContentType: payload?.responseContentType || "",
    responseJson: payload?.responseJson === undefined ? null : sanitizeStructuredData(payload.responseJson),
    responseCaptured: true,
    responseBodyCaptured: payload?.responseBodyCaptured === true,
    responseBodySize: Number.isFinite(Number(payload?.responseBodySize)) ? Number(payload.responseBodySize) : null,
    responseParseStatus: payload?.responseParseStatus || "",
    capturedAt: payload?.capturedAt || new Date().toISOString()
  });
  const catalogValues = await chrome.storage.session.get(`jobCatalogDashboard:${tabId}`);
  if (typeof catalogValues[`jobCatalogDashboard:${tabId}`] === "number") {
    const existing = autoCaptureTimers.get(tabId);
    if (existing) clearTimeout(existing);
    autoCaptureTimers.set(tabId, setTimeout(() => deliverJobCatalogCapture(tabId).catch(() => {}), 5000));
    return;
  }
  if (await isAutoCapture(tabId) && isRelevantAutoCaptureResponse(payload)) {
    notifyDashboard(tabId, { ok: true, uploaded: false, status: "待确认", message: "已捕获个人投递接口响应，正在验证记录并尝试写入本地数据库。" }).catch(() => {});
    scheduleAutoCaptureImport(tabId);
  }
}

async function correlatePageHookRequest(tabId, payload) {
  let parsedUrl;
  try { parsedUrl = new URL(String(payload?.url || "")); } catch { return null; }
  if (parsedUrl.protocol !== "https:" || !isPersonalApplicationUrl(parsedUrl.pathname)) return null;
  const pageTime = Date.parse(String(payload?.capturedAt || ""));
  if (!Number.isFinite(pageTime)) return null;
  const method = String(payload?.method || "GET").toUpperCase();
  const pageBody = payload?.body;
  const pageHasBody = pageBody !== null && pageBody !== undefined;
  if (pageHasBody && containsRedactedValue(pageBody)) return null;
  const pendingWrite = captureWriteQueues.get(tabId);
  if (pendingWrite) await pendingWrite.catch(() => {});
  const requests = await getCaptureRequests(tabId);
  const matches = requests.filter(request => {
    if (request?.source !== "webRequest" || !request.requestId || request.url !== parsedUrl.href
        || String(request.method || "GET").toUpperCase() !== method) return false;
    const webTime = Date.parse(String(request.capturedAt || ""));
    if (!Number.isFinite(webTime) || Math.abs(pageTime - webTime) > 10_000) return false;
    const webBody = request.requestBody;
    const webHasBody = webBody !== null && webBody !== undefined;
    if (pageHasBody !== webHasBody) return false;
    if (webHasBody && containsRedactedValue(webBody)) return false;
    if (pageHasBody && stableJson(pageBody) !== stableJson(webBody)) return false;
    return true;
  });
  if (matches.length !== 1) return null;
  const matched = matches[0];
  const transientHeaders = authHeadersByRequest.get(matched.requestId);
  authHeadersByRequest.delete(matched.requestId);
  return {
    ...matched,
    headers: { ...(matched.headers || {}), ...(transientHeaders?.tabId === tabId && transientHeaders.url === matched.url ? transientHeaders.headers : {}) },
  };
}

function pruneAuthHeaders(now = Date.now()) {
  for (const [requestId, value] of authHeadersByRequest) {
    if (now - Number(value.timeStamp || 0) > 600_000) authHeadersByRequest.delete(requestId);
  }
  while (authHeadersByRequest.size > MAX_REQUESTS_PER_TAB * 4) {
    authHeadersByRequest.delete(authHeadersByRequest.keys().next().value);
  }
}

function containsRedactedValue(value) {
  if (value === "[redacted]") return true;
  if (Array.isArray(value)) return value.some(containsRedactedValue);
  if (!value || typeof value !== "object") return false;
  return Object.values(value).some(containsRedactedValue);
}

function stableJson(value) {
  if (Array.isArray(value)) return `[${value.map(stableJson).join(",")}]`;
  if (!value || typeof value !== "object") return JSON.stringify(value);
  return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${stableJson(value[key])}`).join(",")}}`;
}

async function deliverJobCatalogCapture(tabId) {
  const requests = await getCaptureRequests(tabId);
  const values = await chrome.storage.session.get(`jobCatalogDashboard:${tabId}`);
  const dashboardId = values[`jobCatalogDashboard:${tabId}`];
  if (typeof dashboardId !== "number") return;
  if (!requests.length) {
    await chrome.tabs.sendMessage(dashboardId, { type: "jobCatalogCaptureReady", payload: { requests: [] } });
    await chrome.storage.session.remove(`jobCatalogDashboard:${tabId}`);
    return;
  }
  const jobCatalogRequests = requests.filter(isJobCatalogCaptureRequest);
  await chrome.tabs.sendMessage(dashboardId, { type: "jobCatalogCaptureReady", payload: { pageUrl: "https://docs.qq.com/smartsheet/DUXJLSnZoTVFhVUVs?tab=tkaHEa&viewId=vKWCWH", capturedAt: new Date().toISOString(), requests: jobCatalogRequests.map(request => ({ url: request.url, method: request.method, type: request.type, responseStatus: request.responseStatus, responseContentType: request.responseContentType, responseJson: request.responseJson })) } });
  await chrome.storage.session.remove([recordingKey(tabId), requestsKey(tabId), `jobCatalogDashboard:${tabId}`]);
}

function isJobCatalogCaptureRequest(request) {
  try {
    const url = new URL(String(request?.url || ""));
    return url.hostname === "docs.qq.com" && (
      url.pathname === "/dop-api/get/sheet"
      || url.pathname === "/dop-api/opendoc"
      || url.hash === "#job-catalog-grid"
    );
  } catch {
    return false;
  }
}

function isRelevantAutoCaptureResponse(payload) {
  const status = Number(payload?.responseStatus || 0);
  if (status && (status < 200 || status >= 300)) return false;
  if (["empty", "unavailable", "network_error"].includes(payload?.responseParseStatus)) return false;
  let path = "";
  try { path = new URL(payload.url || "").pathname.toLowerCase(); } catch {}
  return isPersonalApplicationUrl(path);
}

function isPersonalApplicationUrl(value) {
  let path = String(value || "").toLowerCase();
  try { path = new URL(path).pathname.toLowerCase(); } catch {}
  if (/recommend|position\/list|job\/list|hotjob|login|captcha|search\/(?:position|job|recommend)/.test(path)) return false;
  if (/\/application\/applies(?:\/|$)/.test(path)) return true;
  return /my.?apply|personal[-_/]?center.*applications?|(?:apply|application|deliver|delivery).*(?:record|list|query|find|process)|(?:record|list|query|find|process).*(?:apply|application|deliver)/.test(path);
}

function scheduleAutoCaptureImport(tabId, delay = AUTO_CAPTURE_IDLE_MS) {
  const existing = autoCaptureTimers.get(tabId);
  if (existing) clearTimeout(existing);
  const timer = setTimeout(() => {
    autoCaptureTimers.delete(tabId);
    autoImportCapture(tabId).catch(() => {});
  }, delay);
  autoCaptureTimers.set(tabId, timer);
}

async function autoImportCapture(tabId) {
  if (autoCaptureImports.has(tabId) || !(await isAutoCapture(tabId))) return;
  autoCaptureImports.add(tabId);
  try {
    await waitForCaptureQuiet(tabId, { quietMs: 900, minimumMs: 300, maximumMs: 2500 });
    const requests = await getCaptureRequests(tabId);
    if (!requests.length) return;
    const attempted = new Set(requests.map(captureRequestIdentity));
    const tab = await chrome.tabs.get(tabId);
    const result = await importCapture({
      tabId,
      pageUrl: tab.url || "",
      automatic: true
    });
    await notifyDashboard(tabId, result);
    if (result.ok) {
      chrome.alarms.clear(intentTimeoutAlarm(tabId));
      const timer = autoCaptureTimers.get(tabId);
      if (timer) clearTimeout(timer);
      autoCaptureTimers.delete(tabId);
      await chrome.storage.session.remove([autoCaptureKey(tabId), autoSessionKey(tabId), recordingKey(tabId), requestsKey(tabId), `autoIntent:${tabId}`]);
      await chrome.scripting.unregisterContentScripts({ ids: [autoCaptureScriptId(tabId)] }).catch(() => {});
    }
    if (await isAutoCapture(tabId)) {
      const remaining = await getCaptureRequests(tabId);
      if (remaining.some(request => !attempted.has(captureRequestIdentity(request)))) {
        scheduleAutoCaptureImport(tabId);
      }
    }
  } catch (error) {
    if (await isAutoCapture(tabId)) {
      await notifyDashboard(tabId, {
        ok: false,
        uploaded: false,
        status: "需要处理",
        message: "自动采集暂时无法提交，请确认本地助手是否运行。"
      });
      scheduleAutoCaptureImport(tabId, AUTO_CAPTURE_RETRY_MS);
    }
  } finally {
    autoCaptureImports.delete(tabId);
  }
}

async function notifyDashboard(tabId, result) {
  const values = await chrome.storage.session.get(autoDashboardKey(tabId));
  const associatedTabId = values[autoDashboardKey(tabId)];
  const dashboards = typeof associatedTabId === "number"
    ? [{ id: associatedTabId }]
    : await chrome.tabs.query({ url: ["http://127.0.0.1/*", "http://localhost/*"] });
  for (const dashboard of dashboards) {
    if (typeof dashboard.id !== "number") continue;
    try {
      await chrome.tabs.sendMessage(dashboard.id, {
        type: "autoCaptureFinished",
        uploaded: result.uploaded === true,
        ok: result.ok === true,
        intentId: result.intentId || (await chrome.storage.session.get(`autoIntent:${tabId}`))[`autoIntent:${tabId}`] || "",
        status: result.status || (result.ok ? "已记录" : result.uploaded ? "需要处理" : "待确认"),
        tabId,
        message: result.message || "正在尝试更新投递进度"
      });
    } catch {
      // A dashboard tab may close or reload while the capture is running.
    }
  }
}

async function isRecording(tabId) {
  const values = await chrome.storage.session.get(recordingKey(tabId));
  return values[recordingKey(tabId)] === true;
}

async function isAutoCapture(tabId) {
  const values = await chrome.storage.session.get(autoCaptureKey(tabId));
  return values[autoCaptureKey(tabId)] === true;
}

async function getCaptureRequests(tabId) {
  const values = await chrome.storage.session.get(requestsKey(tabId));
  return values[requestsKey(tabId)] || [];
}

async function setCaptureRequests(tabId, requests) {
  if (requests.length > MAX_REQUESTS_PER_TAB) await queueDiagnostic(tabId, "BUFFER_TRUNCATED");
  await chrome.storage.session.set({
    [requestsKey(tabId)]: requests.slice(0, MAX_REQUESTS_PER_TAB)
  });
}

async function collectBrowserSession(capture) {
  const pageUrl = safeUrl(capture?.pageUrl);
  const requests = Array.isArray(capture?.requests) ? capture.requests : [];
  const baseDiagnostics = { cookieCount: 0, cookieNames: [], endpointHost: "", sameHost: null, status: "no_candidate" };
  if (!pageUrl) return { diagnostics: { ...baseDiagnostics, status: "invalid_page_url" } };
  if (typeof chrome.cookies?.getAll !== "function") {
    return { diagnostics: { ...baseDiagnostics, status: "cookies_api_unavailable" } };
  }

  const candidateUrls = [...new Set(requests
    .filter(request => ["page_hook", "page_hook+webRequest"].includes(request?.captureSource)
      && request.responseParseStatus === "json"
      && request.responseJson !== null
      && isPersonalApplicationUrl(safeUrl(request.url)?.pathname || ""))
    .map(request => safeUrl(request.url))
    .filter(url => url && url.protocol === "https:" && url.hostname === pageUrl.hostname)
    .map(url => url.href))];
  let lastDiagnostics = baseDiagnostics;

  for (const endpoint of candidateUrls) {
    const request = requests.find(item => item?.url === endpoint
      && ["page_hook", "page_hook+webRequest"].includes(item?.captureSource)
      && item.responseParseStatus === "json");
    const capturedHeaders = request?.requestHeaders && typeof request.requestHeaders === "object"
      ? request.requestHeaders
      : {};
    const authHeaders = Object.fromEntries(Object.entries(capturedHeaders)
      .filter(([name, value]) => ["cookie", "authorization", "ajsessionid", "csrftoken", "x-csrf", "x-csrf-token", "x-xsrf-token"]
        .includes(String(name).toLowerCase()) && typeof value === "string" && value.trim()));
    const endpointUrl = new URL(endpoint);
    if (Object.keys(authHeaders).length) {
      const cookieNames = String(authHeaders.cookie || "").split(";")
        .map(pair => pair.split("=", 1)[0].trim()).filter(Boolean).sort();
      const diagnostics = {
        cookieCount: cookieNames.length,
        cookieNames,
        endpointHost: endpointUrl.hostname,
        sameHost: endpointUrl.hostname === pageUrl.hostname,
        status: "session_imported",
        source: "captured_request"
      };
      return {
        sessionPayload: {
          company: capture.company,
          company_label: capture.companyLabel,
          enabled: true,
          mode: "auto",
          base_url: endpointUrl.origin,
          headers: authHeaders,
          headers_complete: false
        },
        diagnostics
      };
    }
    try {
      const cookies = await chrome.cookies.getAll({ url: endpoint });
      const validCookies = (Array.isArray(cookies) ? cookies : [])
        .filter(cookie => typeof cookie?.name === "string" && cookie.name && typeof cookie.value === "string")
        .filter(cookie => !/[;\r\n]/.test(cookie.name) && !/[;\r\n]/.test(cookie.value));
      const cookieHeader = validCookies.map(cookie => `${cookie.name}=${cookie.value}`).join("; ");
      const cookieNames = [...new Set(validCookies.map(cookie => cookie.name))].sort();
      const endpointUrl = new URL(endpoint);
      const diagnostics = {
        cookieCount: validCookies.length,
        cookieNames,
        endpointHost: endpointUrl.hostname,
        sameHost: endpointUrl.hostname === pageUrl.hostname,
        status: validCookies.length ? "cookies_found" : "no_cookies",
        source: "chrome.cookies"
      };
      lastDiagnostics = diagnostics;
      if (!cookieHeader || cookieHeader.length > 8192) {
        if (cookieHeader.length > 8192) lastDiagnostics = { ...diagnostics, status: "cookie_header_too_large" };
        continue;
      }
      const sessionPayload = {
        company: capture.company,
        company_label: capture.companyLabel,
        enabled: true,
        mode: "auto",
        base_url: endpointUrl.origin,
        headers: { cookie: cookieHeader },
        headers_complete: false
      };
      return { sessionPayload, diagnostics: { ...diagnostics, status: "session_imported" } };
    } catch {
      // Cookie values stay inside the extension and are never included in diagnostics.
      const endpointUrl = safeUrl(endpoint);
      lastDiagnostics = {
        ...baseDiagnostics,
        endpointHost: endpointUrl?.hostname || "",
        sameHost: endpointUrl?.hostname === pageUrl.hostname,
        status: "cookies_read_failed"
      };
    }
  }
  return { diagnostics: candidateUrls.length ? lastDiagnostics : baseDiagnostics };
}

function stripCaptureCredentials(capture) {
  const sensitiveHeaders = new Set([
    "cookie", "authorization", "ajsessionid", "csrftoken", "x-csrf", "x-csrf-token", "x-xsrf-token",
    "x-appkey", "x-channel", "x-usertype"
  ]);
  for (const request of Array.isArray(capture?.requests) ? capture.requests : []) {
    if (!request || typeof request !== "object") continue;
    const headers = request.requestHeaders;
    if (!headers || typeof headers !== "object") continue;
    let removed = false;
    for (const name of Object.keys(headers)) {
      if (sensitiveHeaders.has(name.toLowerCase())) {
        delete headers[name];
        removed = true;
      }
    }
    if (removed) request.requestHeadersComplete = false;
  }
}

function safeUrl(value) {
  try { return new URL(String(value || "")); } catch { return null; }
}

async function importCapture(message) {
  const tabId = message.tabId;
  const pageUrl = message.pageUrl || "";
  const helperUrl = DEFAULT_HELPER_URL;
  if (typeof tabId !== "number" || !pageUrl || !helperUrl) {
    return { ok: false, message: "捕获/导入链路不可用，请启动本地助手并重新捕获", isWarning: true };
  }

  await setImportState(tabId, {
    state: "processing",
    message: "处理中",
    isWarning: false,
    automatic: message.automatic === true,
    startedAt: new Date().toISOString()
  });
  let failureStage = "capture_build";
  if (!message.automatic) {
    await waitForCaptureQuiet(tabId, { quietMs: 1000, minimumMs: 1000, maximumMs: 8000 });
    await chrome.storage.session.remove(recordingKey(tabId));
  }

  try {
    const capture = await buildCapture(tabId, pageUrl);
    const browserSession = await collectBrowserSession(capture);
    stripCaptureCredentials(capture);
    let browserSessionImportFailed = false;
    capture.browserSessionDiagnostics = browserSession?.diagnostics || {
      cookieCount: 0,
      cookieNames: [],
      endpointHost: "",
      sameHost: null
    };
    failureStage = "helper_check";
    await verifyHelperAndDashboard(helperUrl, tabId);
    failureStage = "helper_token";
    const token = await requestHelperToken(helperUrl);
    if (browserSession?.sessionPayload) {
      failureStage = "helper_session_import";
      const sessionResponse = await fetch(`${helperUrl}/import-session`, {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-job-application-tracker-token": token,
          "x-jat-protocol-version": "2"
        },
        body: JSON.stringify(browserSession.sessionPayload)
      });
      if (!sessionResponse.ok) {
        browserSessionImportFailed = true;
        capture.browserSessionDiagnostics = { ...capture.browserSessionDiagnostics, status: "session_import_failed" };
      }
    }
    let response;
    failureStage = "helper_import";
    try {
      response = await fetch(`${helperUrl}/import-capture`, {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-job-application-tracker-token": token,
          "x-jat-protocol-version": "2"
        },
        body: JSON.stringify(capture)
      });
    } catch (error) {
      failureStage = "helper_network";
      throw error;
    }
    const result = await readJsonResponse(response);
    if (response.status === 401) await queueDiagnostic(tabId, "HELPER_AUTH_REJECTED", pageUrl);
    const accepted = response.ok && result.ok;
    const ok = accepted && isSuccessfulImportStatus(result.summary?.status)
      && result.summary?.database_written === true
      && !["partial", "failed"].includes(result.summary?.diagnostics_status)
      && (!result.summary?.intent_status || result.summary.intent_status === "已记录");
    const emptyVerified = accepted && result.summary?.status === "empty";
    const applicationsFound = Number(result.summary?.applications_found || 0);
    const databaseRowsWritten = Number(result.summary?.database_rows_written || 0);
    const messageText = result.summary?.intent_detail || (accepted
      ? applicationsFound > 0
        ? `解析出 ${applicationsFound} 条候选记录；数据库确认写入 ${databaseRowsWritten} 条。${result.summary?.message || ""}${result.summary?.diagnostics_saved === false ? "（诊断日志未能保存）" : ""}`
        : `${result.summary?.message || (ok ? "数据库已更新" : "本地已接收，但数据库或会话处理未成功")}${result.summary?.diagnostics_saved === false ? "（诊断日志未能保存）" : ""}`
      : response.status === 401 ? "本地助手拒绝连接凭据，请重新连接本地助手"
        : response.status >= 400
          ? `本地助手已收到捕获，但导入失败（HTTP ${response.status}）；诊断编号 ${result.diagnostics_id || "未提供"}`
          : "捕获/导入链路不可用，请查看本机诊断并确认本地助手运行");
    const cookieStatus = capture.browserSessionDiagnostics?.status;
    const cookieHint = cookieStatus === "no_cookies"
      ? "Chrome 未返回适用于该投递接口的 Cookie。"
      : cookieStatus === "cookies_read_failed" || cookieStatus === "cookies_api_unavailable"
        ? "扩展未能读取该官网 Cookie；请确认扩展已重新加载并授予 Cookie 权限。"
        : cookieStatus === "cookie_header_too_large"
          ? "该官网 Cookie 总长度超出本地会话限制。"
          : "";
    const finalMessageText = [
      browserSessionImportFailed ? "浏览器 Cookie 未能写入本机会话配置。" : "",
      cookieHint,
      messageText
    ].filter(Boolean).join(" ");
    const isWarning = !ok || result.summary?.diagnostics_saved === false
      || ["warning", "partial", "failed"].includes(result.summary?.diagnostics_status);
    if (ok) {
      if (message.automatic) {
        await removeCapturedRequests(tabId, capture.requests || []);
      } else {
        await clearCapture(tabId);
      }
    }
    if (accepted) await acknowledgeDiagnostics(capture.diagnostics || []);
    const state = {
      state: ok ? "success" : emptyVerified ? "awaiting" : "error",
      message: emptyVerified ? "已验证官网个人投递接口返回空记录；历史保持不变，可稍后重试同步。" : finalMessageText,
      isWarning: isWarning && !emptyVerified,
      uploaded: accepted,
      status: result.summary?.intent_status || (ok ? "已记录" : emptyVerified ? "待确认" : "需要处理"),
      automatic: message.automatic === true,
      finishedAt: new Date().toISOString()
    };
    await setImportState(tabId, state);
    if (!message.automatic) await notifyDashboard(tabId, state);
    if (ok && !message.automatic && await isAutoCapture(tabId)) {
      chrome.alarms.clear(intentTimeoutAlarm(tabId));
      await chrome.storage.session.remove([autoCaptureKey(tabId), autoSessionKey(tabId), autoIntentKey(tabId), recordingKey(tabId), requestsKey(tabId)]);
      await chrome.scripting.unregisterContentScripts({ ids: [autoCaptureScriptId(tabId)] }).catch(() => {});
    }
    return { ok, ...state };
  } catch (error) {
    const explicitCompatibilityError = error?.message?.includes("旧版")
      || error?.message?.includes("不同数据库")
      || error?.message?.includes("先打开 Tracker Dashboard");
    const failureCode = explicitCompatibilityError ? "HELPER_COMPATIBILITY_FAILED" : ({
      capture_build: "CAPTURE_BUILD_FAILED",
      helper_check: "HELPER_CHECK_FAILED",
      helper_token: "HELPER_TOKEN_FAILED",
      helper_network: "HELPER_UNREACHABLE",
      helper_import: "HELPER_IMPORT_FAILED"
    }[failureStage] || "CAPTURE_PIPELINE_FAILED");
    if (!explicitCompatibilityError) await queueDiagnostic(tabId, failureCode, pageUrl);
    const failureMessages = {
      capture_build: "捕获数据生成失败；请求已保留，请查看诊断日志",
      helper_check: "本地助手检查失败；请求已保留，请查看诊断日志",
      helper_token: "本地助手认证失败；请求已保留，请查看诊断日志",
      helper_network: "无法连接本地助手；请求已保留，请确认助手运行状态",
      helper_import: "本地助手导入失败；请求已保留，请查看诊断日志"
    };
    const state = {
      state: "error",
      message: explicitCompatibilityError
        ? error.message
        : failureMessages[failureStage] || "捕获/导入失败；请求已保留，请查看诊断日志",
      isWarning: true,
      uploaded: false,
      automatic: message.automatic === true,
      finishedAt: new Date().toISOString()
    };
    await setImportState(tabId, state);
    return { ok: false, ...state };
  }
}

async function removeCapturedRequests(tabId, capturedRequests) {
  const captured = new Set(capturedRequests.map(captureRequestIdentity));
  const current = await getCaptureRequests(tabId);
  await setCaptureRequests(tabId, current.filter(request => !captured.has(captureRequestIdentity(request))));
}

function captureRequestIdentity(request) {
  return request.requestId ? `webRequest:${request.requestId}`
    : request.captureId ? `page_hook:${request.captureId}`
      : `${requestKey(request)}\u0000${request.capturedAt || ""}`;
}

async function requestHelperToken(helperUrl) {
  const response = await fetch(`${helperUrl}/extension-token`);
  const result = await readJsonResponse(response);
  if (!response.ok || !result.token) {
    throw new Error("Local helper did not provide an extension token");
  }
  return result.token;
}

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

async function checkDashboardConnection() {
  const response = await fetch(`${DEFAULT_HELPER_URL}/health`);
  const result = await readJsonResponse(response);
  return { ok: response.ok && result.protocol_version === 2 };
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
    await chrome.scripting.executeScript({ target, files: ["lib/profile_taxonomy.js", "autofill_content.js"] });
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

function safeExtensionError(error) {
  const message = String(error?.message || "读取资料失败");
  return message.includes("Failed to fetch") ? "无法连接本地 Dashboard。请确认 Dashboard 正在运行。" : message.slice(0, 240);
}

async function verifyHelperAndDashboard(helperUrl, captureTabId) {
  const helperResponse = await fetch(`${helperUrl}/health`);
  const helper = await readJsonResponse(helperResponse);
  if (!helperResponse.ok || helper.protocol_version !== 2 || !helper.database) {
    throw new Error("检测到旧版或不兼容的本地助手，请停止旧助手并升级后重试");
  }
  const tabValues = await chrome.storage.session.get(autoDashboardKey(captureTabId));
  const dashboardId = tabValues[autoDashboardKey(captureTabId)];
  const candidates = [];
  if (typeof dashboardId === "number") {
    try { candidates.push(await chrome.tabs.get(dashboardId)); } catch {}
  }
  if (!candidates.length) {
    candidates.push(...await chrome.tabs.query({ url: ["http://127.0.0.1/*", "http://localhost/*"] }));
  }
  const dashboardDatabases = [];
  for (const candidate of candidates) {
    if (!candidate.url) continue;
    try {
      const response = await fetch(new URL("/api/config", candidate.url).href);
      const config = await readJsonResponse(response);
      if (response.ok && config.database) {
        dashboardDatabases.push(config.database);
      }
    } catch {}
  }
  if (!dashboardDatabases.length) {
    throw new Error("请先打开 Tracker Dashboard，才能确认投递数据将写入 Dashboard 正在读取的数据库");
  }
  if (!dashboardDatabases.some(path => normalizeLocalPath(path) === normalizeLocalPath(helper.database))) {
    throw new Error("本地助手和 Dashboard 使用不同数据库，请用同一数据库路径重新启动后重试");
  }
}

function normalizeLocalPath(value) {
  return String(value || "").replaceAll("\\", "/").replace(/\/+$/, "").toLocaleLowerCase();
}

async function buildCapture(tabId, pageUrl) {
  const tabUrl = new URL(pageUrl);
  const catalog = await loadCatalog();
  const detectedCompany = detectCompany(tabUrl, catalog);
  const autoSessionValues = await chrome.storage.session.get(autoSessionKey(tabId));
  const autoSession = autoSessionValues[autoSessionKey(tabId)];
  let companyInfo;
  if (autoSession?.company) {
    companyInfo = {
      company: autoSession.company,
      label: autoSession.companyLabel || detectedCompany?.label || companyFromHost(tabUrl).label,
      provider: autoSession.provider || detectedCompany?.provider || null,
      mode: autoSession.mode || detectedCompany?.mode || "capture"
    };
  } else if (detectedCompany?.company) {
    companyInfo = detectedCompany;
  } else {
    companyInfo = {
      ...companyFromHost(tabUrl),
      provider: detectedCompany?.provider || null,
      mode: detectedCompany?.mode || "capture"
    };
  }
  const requests = await getCaptureRequests(tabId);
  const intentValues = await chrome.storage.session.get(autoIntentKey(tabId));
  await diagnosticQueue;
  const diagnostics = (await chrome.storage.local.get("pendingDiagnostics")).pendingDiagnostics || [];

  return {
    company: companyInfo.company,
    companyLabel: companyInfo.label,
    provider: companyInfo.provider || null,
    mode: companyInfo.mode || "capture",
    intent_id: intentValues[autoIntentKey(tabId)] || "",
    pageUrl,
    capturedAt: new Date().toISOString(),
    diagnostics,
    requests: requests.map(request => ({
      requestId: request.requestId || request.captureId || "",
      captureId: request.captureId || "",
      correlationId: request.requestId ? `webRequest:${request.requestId}` : request.captureId ? `page_hook:${request.captureId}` : "",
      captureSource: request.source || "unknown",
      url: request.url,
      method: request.method,
      type: request.type || request.source || "",
      captureKind: request.captureKind || "",
      requestHeaders: request.headers || {},
      requestHeaderNames: request.requestHeaderNames || Object.keys(request.headers || {}).map(name => name.toLowerCase()).sort(),
      requestListenerDiagnostics: request.source === "webRequest"
        ? buildRequestListenerDiagnostics(request, pageUrl)
        : null,
      requestHeadersComplete: request.source === "page_hook+webRequest",
      requestBody: request.requestBody === undefined ? null : request.requestBody,
      requestBodyCaptured: request.requestBodyCaptured === true,
      responseStatus: request.responseStatus === undefined ? null : request.responseStatus,
      responseContentType: request.responseContentType || "",
      responseJson: request.responseJson === undefined ? null : request.responseJson,
      responseCaptured: request.responseCaptured === true,
      responseParseStatus: request.responseParseStatus || "",
      responseBodySize: Number.isFinite(Number(request.responseBodySize)) ? Number(request.responseBodySize) : null,
      capturedAt: request.capturedAt || null
    }))
  };
}

function buildRequestListenerDiagnostics(request, pageUrl) {
  const headerNames = new Set((request.requestHeaderNames || Object.keys(request.headers || {}))
    .map(name => String(name).toLowerCase()));
  let sameHost = null;
  try {
    sameHost = new URL(String(request.url || "")).hostname.toLowerCase()
      === new URL(String(pageUrl || "")).hostname.toLowerCase();
  } catch {}
  return {
    cookieHeaderObserved: headerNames.has("cookie"),
    authorizationHeaderObserved: headerNames.has("authorization"),
    sameHost
  };
}

async function loadCatalog() {
  if (catalogCache) {
    return catalogCache;
  }
  try {
    const response = await fetch(chrome.runtime.getURL("data/catalog.generated.json"));
    catalogCache = await response.json();
  } catch {
    catalogCache = { companies: [], providers: [] };
  }
  return catalogCache;
}

async function readJsonResponse(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

function detectCompany(url, catalog) {
  return globalThis.JobApplicationTrackerCompanyDetection.detectCompany(url, catalog, {});
}

function companyFromHost(url) {
  const host = url.hostname.toLowerCase();
  const company = host
    .replace(/^www\./, "")
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/^-+|-+$/g, "") || "company";
  return {
    company,
    label: host,
    provider: null,
    mode: "capture"
  };
}

function isSuccessfulImportStatus(status) {
  return String(status || "") === "synced";
}

async function setImportState(tabId, state) {
  await chrome.storage.session.set({
    [importKey(tabId)]: state
  });
}

async function upsertCapturedRequest(tabId, entry) {
  const previous = captureWriteQueues.get(tabId) || Promise.resolve();
  const write = previous.catch(() => {}).then(async () => {
    const requests = await getCaptureRequests(tabId);
    const key = requestIdentity(entry);
    const existingIndex = requests.findIndex(request => requestIdentity(request) === key);
    if (existingIndex >= 0) requests[existingIndex] = mergeRequestEntries(requests[existingIndex], entry);
    else requests.unshift(entry);
    await setCaptureRequests(tabId, requests);
    captureRevisionByTab.set(tabId, (captureRevisionByTab.get(tabId) || 0) + 1);
  });
  captureWriteQueues.set(tabId, write);
  await write;
}

async function waitForCaptureQuiet(tabId, { quietMs, minimumMs, maximumMs }) {
  const startedAt = Date.now();
  let lastChangeAt = startedAt;
  let revision = captureRevisionByTab.get(tabId) || 0;
  while (Date.now() - startedAt < maximumMs) {
    await new Promise(resolve => setTimeout(resolve, 250));
    const nextRevision = captureRevisionByTab.get(tabId) || 0;
    if (nextRevision !== revision) {
      revision = nextRevision;
      lastChangeAt = Date.now();
    }
    if (Date.now() - startedAt >= minimumMs && Date.now() - lastChangeAt >= quietMs) return;
  }
}

function recordingKey(tabId) {
  return `recording:${tabId}`;
}

function requestsKey(tabId) {
  return `requests:${tabId}`;
}

function importKey(tabId) {
  return `import:${tabId}`;
}

function autoCaptureKey(tabId) {
  return `autoCapture:${tabId}`;
}

function autoIntentKey(tabId) {
  return `autoIntent:${tabId}`;
}

function intentTimeoutAlarm(tabId) {
  return `jat-intent-timeout:${tabId}`;
}

function autoSessionKey(tabId) {
  return `autoSession:${tabId}`;
}

function autoDashboardKey(tabId) {
  return `autoDashboard:${tabId}`;
}

function autoCaptureScriptId(tabId) {
  return `jat-auto-capture-${tabId}`;
}

function requestKey(entry) {
  return `${String(entry.method || "GET").toUpperCase()} ${entry.url}`;
}

function requestIdentity(entry) {
  if (entry?.requestId) return `webRequest:${entry.requestId}`;
  if (entry?.captureId) return `page_hook:${entry.captureId}`;
  // Legacy entries cannot be proven to be the same request. Preserve each one.
  return `legacy:${crypto.randomUUID()}`;
}

function mergeRequestEntries(left, right) {
  const rightHasResponseBody = right.responseBodyCaptured === true
    || ["json", "invalid_json", "non_json", "binary", "empty"].includes(right.responseParseStatus);
  const responseJson = right.responseJson === undefined
    ? left.responseJson
    : right.responseJson !== null || rightHasResponseBody ? right.responseJson : left.responseJson;
  const responseStatus = right.responseStatus == null ? left.responseStatus : right.responseStatus;
  const responseContentType = right.responseContentType || left.responseContentType || "";
  const responseParseStatus = right.responseParseStatus === "body_not_captured" && left.responseParseStatus
    ? left.responseParseStatus
    : right.responseParseStatus || left.responseParseStatus || "";
  return {
    ...left,
    ...right,
    type: right.type || left.type || "",
    source: right.responseCaptured ? (right.source || left.source || "") : (left.source || right.source || ""),
    headers: {
      ...(left.headers || {}),
      ...(right.headers || {})
    },
    requestBody: right.requestBodyCaptured ? right.requestBody : left.requestBody,
    requestBodyCaptured: right.requestBodyCaptured === true || left.requestBodyCaptured === true,
    responseStatus,
    responseContentType,
    responseJson,
    responseCaptured: right.responseCaptured === true || left.responseCaptured === true,
    responseParseStatus
  };
}
