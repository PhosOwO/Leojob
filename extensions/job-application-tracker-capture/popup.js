let currentTab = null;
let captureState = { recording: false, requests: [] };
let isProcessing = false;
let isPageUnavailable = false;

document.addEventListener("DOMContentLoaded", async () => {
  document.getElementById("primary").addEventListener("click", onPrimaryClick);
  document.getElementById("helper-url").addEventListener("input", saveSettings);
  document.getElementById("helper-token").addEventListener("input", saveSettings);
  render();
  await Promise.all([
    loadSettings(),
    refresh()
  ]);
});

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
    currentTab = null;
    isPageUnavailable = true;
    document.getElementById("host").textContent = "无法读取当前页面";
    setStatus("请切到其他页面后重试。", true);
    render();
    return;
  }

  isPageUnavailable = false;
  const tabUrl = new URL(currentTab.url);
  document.getElementById("host").textContent = tabUrl.host;
  document.getElementById("page-state").textContent = "就绪";

  captureState = await readStoredCaptureState(currentTab.id);
  await applyImportState(await readStoredImportState(currentTab.id));
  render();
}

async function onPrimaryClick() {
  if (isProcessing) {
    return;
  }

  if (!currentTab?.id) {
    return;
  }

  if (!captureState.recording) {
    if ((captureState.requests || []).length > 0) {
      await saveCapture();
      return;
    }

    captureState = { recording: true, requests: [] };
    setStatus("捕获中，请进入投递进度页");
    render();
    try {
      await chrome.runtime.sendMessage({ type: "startCapture", tabId: currentTab.id });
    } catch {
      captureState = { recording: false, requests: [] };
      setStatus("启动失败，请重试", true);
      render();
    }
    return;
  }

  await saveCapture();
}

async function saveCapture() {
  const helperUrl = document.getElementById("helper-url").value.trim().replace(/\/$/, "");
  const token = document.getElementById("helper-token").value.trim();
  if (!helperUrl || !token) {
    setStatus("请先填写 helper 地址和 token", true);
    return;
  }
  saveSettings().catch(() => { });

  isProcessing = true;
  setStatus("处理中");
  render();

  try {
    const result = await chrome.runtime.sendMessage({
      type: "importCapture",
      tabId: currentTab.id,
      pageUrl: currentTab.url,
      helperUrl,
      token
    });
    await applyImportResult(result);
  } catch {
    isProcessing = false;
    setStatus("保存失败，请确认 helper 启动后重试", true);
    render();
  }
}

async function readStoredCaptureState(tabId) {
  const values = await chrome.storage.session.get([
    recordingKey(tabId),
    requestsKey(tabId)
  ]);
  return {
    recording: values[recordingKey(tabId)] === true,
    requests: values[requestsKey(tabId)] || []
  };
}

async function readStoredImportState(tabId) {
  const values = await chrome.storage.session.get(importKey(tabId));
  return values[importKey(tabId)] || null;
}

async function clearImportState(tabId) {
  await chrome.storage.session.remove(importKey(tabId));
}

async function applyImportState(state) {
  if (!state) {
    isProcessing = false;
    return;
  }
  if (state.state === "processing") {
    isProcessing = true;
    setStatus("处理中");
    return;
  }
  await applyImportResult(state);
}

async function applyImportResult(result) {
  isProcessing = false;
  if (result?.state === "success" || result?.ok === true) {
    captureState = { recording: false, requests: [] };
  } else {
    captureState = await readStoredCaptureState(currentTab.id);
  }
  setStatus(result?.message || "保存失败，请确认 helper启动后重试", result?.isWarning ?? true);
  if (currentTab?.id) {
    await clearImportState(currentTab.id);
  }
  render();
}

function render() {
  const count = (captureState.requests || []).length;
  const pageState = document.getElementById("page-state");
  const primary = document.getElementById("primary");
  document.getElementById("request-count").textContent = String(count);

  if (isProcessing) {
    pageState.textContent = "处理中";
    primary.textContent = "处理中";
    primary.disabled = true;
    return;
  }

  if (!currentTab?.id) {
    pageState.textContent = isPageUnavailable ? "不可用" : "读取中";
    primary.textContent = isPageUnavailable ? "不可用" : "读取中";
    primary.disabled = true;
    return;
  }

  primary.disabled = false;
  pageState.textContent = captureState.recording ? "捕获中" : "就绪";
  primary.textContent = captureState.recording
    ? "停止并保存"
    : count > 0 ? "重新保存" : "开始捕获";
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

function setStatus(text, isError = false) {
  const status = document.getElementById("status");
  status.textContent = text;
  status.style.color = isError ? "#9f1239" : "#166534";
}
