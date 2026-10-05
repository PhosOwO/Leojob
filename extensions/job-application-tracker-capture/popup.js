let currentTab = null;
let captureState = { recording: false, requests: [] };
let catalog = { companies: [], providers: [] };

document.addEventListener("DOMContentLoaded", async () => {
  document.getElementById("primary").addEventListener("click", onPrimaryClick);
  document.getElementById("helper-url").addEventListener("input", saveSettings);
  document.getElementById("helper-token").addEventListener("input", saveSettings);
  await loadCatalog();
  await loadSettings();
  await refresh();
});

async function loadCatalog() {
  try {
    const response = await fetch(chrome.runtime.getURL("data/catalog.generated.json"));
    catalog = await response.json();
  } catch {
    catalog = { companies: [], providers: [] };
  }
}

async function loadSettings() {
  const settings = await chrome.storage.local.get(["helperUrl", "helperToken"]);
  if (settings.helperUrl) {
    document.getElementById("helper-url").value = settings.helperUrl;
  }
  if (settings.helperToken) {
    document.getElementById("helper-token").value = settings.helperToken;
  }
}

async function saveSettings() {
  await chrome.storage.local.set({
    helperUrl: document.getElementById("helper-url").value.trim(),
    helperToken: document.getElementById("helper-token").value.trim()
  });
}

async function refresh() {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  currentTab = tabs[0];
  if (!currentTab?.url) {
    document.getElementById("host").textContent = "无法读取当前页面";
    document.getElementById("page-state").textContent = "不可用";
    setStatus("请切到招聘官网页面后重试。", true);
    return;
  }

  const tabUrl = new URL(currentTab.url);
  document.getElementById("host").textContent = tabUrl.host;
  document.getElementById("page-state").textContent = "就绪";

  const response = await chrome.runtime.sendMessage({
    type: "getCaptureState",
    tabId: currentTab.id
  });
  captureState = response || { recording: false, requests: [] };
  render();
}

async function onPrimaryClick() {
  if (!currentTab?.id) {
    return;
  }

  if (!captureState.recording) {
    if ((captureState.requests || []).length > 0) {
      await saveCapture();
      return;
    }

    await chrome.runtime.sendMessage({ type: "startCapture", tabId: currentTab.id });
    captureState = { recording: true, requests: [] };
    setStatus("捕获中，请进入投递进度页");
    render();
    return;
  }

  const stopped = await chrome.runtime.sendMessage({ type: "stopCapture", tabId: currentTab.id });
  captureState = { recording: false, requests: stopped?.requests || [] };
  render();
  await saveCapture();
}

async function saveCapture() {
  const helperUrl = document.getElementById("helper-url").value.trim().replace(/\/$/, "");
  const token = document.getElementById("helper-token").value.trim();
  if (!helperUrl || !token) {
    setStatus("请先填写 helper 地址和 token。", true);
    return;
  }
  await saveSettings();

  try {
    const capture = await buildCapture();
    const response = await fetch(`${helperUrl}/import-capture`, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-job-application-tracker-token": token
      },
      body: JSON.stringify(capture)
    });

    const result = await readJsonResponse(response);
    const message = response.ok && result.ok
      ? (result.summary?.message || "保存成功")
      : "保存失败，请确认本地助手已启动后重试";
    const isWarning = response.ok && result.ok
      ? isWarningStatus(result.summary?.status)
      : true;

    await resetCaptureState();
    setStatus(message, isWarning);
  } catch {
    setStatus("保存失败，请确认本地助手已启动后重试", true);
    render();
  }
}

async function readJsonResponse(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

async function resetCaptureState() {
  captureState = { recording: false, requests: [] };
  if (currentTab?.id) {
    try {
      await chrome.runtime.sendMessage({ type: "clearCapture", tabId: currentTab.id });
    } catch {
      // The popup state is already reset; the background may have been reloaded.
    }
  }
  render();
}

async function buildCapture() {
  const tabUrl = new URL(currentTab.url);
  const companyInfo = detectCompany(tabUrl) || companyFromHost(tabUrl);
  const cookies = await chrome.cookies.getAll({ domain: tabUrl.hostname });
  const cookieHeader = cookies.map(cookie => `${cookie.name}=${cookie.value}`).join("; ");

  return {
    company: companyInfo.company,
    companyLabel: companyInfo.label,
    provider: companyInfo.provider || null,
    mode: companyInfo.mode || "capture",
    pageUrl: currentTab.url,
    capturedAt: new Date().toISOString(),
    requests: (captureState.requests || []).map(request => ({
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

function render() {
  const count = (captureState.requests || []).length;
  document.getElementById("request-count").textContent = String(count);
  document.getElementById("page-state").textContent = captureState.recording ? "捕获中" : "就绪";
  document.getElementById("primary").textContent = captureState.recording
    ? "停止并保存"
    : count > 0 ? "重新保存" : "开始捕获";
}

function detectCompany(url) {
  return window.JobApplicationTrackerCompanyDetection.detectCompany(url, catalog, {});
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

function setStatus(text, isError = false) {
  const status = document.getElementById("status");
  status.textContent = text;
  status.style.color = isError ? "#9f1239" : "#166534";
}
