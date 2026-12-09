const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "../web/lab.html"), "utf8");

function deferred() {
  let resolve, reject;
  const promise = new Promise((ok, fail) => { resolve = ok; reject = fail; });
  return {promise, resolve, reject};
}

test("polling waits for requests to finish and retries failed initial loads", async () => {
  const source = html.slice(html.indexOf("    let systemLoaded = false;"), html.indexOf("    if (systemId) pollSystem();"));
  const initial = deferred();
  const scheduled = [];
  const errors = [];
  let loads = 0, refreshes = 0;
  const context = {
    loadSystem: () => { loads++; return loads === 1 ? initial.promise : Promise.resolve(); },
    refreshLatest: () => { refreshes++; return Promise.resolve(); },
    document: {getElementById: () => null},
    showError: error => errors.push(error.message),
    window: {setTimeout: (callback, delay) => scheduled.push({callback, delay})},
  };
  vm.runInNewContext(source, context);
  const first = context.pollSystem();
  assert.equal(loads, 1);
  assert.equal(scheduled.length, 0);
  initial.reject(new Error("unavailable"));
  await first;
  assert.deepEqual(errors, ["unavailable"]);
  assert.equal(scheduled[0].delay, 15000);
  await scheduled.shift().callback();
  assert.equal(loads, 2);
  await scheduled.shift().callback();
  assert.equal(refreshes, 1);
});

test("manual and scheduled refreshes share one in-flight request", async () => {
  const source = html.slice(html.indexOf("    let refreshPromise = null;"), html.indexOf("    async function refreshLatestOnce()"));
  const pending = deferred();
  let calls = 0;
  const context = {refreshLatestOnce: () => { calls++; return pending.promise; }};
  vm.runInNewContext(source, context);
  const first = context.refreshLatest();
  assert.equal(context.refreshLatest(), first);
  assert.equal(calls, 1);
  pending.resolve();
  await first;
  await context.refreshLatest();
  assert.equal(calls, 2);
});

test("hung requests time out and release the timeout timer", async () => {
  const source = html.slice(html.indexOf("    async function getJson("), html.indexOf("    function showError("));
  let onTimeout, cleared = false;
  const context = {
    AbortController,
    fetch: (_url, {signal}) => new Promise((_resolve, reject) => {
      signal.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), {name: "AbortError"})));
    }),
    window: {
      setTimeout: (callback, delay) => { assert.equal(delay, 20000); onTimeout = callback; return 1; },
      clearTimeout: id => { assert.equal(id, 1); cleared = true; },
    },
  };
  vm.runInNewContext(source, context);
  const request = context.getJson("/latest");
  onTimeout();
  await assert.rejects(request, /timed out/);
  assert.equal(cleared, true);
});
