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
      message: message.message || ""
    }, window.location.origin);
  });

  window.addEventListener("message", event => {
    if (event.source !== window || event.origin !== window.location.origin) return;
    const request = event.data;
    if (request?.source !== "job-application-tracker-dashboard" || request.type !== REQUEST_TYPE) return;

    chrome.runtime.sendMessage({
      type: "openSiteAndCapture",
      requestId: request.requestId,
      siteUrl: request.siteUrl,
      company: request.company,
    }, response => {
      const error = chrome.runtime.lastError;
      window.postMessage({
        source: "job-application-tracker-capture-extension",
        type: RESULT_TYPE,
        requestId: request.requestId,
        ok: !error && response?.ok === true,
        captureReady: response?.captureReady !== false,
        error: error?.message || response?.error || "",
      }, window.location.origin);
    });
  });
})();
