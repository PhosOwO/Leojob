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
let mode = "offline", lastUpload;
const context = {
      URL, Set, Map, Promise, Date, JSON, setTimeout,
  crypto: require("node:crypto").webcrypto,
  importScripts() {},
  JobApplicationTrackerCompanyDetection: { detectCompany: () => null },
  chrome: {
    webRequest: { onBeforeSendHeaders: { addListener() {} } },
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
    if (mode === "new-event") await context.queueDiagnostic(1, "BUFFER_TRUNCATED");
    return {ok: true, status: 200, json: async () => ({ok: true,
          summary: {status: mode === "parse-failure" ? "no_applications" : mode === "empty" ? "empty" : "synced", message: "结果", database_written: mode !== "empty", diagnostics_status: "success"}})};
  }
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), context);
(async () => {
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
const context = {URL, Set, Map, Promise, Date, JSON, setTimeout, clearTimeout, importScripts(){},
 JobApplicationTrackerCompanyDetection:{detectCompany(url){return url.hostname.endsWith("acme.test")?{company:"acme"}:null;}},
 chrome:{webRequest:{onBeforeSendHeaders:{addListener(){}}},runtime:{onMessage:{addListener(){}},getURL:()=>"extension://catalog"},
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
 assert.equal(injected,1);
})().catch(error=>{console.error(error);process.exitCode=1;});
''', encoding="utf-8")
    result = subprocess.run([NODE, str(harness), str(worker)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
