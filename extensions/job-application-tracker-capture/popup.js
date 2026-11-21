let currentTab = null;
let captureState = { recording: false, requests: [] };
let isProcessing = false;
let isPageUnavailable = false;
let isCaptureUnavailable = false;

document.addEventListener("DOMContentLoaded", async () => {
  document.getElementById("primary").addEventListener("click", onPrimaryClick);
  document.getElementById("open-helper").addEventListener("click", async () => {
    try { await chrome.sidePanel.open({ windowId: currentTab?.windowId }); }
    catch { setStatus("无法打开填写助手，请从扩展菜单中打开侧边栏。", true); }
  });
  document.getElementById("dashboard-link").addEventListener("click", async event => {
    event.preventDefault();
    await chrome.tabs.create({ url: "http://127.0.0.1:8770/" });
  });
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
    isCaptureUnavailable = true;
    document.getElementById("host").textContent = "无法读取当前页面";
    setStatus("请切到其他页面后重试。", true);
    render();
    return;
  }

  isPageUnavailable = false;
  const tabUrl = new URL(currentTab.url);
  isCaptureUnavailable = !/^https?:$/i.test(tabUrl.protocol);
  document.getElementById("host").textContent = tabUrl.host;
  document.getElementById("host").hidden = isCaptureUnavailable;
  const recognition = await chrome.runtime.sendMessage({ type: "recognizePage", url: currentTab.url }).catch(() => null);
  document.getElementById("company").textContent = isCaptureUnavailable
    ? "当前页面不可捕获"
    : recognition?.recognized ? recognition.label : "未识别招聘平台";
  document.getElementById("recognition").textContent = isCaptureUnavailable
    ? "请切换到招聘网站页面。"
    : recognition?.recognized ? "已识别，可开始捕获。" : "可在投递记录页尝试捕获。";
  const connected = await chrome.runtime.sendMessage({ type: "checkDashboardConnection" }).catch(() => ({ ok: false }));
  const connection = document.getElementById("connection");
  connection.lastChild.textContent = connected?.ok ? "本地助手在线" : "本地助手离线";
  connection.classList.toggle("offline", !connected?.ok);
  document.getElementById("capture-state").textContent = "就绪";

  captureState = await readStoredCaptureState(currentTab.id);
  const importState = await readStoredImportState(currentTab.id);
  await applyImportState(importState);
  render();
}

async function onPrimaryClick() {
  if (isProcessing) {
    return;
  }

  if (!currentTab?.id || isCaptureUnavailable) {
    return;
  }

  if (!captureState.recording) {
    captureState = { recording: true, requests: [] };
    setStatus("正在捕获。进入投递记录页后，返回这里保存。");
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
  const primary = document.getElementById("primary");
  document.getElementById("request-count").textContent = String(count);

  if (isProcessing) {
    document.getElementById("capture-state").textContent = "处理中";
    primary.textContent = "处理中";
    primary.disabled = true;
    return;
  }

  if (!currentTab?.id) {
    document.getElementById("capture-state").textContent = isPageUnavailable ? "不可用" : "读取中";
    primary.textContent = isPageUnavailable ? "无法捕获此页" : "正在读取";
    primary.disabled = true;
    return;
  }

  if (isCaptureUnavailable) {
    document.getElementById("capture-state").textContent = "不可用";
    primary.textContent = "仅支持招聘网页";
    primary.disabled = true;
    return;
  }

  primary.disabled = false;
  document.getElementById("capture-state").textContent = captureState.recording ? "捕获中" : "就绪";
  primary.textContent = captureState.recording
    ? "完成并保存捕获"
    : "捕获当前岗位";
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
