/** auto capture helpers. */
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
  await chrome.scripting.registerContentScripts([{ id: scriptId, matches: ["https://docs.qq.com/*"], js: ["content/content_script.js"], runAt: "document_start", allFrames: true, persistAcrossSessions: false }]);
  await chrome.scripting.registerContentScripts([{ id: `${scriptId}-main`, matches: ["https://docs.qq.com/*"], js: ["content/page_hook.js"], world: "MAIN", runAt: "document_start", allFrames: true, persistAcrossSessions: false }]);
  await chrome.tabs.update(tabId, { url: siteUrl });
  return { ok: true, captureReady: true };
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

function isSuccessfulImportStatus(status) {
  return String(status || "") === "synced";
}

async function setImportState(tabId, state) {
  await chrome.storage.session.set({
    [importKey(tabId)]: state
  });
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
