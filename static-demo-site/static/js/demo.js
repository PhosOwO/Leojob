(() => {
  "use strict";

  if (new URLSearchParams(window.location.search).get("preview") === "1") {
    document.body.classList.add("demo-preview");
  }

  const uploadButton = document.querySelector("#uploadResumeButton");
  const resumeInput = document.querySelector("#resumeFile");
  if (!uploadButton || !resumeInput) return;

  const style = document.createElement("style");
  style.textContent = ".demo-data-badge { display: inline-flex; flex: 0 0 auto; align-items: center; margin-left: 8px; padding: 3px 7px; border-radius: 999px; background: var(--forest-soft); color: var(--forest); font-size: 10px; font-weight: 650; line-height: 1.3; vertical-align: middle; } body.demo-preview .status-bar { display: none !important; } body.demo-preview .application-feed-info-row h4, body.demo-preview .company-favorite-name, body.demo-preview .job-catalog-table .company-name { visibility: hidden !important; } body.demo-preview .application-company-mark { color: transparent !important; } body #resumePanel #uploadResumeButton[hidden] { display: none !important; }";
  document.head.appendChild(style);
  const brandMark = document.querySelector(".app-sidebar .brand-mark");
  if (brandMark) {
    const homeLink = document.createElement("a");
    homeLink.className = brandMark.className;
    homeLink.href = "./";
    homeLink.setAttribute("aria-label", "返回 Demo 首页");
    homeLink.title = "返回 Demo 首页";
    homeLink.textContent = brandMark.textContent;
    brandMark.replaceWith(homeLink);
  }
  const syncInfo = document.querySelector("#jobCatalogSyncInfo");
  if (syncInfo) {
    const labelDemoCatalog = () => {
      const text = syncInfo.textContent;
      if (text.includes("腾讯文档岗位表")) syncInfo.textContent = text.replace("腾讯文档岗位表", "演示岗位库");
    };
    labelDemoCatalog();
    new MutationObserver(labelDemoCatalog).observe(syncInfo, {childList: true, characterData: true, subtree: true});
  }
  const titleBlock = document.querySelector(".app-sidebar .title-block");
  if (titleBlock) {
    const badge = document.createElement("span");
    badge.className = "demo-data-badge";
    badge.textContent = "虚构数据";
    titleBlock.append(badge);
  }

  uploadButton.hidden = true;
  uploadButton.title = "演示模式使用内置虚构简历。";
  resumeInput.disabled = true;

  window.setTimeout(() => {
    try {
      const sample = new File(["演示样例"], "演示简历.md", {type: "text/markdown"});
      const transfer = new DataTransfer();
      transfer.items.add(sample);
      resumeInput.files = transfer.files;
      resumeInput.dispatchEvent(new Event("change", {bubbles: true}));
    } catch {
      const status = document.querySelector("#status");
      if (status) status.textContent = "当前浏览器无法载入演示简历，请使用新版浏览器。";
    }
  }, 80);
})();
