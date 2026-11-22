/** session capture helpers. */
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
