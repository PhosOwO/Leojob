/** diagnostics helpers. */
function queueDiagnostic(tabId, code, pageUrl = "") {
  diagnosticQueue = diagnosticQueue.catch(() => {}).then(async () => {
    const values = await chrome.storage.local.get("pendingDiagnostics");
    const pending = values.pendingDiagnostics || [];
    if (pending.some(event => event.tabId === tabId && event.code === `capture.${code}`)) return;
    let company = "";
    try { company = companyFromHost(new URL(pageUrl)).company; } catch {}
    pending.push({ id: crypto.randomUUID(), tabId, code: `capture.${code}`, company });
    await chrome.storage.local.set({ pendingDiagnostics: pending.slice(-20) });
  });
  return diagnosticQueue;
}

function acknowledgeDiagnostics(events) {
  const sentIds = new Set(events.map(event => event.id));
  diagnosticQueue = diagnosticQueue.catch(() => {}).then(async () => {
    const values = await chrome.storage.local.get("pendingDiagnostics");
    await chrome.storage.local.set({ pendingDiagnostics: (values.pendingDiagnostics || []).filter(event => !sentIds.has(event.id)) });
  });
  return diagnosticQueue;
}

function safeExtensionError(error) {
  const message = String(error?.message || "读取资料失败");
  return message.includes("Failed to fetch") ? "无法连接本地 Dashboard。请确认 Dashboard 正在运行。" : message.slice(0, 240);
}
