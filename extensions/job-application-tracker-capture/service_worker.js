importScripts("lib/company_detection.js");

const MAX_REQUESTS_PER_TAB = 80;
const recentRequestsByTab = new Map();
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
  return {
    recording: await isRecording(tabId),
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
}

async function isRecording(tabId) {
  const values = await chrome.storage.session.get(recordingKey(tabId));
  return values[recordingKey(tabId)] === true;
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
  const token = String(message.token || "");
  if (typeof tabId !== "number" || !pageUrl || !helperUrl || !token) {
    return { ok: false, message: "保存失败，请确认本地助手已启动后重试", isWarning: true };
  }

  await setImportState(tabId, {
    state: "processing",
    message: "处理中",
    isWarning: false,
    startedAt: new Date().toISOString()
  });
  await chrome.storage.session.remove(recordingKey(tabId));

  try {
    const capture = await buildCapture(tabId, pageUrl);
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
    if (ok) {
      await clearCapture(tabId);
    }
    if (accepted) await acknowledgeDiagnostics(capture.diagnostics || []);
    const state = {
      state: ok ? "success" : "error",
      message: messageText,
      isWarning,
      finishedAt: new Date().toISOString()
    };
    await setImportState(tabId, state);
    return { ok, ...state };
  } catch {
    const state = {
      state: "error",
      message: "保存失败，请确认本地助手已启动后重试",
      isWarning: true,
      finishedAt: new Date().toISOString()
    };
    await setImportState(tabId, state);
    return { ok: false, ...state };
  }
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
