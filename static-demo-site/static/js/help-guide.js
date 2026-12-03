(() => {
  const dialog = document.querySelector("#helpGuideDialog");
  if (!dialog) return;

  const steps = [
    {
      eyebrow: "快速上手 · 1 / 7", title: "欢迎使用", description: "了解岗位、投递和插件的基本操作。",
      content: `<div class="help-guide-callout"><strong>使用流程</strong><p>找岗位 → 官网投递 → 记录进度。</p></div>`
    },
    {
      eyebrow: "快速上手 · 2 / 7", title: "认识工作台", description: "左侧切换页面，右侧查看和操作内容。",
      content: `<ul><li><strong>投递进度</strong>：管理申请。</li><li><strong>岗位机会</strong>：筛选和收藏岗位。</li><li><strong>简历工坊 / 网申资料</strong>：维护简历和表单资料。</li></ul><button class="help-guide-action" type="button" data-guide-action="progress">打开投递进度</button>`
    },
    {
      eyebrow: "快速上手 · 3 / 7", title: "发现岗位", description: "同步岗位表，筛选感兴趣的机会。",
      content: `<ol><li>打开「岗位机会」，点击「同步岗位表」。</li><li>筛选并收藏合适的岗位。</li><li>点击「去官网投递并确认」，完成网申后回到工作台。</li></ol><button class="help-guide-action" type="button" data-guide-action="opportunities">打开岗位机会</button>`
    },
    {
      eyebrow: "插件使用 · 4 / 7", title: "安装捕获扩展", description: "扩展从招聘网站读取投递记录，更新本机进度。",
      content: `<ol><li>启动一次工作台。</li><li>Chrome 打开 <code>chrome://extensions/</code>，开启「开发者模式」。</li><li>点击「加载已解压的扩展程序」，选择 <code>extensions/job-application-tracker-capture</code> 文件夹。</li><li>按提示允许 Cookie 权限。</li></ol><p class="help-guide-note">捕获时保持工作台运行。</p>`
    },
    {
      eyebrow: "插件使用 · 5 / 7", title: "自动同步进度", description: "从工作台打开招聘网站并查询申请。",
      content: `<ol><li>选择「去官网投递并确认」或「登录并更新」。</li><li>登录招聘网站，打开个人「投递记录」页。</li><li>返回工作台查看结果。</li></ol><div class="help-guide-callout"><strong>请打开个人投递记录页</strong><p>职位列表页没有你的申请进度。找到记录显示「已记录」，否则显示「待确认」。</p></div>`
    },
    {
      eyebrow: "插件使用 · 6 / 7", title: "手动捕获", description: "自动捕获失败时，试试手动捕获。",
      content: `<ol><li>点击扩展图标，打开「岗位捕获器」。</li><li>点击「开始捕获」，打开个人投递记录页。</li><li>点击「完成并保存捕获」。</li></ol><p class="help-guide-note">无法识别时，刷新记录页后重试。</p>`
    },
    {
      eyebrow: "插件使用 · 7 / 7", title: "填写网申资料", description: "填写助手与进度捕获用途不同。",
      content: `<ol><li>先在工作台维护简历资料。</li><li>扩展中打开「填写助手」，在招聘表单页扫描。</li><li>检查匹配字段，选择「填写」或「替换」。</li></ol><div class="help-guide-callout"><strong>提交前请核对</strong><p>助手不会提交表单；上传文件和最终提交需手动完成。</p></div><button class="help-guide-action" type="button" data-guide-action="apply">打开网申资料</button>`
    }
  ];

  const eyebrow = dialog.querySelector("#helpGuideEyebrow");
  const title = dialog.querySelector("#helpGuideTitle");
  const description = dialog.querySelector("#helpGuideDescription");
  const content = dialog.querySelector("#helpGuideContent");
  const progress = dialog.querySelector("#helpGuideProgress");
  const previous = dialog.querySelector("#helpGuidePrev");
  const next = dialog.querySelector("#helpGuideNext");
  const storageKey = "jat.helpGuide.completed.v1";
  let currentStep = 0;

  function render() {
    const step = steps[currentStep];
    eyebrow.textContent = step.eyebrow;
    title.textContent = step.title;
    description.textContent = step.description;
    content.innerHTML = step.content;
    progress.style.width = `${((currentStep + 1) / steps.length) * 100}%`;
    previous.disabled = currentStep === 0;
    next.textContent = currentStep === steps.length - 1 ? "完成" : "下一步";
  }

  function openGuide() {
    currentStep = 0;
    render();
    if (!dialog.open) dialog.showModal();
  }

  function finishGuide() {
    try { localStorage.setItem(storageKey, "true"); } catch (_) {}
    dialog.close();
  }

  dialog.addEventListener("close", () => {
    try { localStorage.setItem(storageKey, "true"); } catch (_) {}
  });

  document.querySelector("#helpGuideButton")?.addEventListener("click", openGuide);
  document.querySelector("#helpGuideClose")?.addEventListener("click", () => dialog.close());
  document.querySelector("#helpGuideSkip")?.addEventListener("click", finishGuide);
  previous.addEventListener("click", () => { if (currentStep > 0) { currentStep -= 1; render(); } });
  next.addEventListener("click", () => {
    if (currentStep < steps.length - 1) { currentStep += 1; render(); }
    else finishGuide();
  });
  content.addEventListener("click", event => {
    const action = event.target.closest("[data-guide-action]")?.dataset.guideAction;
    if (!action) return;
    dialog.close();
    const selectors = {
      progress: "#progressTab",
      opportunities: '[data-opportunity-filter="全部"]',
      apply: "#resumeAutofillTab"
    };
    document.querySelector(selectors[action])?.click();
  });

  let completed = false;
  try { completed = localStorage.getItem(storageKey) === "true"; } catch (_) {}
  if (!completed) window.setTimeout(openGuide, 450);
})();
