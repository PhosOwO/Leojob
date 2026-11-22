/** capture requests helpers. */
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
