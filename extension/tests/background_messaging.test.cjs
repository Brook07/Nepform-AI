const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../background/service-worker.js"), "utf8");

function createBackground({ sendMessage = async () => ({ ok: true, result: { filled_count: 1, skipped_count: 0, failed_count: 0 } }) } = {}) {
  const state = { tabId: 41, scripted: [], sent: [], listener: null };
  const context = {
    chrome: {
      storage: { session: { setAccessLevel() {} } },
      action: { onClicked: { addListener() {} } },
      runtime: { onMessage: { addListener(listener) { state.listener = listener; } } },
      tabs: { async query() { return [{ id: state.tabId }]; } },
      scripting: {
        async executeScript(options) {
          state.scripted.push(options);
          if (options.files) return [{ result: { fields: [{ field_id: "field-1" }] } }];
          return [{ result: { filled_count: 1, skipped_count: 0, failed_count: 0 } }];
        },
      },
    },
  };
  context.globalThis = context;
  vm.runInNewContext(source, context);
  return state;
}

function dispatch(state, message) {
  return new Promise((resolve) => {
    const keepsChannelOpen = state.listener(message, {}, resolve);
    assert.equal(keepsChannelOpen, true);
  });
}

test("scans and executes fill in the same Firefox tab", async () => {
  const state = createBackground();
  const scan = await dispatch(state, { type: "NEPFORM_INSPECT" });
  assert.equal(scan.ok, true);
  assert.deepEqual(Array.from(state.scripted[0].files), ["content/content.js", "content/fill.js"]);

  const mappings = [{ fieldId: "field-1", value: "Synthetic Name" }];
  const fill = await dispatch(state, { type: "NEPFORM_FILL", approvedFields: mappings });
  assert.equal(fill.ok, true);
  assert.equal(state.scripted[2].target.tabId, 41);
  assert.deepEqual(Array.from(state.scripted[2].args[0]), mappings);
});

test("refuses to fill a different active tab than the one that was scanned", async () => {
  const state = createBackground();
  await dispatch(state, { type: "NEPFORM_INSPECT" });
  state.tabId = 42;
  const fill = await dispatch(state, { type: "NEPFORM_FILL", approvedFields: [] });
  assert.equal(fill.ok, false);
  assert.match(fill.error, /active page changed/i);
  assert.equal(state.scripted.length, 1);
});

test("reinjects the fill logic before running it", async () => {
  const state = createBackground();
  await dispatch(state, { type: "NEPFORM_INSPECT" });
  const fill = await dispatch(state, { type: "NEPFORM_FILL", approvedFields: [] });
  assert.equal(fill.ok, true);
  assert.deepEqual(Array.from(state.scripted[1].files), ["content/content.js", "content/fill.js"]);
  assert.equal(typeof state.scripted[2].func, "function");
});
