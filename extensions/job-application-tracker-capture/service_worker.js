importScripts(
  "service_worker/diagnostics.js",
  "service_worker/capture_requests.js",
  "service_worker/capture_state.js",
  "service_worker/auto_capture.js",
  "service_worker/session_capture.js",
  "service_worker/dashboard_bridge.js",
  "service_worker/autofill.js",
);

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
