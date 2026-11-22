from __future__ import annotations

import shutil
import json
import struct
import subprocess
from pathlib import Path

import pytest

from jat.dashboard.page import html_page


NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is needed to verify extension behavior")


def test_extension_preserves_failed_captures_and_recovers_offline_diagnostics(tmp_path: Path):
    worker = Path(__file__).parents[1] / "extensions/job-application-tracker-capture/service_worker.js"
    harness = tmp_path / "extension-check.cjs"
    harness.write_text(r'''
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const local = {}, session = {};
function storage(values) {
  return {
    async get(keys) {
      const result = {};
      for (const key of (Array.isArray(keys) ? keys : [keys])) result[key] = structuredClone(values[key]);
      return result;
    },
    async set(update) { Object.assign(values, structuredClone(update)); },
    async remove(keys) { for (const key of (Array.isArray(keys) ? keys : [keys])) delete values[key]; }
  };
}
let mode = "offline", lastUpload, beforeSendHeaders;
const context = {
      URL, Set, Map, Promise, Date, JSON, TextEncoder, TextDecoder, setTimeout,
  crypto: require("node:crypto").webcrypto,
  importScripts(...scripts) { for (const script of scripts) if (script.startsWith("service_worker/")) vm.runInContext(fs.readFileSync(require("node:path").join(require("node:path").dirname(process.argv[2]), script), "utf8"), context, {filename: script}); },
  JobApplicationTrackerCompanyDetection: { detectCompany: () => null },
  chrome: {
    webRequest: { onBeforeSendHeaders: { addListener(listener) { beforeSendHeaders = listener; } }, onBeforeRequest: { addListener() {} }, onCompleted: { addListener() {} }, onErrorOccurred: { addListener() {} } },
        runtime: { onMessage: { addListener() {} }, getURL: () => "extension://catalog" },
        tabs: {
          onRemoved: { addListener() {} }, onUpdated: { addListener() {} },
          query: async () => [{id: 9, url: "http://127.0.0.1:8770/"}],
          get: async id => ({id, url: "https://example.test/my/apply"}),
          sendMessage: async () => {}
        },
        scripting: { unregisterContentScripts: async () => {} },
        alarms: {onAlarm: {addListener() {}}, create() {}, clear: async () => {}},
    storage: { local: storage(local), session: storage(session) },
        cookies: { getAll: async () => [], onChanged: { addListener() {} } }
  },
  async fetch(url, options) {
    if (url === "extension://catalog") return { json: async () => ({companies: [], providers: []}) };
        if (url.endsWith("/health")) return {ok: true, json: async () => ({protocol_version: 2, database: "C:/tracker/applications.sqlite3"})};
        if (url.endsWith("/api/config")) return {ok: true, json: async () => ({database: "C:/tracker/applications.sqlite3"})};
        if (url.endsWith("/extension-token")) return {ok: true, json: async () => ({token: "test-token"})};
    lastUpload = JSON.parse(options.body);
    if (mode === "offline") throw new Error("connection failed");
    if (mode === "unauthorized") return {ok: false, status: 401, json: async () => ({ok: false})};
    if (mode === "import-rejected") return {ok: false, status: 400, json: async () => ({ok: false, error:"导入失败", diagnostics_id:"diag-1"})};
    if (mode === "new-event") await context.queueDiagnostic(1, "BUFFER_TRUNCATED");
    return {ok: true, status: 200, json: async () => ({ok: true,
          summary: {status: mode === "parse-failure" ? "no_applications" : mode === "empty" ? "empty" : "synced", message: "结果", database_written: mode !== "empty", diagnostics_status: "success"}})};
  }
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), context);
(async () => {
  session["recording:9"] = true;
  const applicationUrl = "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList";
  const applicationTime = Date.now();
  beforeSendHeaders({tabId:9, requestId:"bili-web-1", url:applicationUrl,
      method:"POST", type:"xmlhttprequest", timeStamp:applicationTime,
      requestHeaders:[{name:"ajSessionId", value:"fixture-session-id"}, {name:"Cookie", value:"private-cookie"},
        {name:"User-Agent", value:"fixture-browser"}, {name:"Sec-Fetch-Site", value:"same-origin"},
        {name:"X-Appkey", value:"private-app-key"}, {name:"X-Channel", value:"campus"},
        {name:"X-Csrf", value:"private-csrf"}, {name:"X-Usertype", value:"student"}]});
  await new Promise(resolve => setTimeout(resolve, 0));
  const observed = await context.getCaptureRequests(9);
  assert.equal(observed[0].headers.ajsessionid, "fixture-session-id");
  assert.equal(observed[0].headers.cookie, undefined);
  assert.equal(observed[0].headers["user-agent"], "fixture-browser");
  assert.equal(observed[0].headers["sec-fetch-site"], "same-origin");
  assert.equal(observed[0].headers["x-appkey"], "private-app-key");
  assert.equal(observed[0].headers["x-channel"], "campus");
  assert(observed[0].requestHeaderNames.includes("cookie"));
  assert(observed[0].requestHeaderNames.includes("x-usertype"));
  session["recording:10"] = true;
  beforeSendHeaders({tabId:10, requestId:"unrelated-request", url:"https://other.example.test/api/data",
      method:"GET", type:"xmlhttprequest", timeStamp:applicationTime,
      requestHeaders:[{name:"X-Appkey", value:"private-other-app-key"}, {name:"X-Channel", value:"other"}]});
  await new Promise(resolve => setTimeout(resolve, 0));
  const unrelatedHeaders = await context.getCaptureRequests(10);
  assert.equal(unrelatedHeaders[0].headers["x-appkey"], undefined);
  assert.equal(unrelatedHeaders[0].headers["x-channel"], undefined);
  assert.deepEqual(unrelatedHeaders[0].requestHeaderNames, []);
  const safeBody = context.normalizeWebRequestBody({raw:[{bytes:new TextEncoder().encode(JSON.stringify({page:1,password:"private-password",verificationCode:"private-code"}))}]});
  assert.equal(safeBody.page, 1);
  assert.equal(safeBody.password, "[redacted]");
  assert.equal(safeBody.verificationCode, "[redacted]");
  assert.equal(JSON.stringify(safeBody).includes("private-"), false);
  const unsafeText = context.normalizeWebRequestBody({raw:[{bytes:new TextEncoder().encode("password=private-password")} ]});
  assert.equal(unsafeText.bodyType, "text");
  assert.equal(JSON.stringify(unsafeText).includes("private-password"), false);
  await context.setCaptureRequests(9, []);
  const sameRequestAt = new Date(applicationTime).toISOString();
  await context.upsertCapturedRequest(9, {requestId:"bili-web-1", source:"webRequest", url:applicationUrl, method:"POST",
    requestBody:{pageNum:1,pageSize:10}, requestBodyCaptured:true, capturedAt:sameRequestAt});
  await context.handlePageCapturedRequest(9, {captureId:"bili-page-1", url:applicationUrl, method:"POST",
    headers:{"content-type":"application/json"}, body:{pageNum:1,pageSize:10}, bodyCaptured:true, capturedAt:sameRequestAt,
    responseStatus:200, responseJson:{code:0,data:[]}, responseBodyCaptured:true, responseParseStatus:"json"});
  const correlated = await context.getCaptureRequests(9);
  assert.equal(correlated.length, 1);
  assert.equal(correlated[0].requestId, "bili-web-1");
  assert.equal(correlated[0].captureId, "bili-page-1");
  assert.equal(correlated[0].source, "page_hook+webRequest");
  assert.equal(correlated[0].headers.cookie, "private-cookie");
  await context.setCaptureRequests(9, []);
  beforeSendHeaders({tabId:9, requestId:"search-1", url:"https://jobs.bilibili.com/api/position/search",
      method:"POST", type:"xmlhttprequest", timeStamp:Date.now(), requestHeaders:[{name:"Cookie", value:"unrelated-cookie"}]});
  await new Promise(resolve => setTimeout(resolve, 0));
  const unrelated = await context.getCaptureRequests(9);
  assert.equal(unrelated[0].headers.cookie, undefined);
  await context.setCaptureRequests(9, []);
  const ambiguousAt = new Date().toISOString();
  for (const requestId of ["bili-web-2", "bili-web-3"]) {
    await context.upsertCapturedRequest(9, {requestId, source:"webRequest", url:applicationUrl, method:"POST",
      headers:{cookie:`${requestId}-cookie`}, requestBody:{pageNum:1,pageSize:10}, requestBodyCaptured:true, capturedAt:ambiguousAt});
  }
  await context.handlePageCapturedRequest(9, {captureId:"bili-page-ambiguous", url:applicationUrl, method:"POST",
    body:{pageNum:1,pageSize:10}, bodyCaptured:true, capturedAt:ambiguousAt,
    responseStatus:200, responseJson:{code:0,data:[]}, responseBodyCaptured:true, responseParseStatus:"json"});
  const ambiguous = await context.getCaptureRequests(9);
  assert.equal(ambiguous.length, 3);
  assert.equal(ambiguous.find(item => item.captureId === "bili-page-ambiguous").headers.cookie, undefined);
  await context.setCaptureRequests(9, []);
  const sameUrl = "https://jobs.example.test/api/me/applications?page=1";
  await Promise.all([
    context.upsertCapturedRequest(9, {requestId:"r-1", url:sameUrl, method:"POST", requestBody:{page:1}, requestBodyCaptured:true,
      responseStatus:500, responseJson:{code:"ERROR"}, responseCaptured:true, responseBodyCaptured:true}),
    context.upsertCapturedRequest(9, {requestId:"r-2", url:sameUrl, method:"POST", requestBody:{page:2}, requestBodyCaptured:true,
      responseStatus:200, responseJson:[], responseCaptured:true, responseBodyCaptured:true})
  ]);
  await context.upsertCapturedRequest(9, {requestId:"r-2", url:sameUrl, method:"POST", responseJson:null,
    responseCaptured:true, responseBodyCaptured:false, responseParseStatus:"body_not_captured"});
  const paired = await context.getCaptureRequests(9);
  assert.equal(paired.length, 2);
  assert.equal(paired.find(item => item.requestId === "r-1").requestBody.page, 1);
  assert.equal(paired.find(item => item.requestId === "r-1").responseStatus, 500);
  assert.equal(paired.find(item => item.requestId === "r-2").requestBody.page, 2);
  assert.deepEqual(paired.find(item => item.requestId === "r-2").responseJson, []);
  await context.upsertCapturedRequest(9, {requestId:"r-2", url:sameUrl, method:"POST", responseJson:null,
    responseCaptured:true, responseBodyCaptured:true, responseParseStatus:"json"});
  assert.equal((await context.getCaptureRequests(9)).find(item => item.requestId === "r-2").responseJson, null);
  session["requests:1"] = [{url: "https://example.test/api/apply", responseJson: {applications: []}}];
      session["autoIntent:1"] = "intent-1";
  const message = {tabId: 1, pageUrl: "https://example.test/my/apply?token=private",
    helperUrl: "http://127.0.0.1:8765", token: "private-token"};
  let result = await context.importCapture(message);
  assert.equal(result.ok, false);
  assert.equal(session["requests:1"].length, 1);
  assert.equal(local.pendingDiagnostics[0].code, "capture.HELPER_UNREACHABLE");
  assert.equal(JSON.stringify(local.pendingDiagnostics).includes("private"), false);
  mode = "unauthorized";
  result = await context.importCapture(message);
  assert.equal(result.ok, false);
  assert.equal(local.pendingDiagnostics.length, 2);
  mode = "parse-failure";
  result = await context.importCapture(message);
  assert.equal(result.ok, false);
  assert.equal(session["requests:1"].length, 1);
  assert.equal(lastUpload.diagnostics.length, 2);
  assert.equal(local.pendingDiagnostics.length, 0);
  mode = "import-rejected";
  result = await context.importCapture(message);
  assert.equal(result.ok, false);
  assert(result.message.includes("本地助手已收到捕获"));
  assert(result.message.includes("HTTP 400"));
  assert(result.message.includes("diag-1"));
  assert.equal(result.message.includes("助手运行"), false);
  assert.equal(session["requests:1"].length, 1);
  await context.queueDiagnostic(1, "LISTENER_FAILED");
  mode = "new-event";
  result = await context.importCapture(message);
  assert.equal(result.ok, true);
  assert.equal(session["requests:1"], undefined);
  assert.equal(lastUpload.diagnostics[0].code, "capture.LISTENER_FAILED");
      assert.equal(lastUpload.intent_id, "intent-1");
  assert.equal(local.pendingDiagnostics.length, 1);
  assert.equal(local.pendingDiagnostics[0].code, "capture.BUFFER_TRUNCATED");
      session["requests:1"] = [{url: "https://example.test/api/apply", responseJson: {applications: []}}];
      mode = "empty";
      result = await context.importCapture(message);
      assert.equal(result.ok, false);
      assert.equal(result.status, "待确认");
      assert.equal(result.state, "awaiting");
      assert.equal(session["requests:1"].length, 1);
})().catch(error => { console.error(error); process.exitCode = 1; });
''', encoding="utf-8")
    result = subprocess.run([NODE, str(harness), str(worker)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_dashboard_script_and_extension_are_valid_javascript(tmp_path: Path):
    script = html_page().split("<script>", 1)[1].split("</script>", 1)[0]
    path = tmp_path / "dashboard.js"
    path.write_text(script, encoding="utf-8")
    worker = Path(__file__).parents[1] / "extensions/job-application-tracker-capture/service_worker.js"
    for source in (path, worker):
        result = subprocess.run([NODE, "--check", str(source)], capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr


def test_service_worker_async_message_rejections_always_receive_a_response(tmp_path: Path):
    worker = Path(__file__).parents[1] / "extensions/job-application-tracker-capture/service_worker.js"
    harness = tmp_path / "async-message-response.cjs"
    harness.write_text(r'''
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
let onMessage;
const noOpEvent = { addListener() {} };
const context = {
  URL, Set, Map, Promise, Date, JSON, TextEncoder, TextDecoder, setTimeout, clearTimeout,
  crypto: require("node:crypto").webcrypto,
  importScripts(...scripts) { for (const script of scripts) if (script.startsWith("service_worker/")) vm.runInContext(fs.readFileSync(require("node:path").join(require("node:path").dirname(process.argv[2]), script), "utf8"), context, {filename: script}); },
  JobApplicationTrackerCompanyDetection: { detectCompany: () => null },
  chrome: {
    runtime: { onMessage: { addListener(listener) { onMessage = listener; } }, getURL: () => "extension://test" },
    webRequest: { onBeforeSendHeaders: noOpEvent, onBeforeRequest: noOpEvent, onCompleted: noOpEvent, onErrorOccurred: noOpEvent },
    tabs: { onRemoved: noOpEvent, onUpdated: noOpEvent },
    alarms: { onAlarm: noOpEvent, create() {}, clear: async () => {} },
    cookies: { onChanged: noOpEvent },
    storage: {
      session: { async set() { throw new Error("simulated storage rejection"); }, async get() { throw new Error("simulated storage rejection"); }, async remove() {} },
      local: { async get() { return {}; }, async set() {}, async remove() {} }
    }
  }
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), context);
async function dispatch(message, sender = {}) {
  const result = await new Promise(resolve => {
    assert.equal(onMessage(message, sender, resolve), true, `${message.type} must keep its asynchronous response channel open`);
  });
  assert.equal(result.ok, false, `${message.type} should return a failure response when its operation rejects`);
  assert.match(result.message || result.error || "", /simulated storage rejection/);
}
(async () => {
  await dispatch({ type: "startCapture", tabId: 7 });
  await dispatch({ type: "pageCapturedRequest", payload: {} }, { tab: { id: 7 } });
})().catch(error => { console.error(error); process.exitCode = 1; });
''', encoding="utf-8")
    result = subprocess.run([NODE, str(harness), str(worker)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_send_autofill_injects_and_probes_once_across_frames(tmp_path: Path):
    worker = Path(__file__).parents[1] / "extensions/job-application-tracker-capture/service_worker.js"
    harness = tmp_path / "autofill-frame-fanout.cjs"
    harness.write_text(r'''
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const noOpEvent = { addListener() {} };
let executeCalls = 0, messageCalls = 0;
const context = {
  URL, Set, Map, Promise, Date, JSON, TextEncoder, TextDecoder, setTimeout, clearTimeout,
  crypto: require("node:crypto").webcrypto,
  importScripts(...scripts) { for (const script of scripts) if (script.startsWith("service_worker/")) vm.runInContext(fs.readFileSync(require("node:path").join(require("node:path").dirname(process.argv[2]), script), "utf8"), context, {filename: script}); },
  JobApplicationTrackerCompanyDetection: { detectCompany: () => null },
  chrome: {
    runtime: { onMessage: noOpEvent, getURL: () => "extension://test" },
    webRequest: { onBeforeSendHeaders: noOpEvent, onBeforeRequest: noOpEvent, onCompleted: noOpEvent, onErrorOccurred: noOpEvent },
    tabs: {
      onRemoved: noOpEvent, onUpdated: noOpEvent,
      async sendMessage(_tabId, message, options) {
        messageCalls += 1;
        assert.equal(message.type, "jatAutofillV119");
        assert.ok(Number.isInteger(options.frameId));
        if (options.frameId === 2) throw new Error("simulated inaccessible child frame");
        return { ok: true, scanOnly: true, scan: { total: 1, fields: [] }, frameHost: `frame-${options.frameId}` };
      }
    },
    webNavigation: { async getAllFrames() { return [0, 1, 2].map(frameId => ({ frameId, url: `https://frame-${frameId}.test` })); } },
    scripting: { async executeScript({ target, func, files }) {
      executeCalls += 1;
      assert.equal(JSON.stringify(target), JSON.stringify({ tabId: 7, allFrames: true }));
      if (func) return [0, 1, 2].map(frameId => ({ frameId, result: { host: `frame-${frameId}.test`, controls: 1, rawControls: 1, formRoot: true } }));
      assert.equal(JSON.stringify(files), JSON.stringify(["lib/profile_taxonomy.js", "content/autofill_content.js"]));
      return [];
    } },
    alarms: { onAlarm: noOpEvent, create() {}, clear: async () => {} },
    cookies: { onChanged: noOpEvent },
    storage: { session: {}, local: {} }
  }
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), context);
(async () => {
  const result = await context.sendAutofill(7, { type: "jatAutofillV119", scanOnly: true });
  assert.equal(executeCalls, 2, "probe and content scripts should be injected once for all frames");
  assert.equal(messageCalls, 3, "each frame still needs its own message response");
  assert.equal(result.frames, 2);
  assert.equal(result.frameFailures.length, 1);
  assert.equal(result.frameFailures[0].frameHost, "frame-2.test");
})().catch(error => { console.error(error); process.exitCode = 1; });
''', encoding="utf-8")
    result = subprocess.run([NODE, str(harness), str(worker)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_popup_shows_import_failure_and_keeps_captured_requests(tmp_path: Path):
    popup = Path(__file__).parents[1] / "extensions/job-application-tracker-capture/ui/popup.js"
    harness = tmp_path / "popup-check.cjs"
    harness.write_text(r'''
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const session = {"recording:7": false, "requests:7": [{url:"https://jobs.test/api/apply",method:"POST"}], "import:7": {}};
const elements = Object.fromEntries(["primary", "capture-state", "request-count", "status"].map(id => [id, {textContent:"", style:{}, disabled:false}]));
const context = {
  document: {addEventListener(){}, getElementById(id){return elements[id];}},
  chrome: {
    storage:{session:{async get(keys){const out={};for(const key of keys)out[key]=session[key];return out;},async remove(keys){for(const key of keys)delete session[key];}}},
    runtime:{async sendMessage(message){
      if(message.type==="clearCapture"){delete session["recording:7"];delete session["requests:7"];return {ok:true};}
      assert.equal(message.type,"startCapture");session["recording:7"]=true;session["requests:7"]=[];return {ok:true};
    }}
  },
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), context);
vm.runInContext("currentTab={id:7,url:'https://jobs.test/apply'}; applyImportResult({state:'error',message:'数据库写入失败'})", context).then(() => {
  assert.equal(elements.status.textContent, "数据库写入失败");
  assert.equal(elements["request-count"].textContent, "0");
  assert.equal(elements.primary.textContent, "捕获当前岗位");
  assert.equal(session["requests:7"], undefined);
  return vm.runInContext("onPrimaryClick()", context);
}).then(() => {
  assert.equal(session["recording:7"], true);
  assert.equal(session["requests:7"].length, 0);
  assert.equal(elements.primary.textContent, "完成并保存捕获");
}).catch(error => {console.error(error);process.exitCode=1;});
''', encoding="utf-8")
    result = subprocess.run([NODE, str(harness), str(popup)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_extension_manifest_icons_exist_at_declared_sizes():
    extension = Path(__file__).parents[1] / "extensions/job-application-tracker-capture"
    manifest = json.loads((extension / "manifest.json").read_text(encoding="utf-8"))
    for size, relative_path in manifest["icons"].items():
        icon_path = extension / relative_path
        assert icon_path.exists()
        width, height = struct.unpack(">II", icon_path.read_bytes()[16:24])
        assert (width, height) == (int(size), int(size))
    assert manifest["action"]["default_icon"]["16"] == manifest["icons"]["16"]


def test_extension_recognizes_personal_apply_requests_and_injects_after_login_navigation(tmp_path: Path):
    worker = Path(__file__).parents[1] / "extensions/job-application-tracker-capture/service_worker.js"
    harness = tmp_path / "extension-navigation.cjs"
    harness.write_text(r'''
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const session = {"autoCapture:7": true, "autoSession:7": {company:"acme", siteUrl:"https://jobs.acme.test"}};
function storage(values) { return {async get(keys) { const result={}; for(const key of (Array.isArray(keys)?keys:[keys])) result[key]=values[key]; return result; }, async set(update){Object.assign(values,update);}, async remove(keys){for(const key of (Array.isArray(keys)?keys:[keys])) delete values[key];}}; }
let injected = 0;
const context = {URL, Set, Map, Promise, Date, JSON, setTimeout, clearTimeout, importScripts(...scripts) { for (const script of scripts) if (script.startsWith("service_worker/")) vm.runInContext(fs.readFileSync(require("node:path").join(require("node:path").dirname(process.argv[2]), script), "utf8"), context, {filename: script}); },
 JobApplicationTrackerCompanyDetection:{detectCompany(url){return url.hostname.endsWith("acme.test")?{company:"acme"}:null;}},
 chrome:{webRequest:{onBeforeSendHeaders:{addListener(){}} ,onBeforeRequest:{addListener(){}},onCompleted:{addListener(){}},onErrorOccurred:{addListener(){}}},runtime:{onMessage:{addListener(){}},getURL:()=>"extension://catalog"},
 storage:{session:storage(session),local:storage({})},cookies:{onChanged:{addListener(){}},getAll:async()=>[]},
 tabs:{onRemoved:{addListener(){}},onUpdated:{addListener(){}},get:async()=>({url:"https://login.acme.test/redirect"})},
 scripting:{executeScript:async()=>{injected++;},unregisterContentScripts:async()=>{}},
 alarms:{onAlarm:{addListener(){}},create(){},clear:async()=>{}}},
 async fetch(){return {json:async()=>({companies:[{key:"acme",domains:["jobs.acme.test"],provider:"custom"}],providers:[]})};}};
vm.createContext(context); vm.runInContext(fs.readFileSync(process.argv[2],"utf8"),context);
(async()=>{
 assert.equal(context.isPersonalApplicationUrl("/api/my-apply/list"),true);
 assert.equal(context.isPersonalApplicationUrl("/api/jobs/recommend"),false);
 await context.injectAutoCaptureForNavigation(7);
 assert.equal(injected,2);
})().catch(error=>{console.error(error);process.exitCode=1;});
''', encoding="utf-8")
    result = subprocess.run([NODE, str(harness), str(worker)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_shared_ats_capture_does_not_require_dashboard_company_context(tmp_path: Path):
    worker = Path(__file__).parents[1] / "extensions/job-application-tracker-capture/service_worker.js"
    harness = tmp_path / "shared-ats-company.cjs"
    harness.write_text(r'''
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const session = {
  "autoSession:7": {company:"acme", companyLabel:"Acme", provider:"mokahr", mode:"auto", siteUrl:"https://app.mokahr.com"},
  "requests:7": [], "requests:8": []
};
function storage(values) { return {async get(keys) { const result={}; for(const key of (Array.isArray(keys)?keys:[keys])) result[key]=values[key]; return result; }, async set(update){Object.assign(values,update);}, async remove(keys){for(const key of (Array.isArray(keys)?keys:[keys])) delete values[key];}}; }
const noOpEvent = {addListener(){}};
const context = {
  URL, Set, Map, Promise, Date, JSON, TextEncoder, TextDecoder, setTimeout, clearTimeout,
  crypto: require("node:crypto").webcrypto,
  importScripts(...scripts) { for (const script of scripts) if (script.startsWith("service_worker/")) vm.runInContext(fs.readFileSync(require("node:path").join(require("node:path").dirname(process.argv[2]), script), "utf8"), context, {filename: script}); },
  JobApplicationTrackerCompanyDetection: {detectCompany(){return {company:"",label:"MokaHR",provider:"mokahr",mode:"auto"};}},
  chrome: {
    webRequest: {onBeforeSendHeaders:noOpEvent,onBeforeRequest:noOpEvent,onCompleted:noOpEvent,onErrorOccurred:noOpEvent},
    runtime: {onMessage:noOpEvent,getURL:()=>"extension://catalog"},
    tabs: {onRemoved:noOpEvent,onUpdated:noOpEvent},
    alarms: {onAlarm:noOpEvent,create(){},clear:async()=>{}},
    scripting: {executeScript:async()=>{},unregisterContentScripts:async()=>{}},
    storage: {session:storage(session),local:storage({})},
    cookies: {onChanged:noOpEvent,getAll:async()=>[]}
  },
  async fetch(){return {json:async()=>({companies:[],providers:[{key:"mokahr",label:"MokaHR",domains:["app.mokahr.com"]}]})};}
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[2],"utf8"),context);
(async()=>{
  const automatic = await context.buildCapture(7,"https://app.mokahr.com/campus_apply/acme/96064");
  assert.equal(automatic.company,"acme");
  assert.equal(automatic.companyLabel,"Acme");
  assert.equal(automatic.provider,"mokahr");
  const manual = await context.buildCapture(8,"https://app.mokahr.com/campus_apply/acme/96064");
  assert.ok(manual.company);
  assert.equal(manual.provider,"mokahr");
  assert.equal(context.isRelevantAutoCaptureResponse({
    url:"https://app.mokahr.com/api/outer/ats-apply/personal-center/applications",
    responseStatus:200, responseJson:null, responseBodyCaptured:true,
    responseParseStatus:"non_json", responseBodySize:128
  }),true);
})().catch(error=>{console.error(error);process.exitCode=1;});
''', encoding="utf-8")
    result = subprocess.run([NODE, str(harness), str(worker)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
