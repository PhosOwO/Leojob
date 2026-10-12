importScripts("lib/company_detection.js");

const MAX_REQUESTS_PER_TAB = 80;
const AUTO_CAPTURE_IDLE_MS = 5000;
const AUTO_CAPTURE_RETRY_MS = 10000;
const AUTO_CAPTURE_TIMEOUT_MINUTES = 10;
const DEFAULT_HELPER_URL = "http://127.0.0.1:8765";
const recentRequestsByTab = new Map();
const captureRevisionByTab = new Map();
const autoCaptureTimers = new Map();
const autoSessionTimers = new Map();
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
  "content-type",
  "csrftoken",
  "cookie",
  "origin",
  "referer",
  "user-agent",
  "x-csrf-token",
  "x-xsrf-token",
  "x-requested-with"
]);

chrome.webRequest.onBeforeSendHeaders.addListener(
  details => {
    if (details.tabId < 0) {
      return;
    }

    const headers = {};
    for (const header of details.requestHeaders || []) {
      const name = header.name.toLowerCase();
      if (USEFUL_HEADER_NAMES.has(name) || name.startsWith("x-")) {
        headers[name] = header.value || "";
      }
    }

    const entry = {
      url: details.url,
      method: details.method,
      type: details.type,
      source: "webRequest",
      headers,
      requestBody: null,
      capturedAt: new Date(details.timeStamp).toISOString()
    };

    isRecording(details.tabId).then(recording => {
      if (recording) {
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

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type === "syncTencentJobCatalog") {
    openTencentJobCatalog(sender.tab?.id).then(sendResponse).catch(error => sendResponse({ ok: false, error: error?.message || "无法打开腾讯文档页面" }));
    return true;
  }
  if (message?.type === "openSiteAndCapture") {
    openSiteAndCapture(message, sender).then(sendResponse).catch(error => {
      sendResponse({ ok: false, error: error?.message || "无法启动自动采集" });
    });
    return true;
  }

  if (message?.type === "startCapture") {
    startCapture(message.tabId).then(() => sendResponse({ ok: true }));
    return true;
  }

  if (message?.type === "stopCapture") {
    stopCapture(message.tabId).then(requests => sendResponse({ ok: true, requests }));
    return true;
  }

  if (message?.type === "getCaptureState") {
    getCaptureState(message.tabId).then(state => sendResponse(state));
    return true;
  }

  if (message?.type === "clearCapture") {
    clearCapture(message.tabId).then(() => sendResponse({ ok: true }));
    return true;
  }

  if (message?.type === "importCapture") {
    importCapture(message).then(result => sendResponse(result));
    return true;
  }

  if (message?.type === "pageCapturedRequest") {
    const tabId = sender.tab?.id;
    handlePageCapturedRequest(tabId, message.payload).then(() => sendResponse({ ok: true }));
    return true;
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
  await chrome.scripting.registerContentScripts([{ id: scriptId, matches: ["https://docs.qq.com/*"], js: ["content_script.js"], runAt: "document_start", allFrames: true, persistAcrossSessions: false }]);
  await chrome.tabs.update(tabId, { url: siteUrl });
  return { ok: true, captureReady: true };
}

chrome.tabs.onRemoved.addListener(tabId => {
  const timer = autoCaptureTimers.get(tabId);
  if (timer) clearTimeout(timer);
  autoCaptureTimers.delete(tabId);
  captureRevisionByTab.delete(tabId);
  const sessionTimer = autoSessionTimers.get(tabId);
  if (sessionTimer) clearTimeout(sessionTimer);
  autoSessionTimers.delete(tabId);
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
    refreshAutoSession(tabId).catch(() => {});
    injectAutoCaptureForNavigation(tabId).catch(() => {});
  }
});

chrome.cookies.onChanged.addListener(changeInfo => {
  if (changeInfo.removed) return;
  chrome.storage.session.get(null).then(values => {
    for (const [key, session] of Object.entries(values)) {
      if (!key.startsWith("autoSession:") || !session?.siteUrl) continue;
      let host = "";
      try { host = new URL(session.siteUrl).hostname.toLowerCase(); } catch { continue; }
      const cookieDomain = String(changeInfo.cookie?.domain || "").replace(/^\./, "").toLowerCase();
      if (cookieDomain !== host && !host.endsWith(`.${cookieDomain}`)) continue;
      const tabId = Number(key.slice("autoSession:".length));
      const existing = autoSessionTimers.get(tabId);
      if (existing) clearTimeout(existing);
      autoSessionTimers.set(tabId, setTimeout(() => {
        autoSessionTimers.delete(tabId);
        refreshAutoSession(tabId).catch(() => {});
      }, 500));
    }
  }).catch(() => {});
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
  try { await chrome.scripting.executeScript({ target: { tabId, allFrames: true }, files: ["content_script.js"] }); } catch {}
}

async function refreshAutoSession(tabId) {
  if (!(await isAutoCapture(tabId))) return;
  const values = await chrome.storage.session.get(autoSessionKey(tabId));
  const session = values[autoSessionKey(tabId)];
  if (!session?.siteUrl || !session?.company) return;

  const url = new URL(session.siteUrl);
  const cookies = await chrome.cookies.getAll({ url: url.href });
  const cookieHeader = cookies.map(cookie => `${cookie.name}=${cookie.value}`).join("; ");
  if (!cookieHeader) return;

  const helperUrl = DEFAULT_HELPER_URL;
  await verifyHelperAndDashboard(helperUrl, tabId);
  const token = await requestHelperToken(helperUrl);
  const response = await fetch(`${helperUrl}/import-session`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "x-job-application-tracker-token": token,
      "x-jat-protocol-version": "2"
    },
    body: JSON.stringify({
      company: session.company,
      company_label: session.companyLabel,
      base_url: url.origin,
      headers: { cookie: cookieHeader, "user-agent": navigator.userAgent }
    })
  });
  const result = await readJsonResponse(response);
  if (!response.ok || result.session_status !== "saved" || result.diagnostics_status !== "success") {
    throw new Error(result.error || "Local session refresh failed; check the local diagnostics");
  }
}

async function startCapture(tabId) {
  await chrome.storage.session.set({
    [recordingKey(tabId)]: true,
    [requestsKey(tabId)]: []
  });
  recentRequestsByTab.set(tabId, []);
  captureRevisionByTab.set(tabId, 0);
  try {
    await chrome.scripting.executeScript({
      target: { tabId, allFrames: true },
      files: ["content_script.js"]
    });
  } catch {
    await queueDiagnostic(tabId, "LISTENER_FAILED");
  }
}

async function stopCapture(tabId) {
  const requests = await getCaptureRequests(tabId);
  await chrome.storage.session.remove(recordingKey(tabId));
  return requests;
}

async function clearCapture(tabId) {
  await chrome.storage.session.remove([recordingKey(tabId), requestsKey(tabId)]);
  recentRequestsByTab.delete(tabId);
  captureRevisionByTab.delete(tabId);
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

  await upsertCapturedRequest(tabId, {
    url: payload?.url || "",
    method: payload?.method || "GET",
    type: payload?.type || "page",
    source: "page_hook",
    headers: {},
    requestBody: payload?.body || null,
    responseStatus: payload?.responseStatus || null,
    responseContentType: payload?.responseContentType || "",
    responseJson: payload?.responseJson || null,
    responseText: payload?.responseText || null,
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
  const text = String(payload?.responseText || "").trimStart();
  const contentType = String(payload?.responseContentType || "");
  if (payload?.responseJson == null && !/json/i.test(contentType) && !/^[\[{]/.test(text)) return false;
  let path = "";
  try { path = new URL(payload.url || "").pathname.toLowerCase(); } catch {}
  return isPersonalApplicationUrl(path);
}

function isPersonalApplicationUrl(value) {
  let path = String(value || "").toLowerCase();
  try { path = new URL(path).pathname.toLowerCase(); } catch {}
  if (/recommend|position\/list|job\/list|hotjob|login|captcha|search\/(?:position|job|recommend)/.test(path)) return false;
  return /my.?apply|(?:apply|application|deliver|delivery).*(?:record|list|query|find|process)|(?:record|list|query|find|process).*(?:apply|application|deliver)/.test(path);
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
  if (!message.automatic) {
    await waitForCaptureQuiet(tabId, { quietMs: 1000, minimumMs: 1000, maximumMs: 8000 });
    await chrome.storage.session.remove(recordingKey(tabId));
  }

  try {
    const capture = await buildCapture(tabId, pageUrl);
    await verifyHelperAndDashboard(helperUrl, tabId);
    const token = await requestHelperToken(helperUrl);
    let response;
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
      await queueDiagnostic(tabId, "HELPER_UNREACHABLE", pageUrl);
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
      : response.status === 401 ? "请重新连接本地助手" : "捕获/导入链路不可用，请查看本机诊断并确认本地助手运行");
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
      message: emptyVerified ? "已验证官网个人投递接口返回空记录；历史保持不变，可稍后重试同步。" : messageText,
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
    if (!explicitCompatibilityError) await queueDiagnostic(tabId, "HELPER_UNREACHABLE", pageUrl);
    const state = {
      state: "error",
      message: explicitCompatibilityError
        ? error.message
        : "捕获/导入链路不可用，请启动本地助手并重新捕获",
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
  return `${requestKey(request)}\u0000${request.capturedAt || ""}`;
}

async function requestHelperToken(helperUrl) {
  const response = await fetch(`${helperUrl}/extension-token`);
  const result = await readJsonResponse(response);
  if (!response.ok || !result.token) {
    throw new Error("Local helper did not provide an extension token");
  }
  return result.token;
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
  const companyInfo = detectCompany(tabUrl, catalog) || companyFromHost(tabUrl);
  const cookies = await chrome.cookies.getAll({ domain: tabUrl.hostname });
  const cookieHeader = cookies.map(cookie => `${cookie.name}=${cookie.value}`).join("; ");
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
      url: request.url,
      method: request.method,
      type: request.type || request.source || "",
      requestHeaders: {
        ...(request.headers || {}),
        cookie: request.headers?.cookie || cookieHeader
      },
      requestBody: request.requestBody || null,
      responseStatus: request.responseStatus || null,
      responseContentType: request.responseContentType || "",
      responseJson: request.responseJson || null,
      responseText: request.responseText || null,
      capturedAt: request.capturedAt || null
    }))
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
  const requests = await getCaptureRequests(tabId);
  const key = requestKey(entry);
  const existingIndex = requests.findIndex(request => requestKey(request) === key);
  if (existingIndex >= 0) {
    requests[existingIndex] = mergeRequestEntries(requests[existingIndex], entry);
  } else {
    requests.unshift(entry);
  }
  await setCaptureRequests(tabId, requests);
  captureRevisionByTab.set(tabId, (captureRevisionByTab.get(tabId) || 0) + 1);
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

function mergeRequestEntries(left, right) {
  const responseJson = right.responseJson || left.responseJson || null;
  const responseText = right.responseText || left.responseText || null;
  const responseStatus = right.responseStatus || left.responseStatus || null;
  const responseContentType = right.responseContentType || left.responseContentType || "";
  return {
    ...left,
    ...right,
    type: right.type || left.type || "",
    source: responseJson || responseText ? (right.source || left.source || "") : (left.source || right.source || ""),
    headers: {
      ...(left.headers || {}),
      ...(right.headers || {})
    },
    requestBody: right.requestBody || left.requestBody || null,
    responseStatus,
    responseContentType,
    responseJson,
    responseText
  };
}
