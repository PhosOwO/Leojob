let currentTab = null;
let captureState = { recording: false, requests: [] };
let isProcessing = false;
let isPageUnavailable = false;

document.addEventListener("DOMContentLoaded", async () => {
  document.getElementById("primary").addEventListener("click", onPrimaryClick);
  render();
  await chrome.storage.local.remove(["helperUrl", "helperToken"]);
  await refresh();
});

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
  const importState = await readStoredImportState(currentTab.id);
  await applyImportState(importState);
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
    captureState = { recording: true, requests: [] };
    setStatus("捕获中，请进入投递进度页");
    render();
    try {
      const result = await chrome.runtime.sendMessage({ type: "startCapture", tabId: currentTab.id });
      if (!result?.ok) throw new Error(result?.error || "启动失败，请重试");
      captureState = await readStoredCaptureState(currentTab.id);
    } catch (error) {
      captureState = await readStoredCaptureState(currentTab.id).catch(() => ({ recording: false, requests: [] }));
      setStatus(error?.message || "启动失败，请重试", true);
      render();
    }
    return;
  }

  await saveCapture();
}

async function saveCapture() {
  isProcessing = true;
  setStatus("处理中");
  render();

  try {
    const result = await chrome.runtime.sendMessage({
      type: "importCapture",
      tabId: currentTab.id,
      pageUrl: currentTab.url
    });
    await applyImportResult(result);
  } catch (error) {
    isProcessing = false;
    captureState = await readStoredCaptureState(currentTab.id).catch(() => captureState);
    setStatus(safeFailureMessage(error?.message || "捕获导入失败"), true);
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
    await clearStoredCaptureState(currentTab.id);
    captureState = { recording: false, requests: [] };
  }
  const state = result?.state;
  let statusMessage = state === "success" || result?.ok === true
    ? "已记录"
    : state === "awaiting"
      ? "官网暂无记录，待确认"
      : safeFailureMessage(result?.message || "捕获导入失败");
  setStatus(statusMessage, state !== "awaiting" && state !== "success" && result?.ok !== true, state === "awaiting");
  if (currentTab?.id) {
    await clearImportState(currentTab.id);
  }
  render();
}

async function clearStoredCaptureState(tabId) {
  try {
    const result = await chrome.runtime.sendMessage({ type: "clearCapture", tabId });
    if (result?.ok) return;
  } catch {
    // Fall back to session storage if the service worker has restarted.
  }
  try {
    await chrome.storage.session.remove([recordingKey(tabId), requestsKey(tabId)]);
  } catch {
    // The tab may have closed while the result was being displayed.
  }
}

function safeFailureMessage(value) {
  let message = String(value || "捕获导入失败").slice(0, 240);
  message = message.replace(/(cookie|authorization|token|password|secret|session)\s*[:=：]\s*[^\s,;]+/gi, "$1=[已隐藏]");
  message = message.replace(/\b1[3-9]\d{9}\b|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g, "[已隐藏]");
  return message;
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
    : "开始捕获";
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

function setStatus(text, isError = false, isPending = false) {
  const status = document.getElementById("status");
  status.textContent = text;
  status.style.color = isError ? "#b42318" : isPending ? "#9a6700" : "#15803d";
}
