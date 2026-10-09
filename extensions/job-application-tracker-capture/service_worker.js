importScripts("lib/company_detection.js");

const MAX_REQUESTS_PER_TAB = 80;
const AUTO_CAPTURE_IDLE_MS = 2500;
const AUTO_CAPTURE_RETRY_MS = 10000;
const DEFAULT_HELPER_URL = "http://127.0.0.1:8765";
const recentRequestsByTab = new Map();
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

chrome.webRequest.onCompleted.addListener(
  details => {
    if (details.type === "xmlhttprequest" && details.tabId >= 0) {
      isAutoCapture(details.tabId).then(automatic => {
        if (automatic) scheduleAutoCaptureImport(details.tabId);
      }).catch(() => {});
    }
  },
  { urls: ["http://*/*", "https://*/*"], types: ["xmlhttprequest"] }
);

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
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

chrome.tabs.onRemoved.addListener(tabId => {
  const timer = autoCaptureTimers.get(tabId);
  if (timer) clearTimeout(timer);
  autoCaptureTimers.delete(tabId);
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
  const companyInfo = detectCompany(siteUrl, catalog) || companyFromHost(siteUrl);
  if (siteUrl.protocol !== "https:" || !companyKey || companyInfo.company !== companyKey) {
    throw new Error("招聘网站信息无法确认");
  }

  const settings = await chrome.storage.local.get("helperUrl");
  try {
    await requestHelperToken(settings.helperUrl || DEFAULT_HELPER_URL);
  } catch {
    throw new Error("本地助手未启动或无法连接");
  }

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
  const scriptId = autoCaptureScriptId(tabId);
  await chrome.scripting.registerContentScripts([{
    id: scriptId,
    matches: [`${siteUrl.protocol}//${siteUrl.host}/*`],
    js: ["content_script.js"],
    runAt: "document_start",
    allFrames: true,
    persistAcrossSessions: false
  }]);
  await chrome.tabs.update(tabId, { url: siteUrl.href });
  return { ok: true, tabId };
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

  const settings = await chrome.storage.local.get("helperUrl");
  const helperUrl = settings.helperUrl || DEFAULT_HELPER_URL;
  const token = await requestHelperToken(helperUrl);
  const response = await fetch(`${helperUrl}/import-session`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "x-job-application-tracker-token": token
    },
    body: JSON.stringify({
      company: session.company,
      company_label: session.companyLabel,
      base_url: url.origin,
      headers: { cookie: cookieHeader, "user-agent": navigator.userAgent }
    })
  });
  if (!response.ok) throw new Error("Local session refresh failed");
}

async function startCapture(tabId) {
  await chrome.storage.session.set({
    [recordingKey(tabId)]: true,
    [requestsKey(tabId)]: []
  });
  recentRequestsByTab.set(tabId, []);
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
    type: "page",
    source: "page_hook",
    headers: {},
    requestBody: payload?.body || null,
    responseStatus: payload?.responseStatus || null,
    responseContentType: payload?.responseContentType || "",
    responseJson: payload?.responseJson || null,
    responseText: payload?.responseText || null,
    capturedAt: payload?.capturedAt || new Date().toISOString()
  });
  if (await isAutoCapture(tabId) && isRelevantAutoCaptureResponse(payload)) {
    scheduleAutoCaptureImport(tabId);
  }
}

function isRelevantAutoCaptureResponse(payload) {
  if (Number(payload?.responseStatus) >= 400) return true;
  if (payload?.responseJson == null && !payload?.responseText) return false;
  let path = "";
  try { path = new URL(payload.url || "").pathname.toLowerCase(); } catch {}
  return /apply|application|deliver|candidate|my.?apply|resume/.test(path);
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
  const requests = await getCaptureRequests(tabId);
  if (!requests.length) return;

  autoCaptureImports.add(tabId);
  try {
    const tab = await chrome.tabs.get(tabId);
    const settings = await chrome.storage.local.get("helperUrl");
    const result = await importCapture({
      tabId,
      pageUrl: tab.url || "",
      helperUrl: settings.helperUrl || DEFAULT_HELPER_URL,
      automatic: true
    });
    await notifyDashboard(tabId, result);
    if (await isAutoCapture(tabId)) {
      const remaining = await getCaptureRequests(tabId);
      if (remaining.length) {
        scheduleAutoCaptureImport(tabId, result.uploaded ? AUTO_CAPTURE_IDLE_MS : AUTO_CAPTURE_RETRY_MS);
      }
    }
  } catch {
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
  const dashboardTabId = values[autoDashboardKey(tabId)];
  if (typeof dashboardTabId !== "number") return;
  try {
    await chrome.tabs.sendMessage(dashboardTabId, {
      type: "autoCaptureFinished",
      uploaded: result.uploaded === true,
      ok: result.ok === true,
      message: result.message || "正在尝试更新投递进度"
    });
  } catch {
    // The dashboard may have been closed while the recruitment tab remained open.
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
  const helperUrl = String(message.helperUrl || "").replace(/\/$/, "");
  if (typeof tabId !== "number" || !pageUrl || !helperUrl) {
    return { ok: false, message: "保存失败，请确认本地助手已启动后重试", isWarning: true };
  }

  await setImportState(tabId, {
    state: "processing",
    message: "处理中",
    isWarning: false,
    automatic: message.automatic === true,
    startedAt: new Date().toISOString()
  });
  if (!message.automatic) await chrome.storage.session.remove(recordingKey(tabId));

  try {
    const capture = await buildCapture(tabId, pageUrl);
    const token = await requestHelperToken(helperUrl);
    let response;
    try {
      response = await fetch(`${helperUrl}/import-capture`, {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-job-application-tracker-token": token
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
    const ok = accepted && !isWarningStatus(result.summary?.status);
    const messageText = accepted
      ? (result.summary?.message || "保存成功")
      : response.status === 401 ? "请重新连接本地助手" : "保存失败，请查看同步详情";
    const isWarning = !ok || ["warning", "partial", "failed"].includes(result.summary?.diagnostics_status);
    if (ok || (accepted && message.automatic)) {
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
    return { ok, ...state };
  } catch {
    const state = {
      state: "error",
      message: "保存失败，请确认本地助手已启动后重试",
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

function isWarningStatus(status) {
  return ["missing_response_body", "no_applications", "llm_failed", "rule_failed", "error"].includes(String(status || ""));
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
