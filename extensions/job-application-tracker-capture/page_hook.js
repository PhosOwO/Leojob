(function () {
  const CAPTURE_MESSAGE_SOURCE = "job-application-tracker-capture:v2";
  const HOOK_INSTALLED_KEY = "__JOB_APPLICATION_TRACKER_CAPTURE_INSTALLED_V2__";

  if (window[HOOK_INSTALLED_KEY]) {
    return;
  }
  window[HOOK_INSTALLED_KEY] = true;

  let runtimeProbeCounter = 0;
  const originalJsonParse = JSON.parse;

  if (isJdHost(window.location.hostname)) {
    JSON.parse = function () {
      const parsed = originalJsonParse.apply(this, arguments);
      maybeEmitRuntimeProbe(parsed);
      return parsed;
    };
    installDomProbe();
  }

  if (window.location.hostname === "docs.qq.com" && window.location.pathname.startsWith("/smartsheet/")) {
    installSmartSheetDomProbe();
    requestReadOnlyOpenDocPayload();
  }

  const originalFetch = window.fetch;
  window.fetch = async function (...args) {
    const startedAt = new Date().toISOString();
    const request = normalizeFetchRequest(args);
    const response = await originalFetch.apply(this, args);
    captureResponse(request, response.clone(), startedAt);
    return response;
  };

  const originalOpen = XMLHttpRequest.prototype.open;
  const originalSend = XMLHttpRequest.prototype.send;

  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    this.__jobExcelRequest = {
      method: String(method || "GET").toUpperCase(),
      url: new URL(String(url), window.location.href).href,
    };
    return originalOpen.call(this, method, url, ...rest);
  };

  XMLHttpRequest.prototype.send = function (body) {
    const startedAt = new Date().toISOString();
    const xhr = this;
    const request = {
      ...(xhr.__jobExcelRequest || {}),
      body: parseBody(body),
    };

    xhr.addEventListener("loadend", function () {
      const contentType = xhr.getResponseHeader("content-type") || "";
      const text = typeof xhr.responseText === "string" ? xhr.responseText : "";
      emitCapture({
        ...request,
        responseStatus: xhr.status,
        responseContentType: contentType,
        responseJson: parseJsonIfPossible(text, contentType, xhr.__jobExcelRequest?.url),
        responseText: contentType.includes("application/json") ? undefined : text.slice(0, 2000),
        capturedAt: startedAt,
      });
    });

    return originalSend.call(this, body);
  };

  function normalizeFetchRequest(args) {
    const input = args[0];
    const init = args[1] || {};
    const url = input instanceof Request ? input.url : new URL(String(input), window.location.href).href;
    const method = String(init.method || (input instanceof Request ? input.method : "GET") || "GET").toUpperCase();
    const body = init.body || (input instanceof Request ? null : null);
    return {
      url,
      method,
      body: parseBody(body),
    };
  }

  async function captureResponse(request, response, capturedAt) {
    const contentType = response.headers.get("content-type") || "";
    let text = "";
    try {
      text = await response.text();
    } catch {
      text = "";
    }

    emitCapture({
      ...request,
      responseStatus: response.status,
      responseContentType: contentType,
      responseJson: parseJsonIfPossible(text, contentType, request.url),
      responseText: contentType.includes("application/json") ? undefined : text.slice(0, 2000),
      capturedAt,
    });
  }

  function emitCapture(payload) {
    window.postMessage(
      {
        source: CAPTURE_MESSAGE_SOURCE,
        payload,
      },
      "*"
    );
  }

  function parseBody(body) {
    if (!body) {
      return null;
    }
    if (typeof body === "string") {
      return parseJsonIfPossible(body, "application/json") || body;
    }
    if (body instanceof URLSearchParams) {
      return Object.fromEntries(body.entries());
    }
    if (body instanceof FormData) {
      const result = {};
      for (const [key, value] of body.entries()) {
        result[key] = typeof value === "string" ? value : "[file]";
      }
      return result;
    }
    return null;
  }

  function parseJsonIfPossible(text, contentType, requestUrl = "") {
    const isOpenDocEndpoint = /\/dop-api\/opendoc(?:\?|$)/.test(requestUrl);
    if (!text || (!isOpenDocEndpoint && !contentType.includes("json") && !text.trim().startsWith("{") && !text.trim().startsWith("["))) {
      return null;
    }
    try {
      return originalJsonParse(text);
    } catch {
      if (text.length <= 5_000_000 && isOpenDocEndpoint) {
        const callback = text.match(/^\s*[\w.$]+\((.*)\)\s*;?\s*$/s);
        if (callback) {
          try {
            const embedded = originalJsonParse(callback[1]);
            if (typeof embedded === "string") return originalJsonParse(embedded);
            if (embedded && typeof embedded === "object") return embedded;
          } catch {}
        }
      }
      return null;
    }
  }

  function maybeEmitRuntimeProbe(value) {
    const matches = collectRelevantPaths(value);
    if (!matches.length) {
      return;
    }

    runtimeProbeCounter += 1;
    emitCapture({
      url: `${window.location.origin}${window.location.pathname}#runtime-probe-${Date.now()}-${runtimeProbeCounter}`,
      method: "RUNTIME",
      type: "runtime-probe",
      body: null,
      responseStatus: 0,
      responseContentType: "application/job-application-tracker-runtime-probe+json",
      responseJson: {
        runtimeProbe: true,
        source: "JSON.parse",
        pageUrl: window.location.href,
        matches,
      },
      responseText: null,
      capturedAt: new Date().toISOString(),
    });
  }

  function installDomProbe() {
    let timer = null;
    let lastSignature = "";

    const schedule = () => {
      if (timer) {
        window.clearTimeout(timer);
      }
      timer = window.setTimeout(() => {
        timer = null;
        const probe = collectRelevantVisibleText();
        if (!probe.lines.length) {
          return;
        }
        const signature = probe.lines.map(item => item.text).join("\n");
        if (signature === lastSignature) {
          return;
        }
        lastSignature = signature;
        emitCapture({
          url: `${window.location.origin}${window.location.pathname}#dom-probe-${Date.now()}`,
          method: "DOM",
          type: "dom-probe",
          body: null,
          responseStatus: 0,
            responseContentType: "application/job-application-tracker-dom-probe+json",
          responseJson: {
            domProbe: true,
            pageUrl: window.location.href,
            lines: probe.lines,
          },
          responseText: null,
          capturedAt: new Date().toISOString(),
        });
      }, 800);
    };

    window.addEventListener("load", schedule);
    window.setTimeout(schedule, 1500);
    window.setTimeout(schedule, 3500);
    window.setTimeout(schedule, 7000);

    if (document.documentElement) {
      const observer = new MutationObserver(schedule);
      observer.observe(document.documentElement, {
        childList: true,
        subtree: true,
        characterData: true,
      });
    }
  }

  function installSmartSheetDomProbe() {
    let timer = null;
    let lastSignature = "";
    const schedule = () => {
      if (timer) window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        timer = null;
        const table = collectSmartSheetGrid();
        if (!table) return;
        const signature = JSON.stringify(table);
        if (signature === lastSignature) return;
        lastSignature = signature;
        emitCapture({
          url: `${window.location.origin}${window.location.pathname}#job-catalog-grid`,
          method: "DOM",
          type: "job-catalog-grid",
          body: null,
          responseStatus: 200,
          responseContentType: "application/job-catalog-grid+json",
          responseJson: table.headers.length && table.rows.length
            ? { jobCatalogGrid: true, complete: table.complete, rowCount: table.rows.length, headers: table.headers, rows: table.rows, diagnostic: table.diagnostic }
            : { jobCatalogGridProbe: true, diagnostic: table.diagnostic },
          responseText: null,
          capturedAt: new Date().toISOString(),
        });
      }, 900);
    };
    window.addEventListener("load", schedule);
    window.setTimeout(schedule, 1200);
    window.setTimeout(schedule, 3000);
    window.setTimeout(schedule, 6500);
    if (document.documentElement) {
      new MutationObserver(schedule).observe(document.documentElement, {
        childList: true, subtree: true, characterData: true,
      });
    }
  }

  function requestReadOnlyOpenDocPayload() {
    const documentId = window.location.pathname.split("/").filter(Boolean).pop();
    const tabId = new URLSearchParams(window.location.search).get("tab");
    if (!documentId || !tabId) return;
    const endpoint = new URL("/dop-api/opendoc", window.location.origin);
    endpoint.searchParams.set("tab", tabId);
    endpoint.searchParams.set("id", documentId);
    endpoint.searchParams.set("outformat", "1");
    endpoint.searchParams.set("normal", "1");
    window.setTimeout(() => {
      window.fetch(endpoint.href, { credentials: "include", method: "GET" }).catch(() => {});
    }, 1800);
  }

  function collectSmartSheetGrid() {
    const candidates = [...document.querySelectorAll('[role="grid"], [role="table"], table')].slice(0, 30);
    const bodyText = document.body?.innerText || "";
    const diagnostic = {
      grid_count: candidates.length,
      row_element_count: document.querySelectorAll('[role="row"], tr').length,
      body_text_length: bodyText.length,
      has_company_header: bodyText.includes("公司名称"),
      has_job_header: bodyText.includes("招聘岗位"),
      canvas_count: document.querySelectorAll("canvas").length,
    };
    for (const grid of candidates) {
      const rowElements = [...grid.querySelectorAll('[role="row"], tr')].slice(0, 501);
      const matrix = rowElements.map(row => {
        const cells = [...row.querySelectorAll('[role="columnheader"], [role="gridcell"], [role="cell"], th, td')];
        return cells.map(cell => (cell.innerText || cell.textContent || "").replace(/\s+/g, " ").trim().slice(0, 1000));
      }).filter(row => row.length);
      const headerIndex = matrix.findIndex(row => row.includes("公司名称") && row.includes("招聘岗位"));
      if (headerIndex < 0) continue;
      const headers = matrix[headerIndex];
      const rows = matrix.slice(headerIndex + 1).filter(row => row.some(Boolean)).map(row => {
        const record = {};
        headers.forEach((header, index) => { if (header) record[header] = row[index] || ""; });
        return record;
      });
      if (rows.length) {
        const declaredCount = Number(grid.getAttribute("aria-rowcount"));
        const isStaticHtmlTable = grid.tagName === "TABLE" && rowElements.length === grid.querySelectorAll("tr").length;
        const complete = isStaticHtmlTable || (Number.isInteger(declaredCount) && declaredCount > 0 && (rows.length === declaredCount || rows.length + 1 === declaredCount));
        return { headers, rows, complete, diagnostic };
      }
    }
    return { headers: [], rows: [], complete: false, diagnostic };
  }

  function collectRelevantVisibleText() {
    const text = document.body?.innerText || "";
    const rawLines = text
      .split(/\r?\n/)
      .map(line => line.replace(/\s+/g, " ").trim())
      .filter(line => line.length >= 2 && line.length <= 120);

    const lines = [];
    const seen = new Set();
    for (let index = 0; index < rawLines.length && lines.length < 60; index += 1) {
      const line = rawLines[index];
      if (!isRelevantDomLine(line) || isSensitiveLine(line)) {
        continue;
      }

      for (const nearbyIndex of [index - 1, index, index + 1]) {
        const nearbyLine = rawLines[nearbyIndex];
        if (!nearbyLine || isSensitiveLine(nearbyLine) || seen.has(nearbyLine)) {
          continue;
        }
        seen.add(nearbyLine);
        lines.push({
          index: nearbyIndex,
          text: nearbyLine,
        });
        if (lines.length >= 60) {
          break;
        }
      }
    }

    return { lines };
  }

  function isRelevantDomLine(line) {
    const lower = line.toLowerCase();
    return RELEVANT_VALUE_KEYWORDS.some(keyword => lower.includes(keyword.toLowerCase()))
      || ["岗位", "职位", "投递", "简历", "状态", "进度", "流程", "面试", "笔试", "测评", "offer"].some(keyword => line.includes(keyword));
  }

  function isSensitiveLine(line) {
    return /token|cookie|authorization|session|password|手机号|手机|身份证|邮箱|地址|验证码/i.test(line)
      || /\b1[3-9]\d{9}\b/.test(line)
      || /[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/i.test(line)
      || /\b\d{15}(\d{2}[\dXx])?\b/.test(line);
  }

  function collectRelevantPaths(value) {
    const matches = [];
    const queue = [{ value, path: "$", depth: 0 }];
    const seen = new Set();

    while (queue.length && matches.length < 80) {
      const current = queue.shift();
      if (!current || current.depth > 6) {
        continue;
      }
      const child = current.value;
      if (child && typeof child === "object") {
        if (seen.has(child)) {
          continue;
        }
        seen.add(child);
        const entries = Array.isArray(child)
          ? child.slice(0, 30).map((item, index) => [String(index), item])
          : Object.entries(child).slice(0, 80);
        for (const [key, nextValue] of entries) {
          const nextPath = `${current.path}.${key}`;
          if (isSensitiveKey(key)) {
            continue;
          }
          if (isRelevantKeyOrValue(key, nextValue)) {
            matches.push({
              path: nextPath,
              key,
              type: valueType(nextValue),
              preview: previewValue(nextValue),
            });
          }
          if (nextValue && typeof nextValue === "object") {
            queue.push({ value: nextValue, path: nextPath, depth: current.depth + 1 });
          }
        }
      }
    }

    return matches;
  }

  function isRelevantKeyOrValue(key, value) {
    const keyText = String(key).toLowerCase();
    if (RELEVANT_KEYWORDS.some(keyword => keyText.includes(keyword))) {
      return true;
    }
    if (typeof value !== "string") {
      return false;
    }
    const valueText = value.toLowerCase();
    return RELEVANT_VALUE_KEYWORDS.some(keyword => valueText.includes(keyword));
  }

  function previewValue(value) {
    if (value === null || value === undefined) {
      return "";
    }
    if (typeof value === "object") {
      return Array.isArray(value) ? `[array:${value.length}]` : "{object}";
    }
    const text = String(value).replace(/\s+/g, " ").trim();
    return text.length > 80 ? `${text.slice(0, 80)}...` : text;
  }

  function valueType(value) {
    if (Array.isArray(value)) {
      return "array";
    }
    return value === null ? "null" : typeof value;
  }

  function isSensitiveKey(key) {
    return /token|cookie|phone|mobile|email|name|realname|idcard|identity|authorization|session|password|secret|address/i.test(String(key));
  }

  function isJdHost(hostname) {
    return hostname === "jd.com" || hostname.endsWith(".jd.com");
  }

  const RELEVANT_KEYWORDS = [
    "job",
    "position",
    "apply",
    "application",
    "delivery",
    "deliver",
    "resume",
    "status",
    "stage",
    "process",
    "岗位",
    "职位",
    "投递",
    "简历",
    "状态",
    "进度",
    "流程"
  ];

  const RELEVANT_VALUE_KEYWORDS = [
    "面试",
    "笔试",
    "测评",
    "录用",
    "offer",
    "筛选",
    "投递",
    "岗位",
    "职位",
    "开发工程师"
  ];
})();
