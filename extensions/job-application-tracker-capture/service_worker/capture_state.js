/** capture state helpers. */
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
      js: ["content/content_script.js"],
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
  await chrome.scripting.executeScript({ target, files: ["content/content_script.js"] });
  await chrome.scripting.executeScript({ target, world: "MAIN", files: ["content/page_hook.js"] });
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
    js: ["content/content_script.js"],
    runAt: "document_start",
    allFrames: true,
    persistAcrossSessions: false
  }]);
  await chrome.scripting.registerContentScripts([{
    id: `${scriptId}-main`,
    matches,
    js: ["content/page_hook.js"],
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
