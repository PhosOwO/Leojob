/** dashboard bridge helpers. */
async function requestHelperToken(helperUrl) {
  const response = await fetch(`${helperUrl}/extension-token`);
  const result = await readJsonResponse(response);
  if (!response.ok || !result.token) {
    throw new Error("Local helper did not provide an extension token");
  }
  return result.token;
}

async function checkDashboardConnection() {
  const response = await fetch(`${DEFAULT_HELPER_URL}/health`);
  const result = await readJsonResponse(response);
  return { ok: response.ok && result.protocol_version === 2 };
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
