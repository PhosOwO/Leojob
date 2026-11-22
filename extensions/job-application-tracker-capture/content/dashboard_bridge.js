(() => {
  const REQUEST_TYPE = "jat:open-site-and-capture";
  const RESULT_TYPE = "jat:open-site-and-capture-result";
  document.documentElement.dataset.jatCaptureExtension = "connected";

  chrome.runtime.onMessage.addListener(message => {
    if (message?.type !== "autoCaptureFinished") return;
    window.postMessage({
      source: "job-application-tracker-capture-extension",
      type: "jat:auto-capture-finished",
      uploaded: message.uploaded === true,
      ok: message.ok === true,
      message: message.message || "",
      intentId: message.intentId || "",
      status: message.status || "待确认",
      tabId: message.tabId
    }, window.location.origin);
  });

  window.addEventListener("message", event => {
    if (event.source !== window || event.origin !== window.location.origin) return;
    const request = event.data;
    if (request?.source === "job-application-tracker-dashboard" && request.type === "jat:sync-tencent-job-catalog") {
      chrome.runtime.sendMessage({ type: "syncTencentJobCatalog", requestId: request.requestId, dashboardTabId: null }, response => {
        const error = chrome.runtime.lastError;
        window.postMessage({ source: "job-application-tracker-capture-extension", type: "jat:tencent-job-catalog-started", requestId: request.requestId, ok: !error && response?.ok === true, error: error?.message || response?.error || "" }, window.location.origin);
      });
      return;
    }
    if (request?.source !== "job-application-tracker-dashboard" || request.type !== REQUEST_TYPE) return;

    const postResult = (ok, captureReady, error, tabId, siteIdentityStatus, siteIdentityMessage) => {
      try {
        window.postMessage({
          source: "job-application-tracker-capture-extension",
          type: RESULT_TYPE,
          requestId: request.requestId,
          ok,
          captureReady,
          error,
          tabId,
          siteIdentityStatus,
          siteIdentityMessage,
        }, window.location.origin);
      } catch {}
    };

    try {
      chrome.runtime.sendMessage({
        type: "openSiteAndCapture",
        requestId: request.requestId,
        siteUrl: request.siteUrl,
        company: request.company,
        companyLabel: request.companyLabel || "",
        intentId: request.intentId || "",
      }, response => {
        try {
          const error = chrome.runtime.lastError;
          postResult(!error && response?.ok === true, response?.captureReady !== false,
            error?.message || response?.error || "", response?.tabId,
            response?.siteIdentityStatus || "", response?.siteIdentityMessage || "");
        } catch {
          postResult(false, false, "扩展已重新加载，请刷新 Dashboard 页面后重试。");
        }
      });
    } catch {
      postResult(false, false, "扩展已重新加载，请刷新 Dashboard 页面后重试。");
    }
  });

  chrome.runtime.onMessage.addListener(message => {
    if (message?.type !== "jobCatalogCaptureReady") return;
    window.postMessage({ source: "job-application-tracker-capture-extension", type: "jat:tencent-job-catalog-capture", ok: true, payload: message.payload }, window.location.origin);
  });
})();
