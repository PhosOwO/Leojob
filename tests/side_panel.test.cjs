const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const test = require("node:test");

const sourcePath = path.join(__dirname, "..", "extensions", "job-application-tracker-capture", "ui", "side_panel.js");
const context = {
  document: { addEventListener() {} },
  Intl,
  Date,
  Number,
  String,
  Map,
  Set,
  Array,
  Math,
  URL,
  Promise,
  setTimeout,
  clearTimeout,
};
context.globalThis = context;
vm.runInNewContext(fs.readFileSync(sourcePath, "utf8"), context, { filename: sourcePath });

test("empty collection explains pages with no recognized controls", () => {
  assert.match(context.emptyCollectionFeedback({ candidateCount: 0, knownCount: 0, unreadableCount: 0, unlabeledCount: 0 }), /没有发现可检查的表单控件/);
});

test("empty collection explains fields already represented in the profile", () => {
  assert.match(context.emptyCollectionFeedback({ candidateCount: 3, knownCount: 3, unreadableCount: 0, unlabeledCount: 0 }), /3 个字段已有资料/);
});

test("empty collection explains unreadable and unlabeled controls together", () => {
  const message = context.emptyCollectionFeedback({ candidateCount: 4, knownCount: 1, unreadableCount: 2, unlabeledCount: 1 });
  assert.match(message, /2 个字段暂时无法读取/);
  assert.match(message, /1 个控件暂时无法识别字段名称/);
});

test("empty collection has a fallback for unclassified controls", () => {
  assert.match(context.emptyCollectionFeedback({ candidateCount: 2, knownCount: 0, unreadableCount: 0, unlabeledCount: 0 }), /没有可安全收集的资料/);
});

test("legacy empty collection responses retain a useful fallback", () => {
  assert.match(context.emptyCollectionFeedback(null, 2), /2 个字段暂时无法读取值/);
  assert.match(context.emptyCollectionFeedback(null, 0), /没有发现 Dashboard 中缺少的已填写资料/);
});

test("profile timestamp formatting handles valid and invalid timestamps", () => {
  assert.notEqual(context.formatProfileTime("2026-11-19T08:30:00+08:00"), "时间未知");
  assert.equal(context.formatProfileTime("not-a-date"), "时间未知");
});

test("fill diagnostics show module, one-based record, source, and reason without values", () => {
  const details = context.diagnosticDetails({
    module: "education",
    recordIndex: 1,
    source: "本地规则匹配",
    reason: "控件未接受填写",
    value: "不应显示的资料值",
  });

  assert.deepEqual(Array.from(details), ["教育经历", "第 2 条", "来源：本地规则匹配", "控件未接受填写"]);
  assert.equal(details.some(part => part.includes("不应显示的资料值")), false);
});

test("fill diagnostics tolerate partial metadata and do not duplicate source and reason", () => {
  assert.deepEqual(Array.from(context.diagnosticDetails({ module: "future_module", recordIndex: 0 })), ["future_module", "第 1 条"]);
  assert.deepEqual(Array.from(context.diagnosticDetails({ source: "语义匹配", reason: "语义匹配" })), ["语义匹配"]);
  assert.deepEqual(Array.from(context.diagnosticDetails({ recordIndex: "bad" })), []);
  assert.deepEqual(Array.from(context.diagnosticDetails({ recordIndex: "" })), []);
  assert.deepEqual(Array.from(context.diagnosticDetails({ recordIndex: "   " })), []);
});

test("custom fields deduplicate against canonical values but retain different values", () => {
  const profile = {
    basic: { political_status: "党员" },
    application_extra: {
      education_rank: "前 10%",
      custom_fields: {
        duplicate: {
          label: "政治面貌",
          value: "党员",
          module: "basic",
          scope: "module",
          record_index: 0,
          values: {},
          source_host: "jobs.example",
          source_section: "Basic information",
          collected_at: "2026-11-19T08:30:00+08:00",
        },
        distinct: {
          label: "政治面貌",
          value: "群众",
          module: "other",
          scope: "module",
          record_index: 0,
          source_host: "jobs.example",
          collected_at: "2026-11-19T08:30:00+08:00",
        },
      },
    },
  };
  context.testProfile = profile;
  vm.runInNewContext("profile = testProfile", context);
  const extra = profile.application_extra;

  const entries = context.flattenEntries(extra, "", "application_extra");
  const customEntries = Array.from(entries).filter(entry => entry.custom);
  const canonicalSignatures = context.canonicalProfileSignatures();
  const visibleCustom = customEntries.filter(entry => !context.isCanonicalDuplicate(entry, canonicalSignatures));
  const renderedCustom = Array.from(visibleCustom, entry => ({ label: entry.label, value: entry.value }));
  const ordinary = Array.from(entries).filter(entry => !entry.custom).map(entry => ({ key: entry.key, value: entry.value }));

  assert.equal(JSON.stringify(renderedCustom), JSON.stringify([{ label: "政治面貌", value: "群众" }]));
  assert.equal(JSON.stringify(ordinary), JSON.stringify([{ key: "education_rank", value: "前 10%" }]));
  assert.equal(Array.from(entries).some(entry => ["module", "scope", "record_index", "source_host", "source_section", "collected_at"].includes(entry.key)), false);
});
