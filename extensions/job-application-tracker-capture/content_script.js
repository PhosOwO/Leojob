if (!window.__JOB_APPLICATION_TRACKER_CAPTURE_BRIDGE_INSTALLED__) {
  window.__JOB_APPLICATION_TRACKER_CAPTURE_BRIDGE_INSTALLED__ = true;

const script = document.createElement("script");
script.src = chrome.runtime.getURL("page_hook.js");
script.onload = () => script.remove();
(document.documentElement || document.head).appendChild(script);

window.addEventListener("message", event => {
  if (event.source !== window || event.data?.source !== "job-application-tracker-capture") {
    return;
  }

  chrome.runtime.sendMessage({
    type: "pageCapturedRequest",
    payload: event.data.payload
  });
});
}
