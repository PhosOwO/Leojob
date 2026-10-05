const MAX_REQUESTS_PER_TAB = 80;
const recentRequestsByTab = new Map();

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
    // Some browser pages cannot be scripted; webRequest capture can still help when available.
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
  await chrome.storage.session.set({
    [requestsKey(tabId)]: requests.slice(0, MAX_REQUESTS_PER_TAB)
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
