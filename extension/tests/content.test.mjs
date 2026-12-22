// Runs content.js and background.js against a minimal fake browser (no Chrome needed).
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const dir = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (f) => fs.readFileSync(path.join(dir, f), "utf8");

function runContent({ visible = true, src = read("content.js"), tabSwitches = 3, score = 83 } = {}) {
  const sent = [];
  let tick;
  const overlays = [];
  const doc = {
    visibilityState: visible ? "visible" : "hidden",
    addEventListener() {}, getElementById: () => null,
    createElement: () => ({ style: {}, remove() {} }),
    body: { appendChild: (el) => overlays.push(el) },
  };
  const chrome = {
    runtime: {
      lastError: null,
      sendMessage(msg, cb) {
        sent.push(msg);
        if (msg.type === "getTabSwitches") cb({ tab_switches: tabSwitches });
        if (msg.type === "collect") cb({ distraction_probability: score, model: "lstm" });
      },
    },
  };
  const ctx = {
    console: { log() {}, error() {} }, document: doc, chrome, Date,
    window: { scrollY: 120, addEventListener() {}, location: { origin: "https://example.com", href: "https://example.com/a?secret=1" } },
    setInterval: (fn) => { tick = fn; }, setTimeout: () => {}, fetch: () => { throw new Error("content script must not fetch"); },
  };
  vm.runInNewContext(src, ctx);
  return { tick: () => tick(), sent, overlays };
}

test("a tick sends one reading through the service worker, origin only, and shows the warning", () => {
  const r = runContent();
  r.tick();
  const collect = r.sent.find((m) => m.type === "collect");
  assert.ok(collect, "collect message was sent");
  assert.equal(collect.payload.url, "https://example.com");
  assert.equal(collect.payload.tab_switches, 3);
  assert.equal(r.overlays.length, 1);
});

test("hidden tabs stay silent", () => {
  const r = runContent({ visible: false });
  r.tick();
  assert.equal(r.sent.length, 0);
});

test("a low score shows no warning", () => {
  const r = runContent({ score: 20 });
  r.tick();
  assert.equal(r.overlays.length, 0);
});

test("the original script threw on every tick (payload used before it was declared)", () => {
  const original = `${read("content.js")}`.replace(/function collectAndSend\(\) \{/, 'function collectAndSend() {\n  console.log("Sending to backend:", payload);');
  const r = runContent({ src: original });
  assert.throws(() => r.tick(), /payload/);
});

test("background forwards collect to the local backend and returns its answer", async () => {
  let listener, called;
  const chrome = {
    tabs: { onActivated: { addListener() {} }, onUpdated: { addListener() {} } },
    runtime: { onMessage: { addListener: (fn) => { listener = fn; } } },
  };
  const fetchStub = async (url, opts) => { called = { url, body: JSON.parse(opts.body) }; return { json: async () => ({ distraction_probability: 55 }) }; };
  vm.runInNewContext(read("background.js"), { chrome, fetch: fetchStub, String });
  const reply = await new Promise((resolve) => {
    const keep = listener({ type: "collect", payload: { tab_switches: 1 } }, {}, resolve);
    assert.equal(keep, true);
  });
  assert.equal(called.url, "http://127.0.0.1:8000/collect");
  assert.deepEqual(reply, { distraction_probability: 55 });
});
