const COMPANY_BY_HOST = [
  ["campus.kuaishou.cn", { company: "kuaishou", label: "快手", mode: "auto" }],
  ["campus.jd.com", { company: "jd", label: "京东", mode: "auto" }],
  ["jobs.jd.com", { company: "jd", label: "京东", mode: "auto" }],
  ["zhaopin.jd.com", { company: "jd", label: "京东", mode: "auto" }],
  ["recruit.jd.com", { company: "jd", label: "京东", mode: "auto" }],
  ["hr.jd.com", { company: "jd", label: "京东", mode: "auto" }],
  ["join.qq.com", { company: "tencent", label: "腾讯", mode: "auto" }],
  ["campus.163.com", { company: "netease", label: "网易", mode: "auto" }],
  ["hr.163.com", { company: "netease", label: "网易", mode: "auto" }],
  ["we.dji.com", { company: "dji", label: "大疆", mode: "manual_query", provider: "moka" }],
  ["apply.careers.dji.com", { company: "dji", label: "大疆", mode: "manual_query", provider: "moka" }]
];

let currentTab = null;
let captureState = { recording: false, requests: [] };

document.addEventListener("DOMContentLoaded", async () => {
  document.getElementById("primary").addEventListener("click", onPrimaryClick);
  document.getElementById("helper-url").addEventListener("input", saveSettings);
  document.getElementById("helper-token").addEventListener("input", saveSettings);
  await loadSettings();
  await refresh();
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
    setStatus("无法读取当前标签页。请切到招聘官网页面后重试。", true);
    return;
  }

  const tabUrl = new URL(currentTab.url);
  const companyInfo = detectCompany(tabUrl);
  document.getElementById("host").textContent = tabUrl.host;
  document.getElementById("company").textContent = companyInfo?.label || "未识别";
  document.getElementById("mode").textContent = modeLabel(companyInfo?.mode || "capture");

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
    await chrome.runtime.sendMessage({ type: "startCapture", tabId: currentTab.id });
    captureState = { recording: true, requests: [] };
    setStatus("捕获中...请在官网完成一次查询，页面出现结果后再点保存。");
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
    setStatus("请先在设置里填写 helper 地址和 token。", true);
    return;
  }
  await saveSettings();

  try {
    const capture = await buildCapture();
    if (!capture.company) {
      setStatus("当前网站未识别公司，暂不写入。", true);
      return;
    }

    const response = await fetch(`${helperUrl}/import-capture`, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-job-excel-token": token
      },
      body: JSON.stringify(capture)
    });

    const result = await response.json();
    if (!response.ok || !result.ok) {
      throw new Error(result.error || `HTTP ${response.status}`);
    }

    setStatus(`已保存抓包，并更新配置：${result.capture}`);
  } catch (error) {
    setStatus(`保存失败：${error.message}`, true);
  }
}

async function buildCapture() {
  const tabUrl = new URL(currentTab.url);
  const companyInfo = detectCompany(tabUrl) || detectCompanyFromRequests(captureState.requests || []) || {};
  const cookies = await chrome.cookies.getAll({ domain: tabUrl.hostname });
  const cookieHeader = cookies.map(cookie => `${cookie.name}=${cookie.value}`).join("; ");

  return {
    company: companyInfo.company || "",
    provider: companyInfo.provider || null,
    mode: companyInfo.mode || "capture",
    pageUrl: currentTab.url,
    capturedAt: new Date().toISOString(),
    requests: (captureState.requests || []).map(request => ({
      url: request.url,
      method: request.method,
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

function detectCompanyFromRequests(requests) {
  for (const request of requests || []) {
    if (!request?.url) {
      continue;
    }
    try {
      const requestUrl = new URL(request.url);
      const companyInfo = detectCompany(requestUrl);
      if (companyInfo) {
        return companyInfo;
      }
    } catch {
      continue;
    }
  }
  return null;
}

function render() {
  const candidates = (captureState.requests || []).filter(isCandidateRequest);
  document.getElementById("candidate-count").textContent = String(candidates.length);

  const primary = document.getElementById("primary");
  primary.textContent = captureState.recording ? "停止并保存" : "开始捕获";

  const requests = document.getElementById("requests");
  requests.textContent = "";
  for (const request of captureState.requests || []) {
    const row = document.createElement("div");
    row.className = `request ${isCandidateRequest(request) ? "candidate" : ""}`;
    const status = request.responseStatus ? ` ${request.responseStatus}` : "";
    row.textContent = `${request.method || "GET"} ${new URL(request.url).pathname}${status}`;
    requests.appendChild(row);
  }
}

function detectCompany(url) {
  const host = typeof url === "string" ? url : url.hostname;
  const found = COMPANY_BY_HOST.find(([knownHost]) => host === knownHost || host.endsWith(`.${knownHost}`));
  if (found) {
    return found[1];
  }
  if (host === "jd.com" || host.endsWith(".jd.com")) {
    const path = typeof url === "string" ? "" : `${url.pathname}${url.hash}`.toLowerCase();
    if (path.includes("campus") || path.includes("job") || path.includes("recruit") || path.includes("deliver")) {
      return { company: "jd", label: "京东", mode: "auto" };
    }
  }
  return null;
}

function modeLabel(mode) {
  if (mode === "auto") {
    return "自动同步";
  }
  if (mode === "manual_query") {
    return "人工查询";
  }
  return "抓包";
}

function isCandidateRequest(request) {
  if (!request?.responseJson) {
    return false;
  }
  if (request.responseJson.runtimeProbe === true && Array.isArray(request.responseJson.matches) && request.responseJson.matches.length > 0) {
    return true;
  }
  if (request.responseJson.domProbe === true && Array.isArray(request.responseJson.lines) && request.responseJson.lines.length > 0) {
    return true;
  }
  if (isTencentApplyProcess(request)) {
    return true;
  }
  return hasApplicationList(request.responseJson);
}

function isTencentApplyProcess(request) {
  try {
    const path = new URL(request.url).pathname;
    return path.includes("/api/v1/apply/getApplyProcess")
      && Boolean(request.responseJson?.data?.positionInfo?.applyPositionTxt);
  } catch {
    return false;
  }
}

function hasApplicationList(value) {
  if (Array.isArray(value)) {
    return value.some(item => item && typeof item === "object" && hasJobAndStatus(item));
  }
  if (!value || typeof value !== "object") {
    return false;
  }
  return Object.entries(value).some(([key, child]) => {
    if (Array.isArray(child) && (key.toLowerCase().includes("application") || key.toLowerCase().includes("list"))) {
      return child.some(item => item && typeof item === "object" && hasJobAndStatus(item));
    }
    return hasApplicationList(child);
  });
}

function hasJobAndStatus(item) {
  const jobKeys = ["jobTitle", "applyPosition", "applyPositionName", "positionName", "jobName"];
  const statusKeys = ["stage", "status", "applyStatusValue", "applyStageCode", "progress"];
  return jobKeys.some(key => key in item) && statusKeys.some(key => key in item);
}

function setStatus(text, isError = false) {
  const status = document.getElementById("status");
  status.textContent = text;
  status.style.color = isError ? "#9f1239" : "#166534";
}
