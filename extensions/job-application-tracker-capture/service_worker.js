importScripts("lib/company_detection.js");

const MAX_REQUESTS_PER_TAB = 80;
const AUTO_CAPTURE_IDLE_MS = 5000;
const AUTO_CAPTURE_RETRY_MS = 10000;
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
  chrome.storage.session.remove([autoCaptureKey(tabId), autoSessionKey(tabId), autoDashboardKey(tabId), recordingKey(tabId), requestsKey(tabId)]);
  chrome.scripting.unregisterContentScripts({ ids: [autoCaptureScriptId(tabId)] }).catch(() => {});
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status === "complete") refreshAutoSession(tabId).catch(() => {});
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
  const companyKey = String(message.company || "").trim().toLowerCase();
  const catalog = await loadCatalog();
  const detectedCompany = detectCompany(siteUrl, catalog);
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
    [recordingKey(tabId)]: true,
    [requestsKey(tabId)]: []
  });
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
      matches: [`${siteUrl.protocol}//${siteUrl.host}/*`],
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
      && !["partial", "failed"].includes(result.summary?.diagnostics_status);
    const messageText = accepted
      ? `${result.summary?.message || (ok ? "数据库已更新" : "本地已接收，但数据库或会话处理未成功")}${result.summary?.diagnostics_saved === false ? "（诊断日志未能保存）" : ""}`
      : response.status === 401 ? "请重新连接本地助手" : "捕获/导入链路不可用，请查看本机诊断并确认本地助手运行";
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
      state: ok ? "success" : "error",
      message: messageText,
      isWarning,
      uploaded: accepted,
      automatic: message.automatic === true,
      finishedAt: new Date().toISOString()
    };
    await setImportState(tabId, state);
    if (!message.automatic) await notifyDashboard(tabId, state);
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
  await diagnosticQueue;
  const diagnostics = (await chrome.storage.local.get("pendingDiagnostics")).pendingDiagnostics || [];

  return {
    company: companyInfo.company,
    companyLabel: companyInfo.label,
    provider: companyInfo.provider || null,
    mode: companyInfo.mode || "capture",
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
