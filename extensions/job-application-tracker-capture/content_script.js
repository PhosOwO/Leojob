(function () {
  const CAPTURE_MESSAGE_SOURCE = "job-application-tracker-capture:v2";
  const BRIDGE_INSTALLED_KEY = "__JOB_APPLICATION_TRACKER_CAPTURE_BRIDGE_INSTALLED_V2__";

  if (!window[BRIDGE_INSTALLED_KEY]) {
    window[BRIDGE_INSTALLED_KEY] = true;

    injectPageHook();

    window.addEventListener("message", event => {
      try {
        if (event.source !== window || event.data?.source !== CAPTURE_MESSAGE_SOURCE) {
          return;
        }

        sendToBackground({
          type: "pageCapturedRequest",
          payload: event.data.payload
        });
      } catch {
        // Ignore stale page messages from an extension context that has been reloaded.
      }
    });
  }

  function injectPageHook() {
    try {
      const script = document.createElement("script");
      script.src = chrome.runtime.getURL("page_hook.js");
      script.onload = () => script.remove();
      const parent = document.documentElement || document.head;
      if (parent) {
        parent.appendChild(script);
      } else {
        document.addEventListener("DOMContentLoaded", () => {
          (document.documentElement || document.head)?.appendChild(script);
        }, { once: true });
      }
    } catch {
      // The tab can outlive the extension context after reload/update.
    }
  }

  function sendToBackground(message) {
    try {
      if (!chrome || !chrome.runtime || !chrome.runtime.id) {
        return;
      }
      chrome.runtime.sendMessage(message, () => {
        // Reading lastError prevents noisy unchecked runtime errors when the extension is reloaded.
        void chrome.runtime.lastError;
      });
    } catch {
      // The page can outlive the extension context after reload/update. Ignore stale bridge messages.
    }
  }
})();
