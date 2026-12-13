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
      tabs: {
        async query() { return [{ id: state.tabId }]; },
        async sendMessage(tabId, message, options) {
          state.sent.push({ tabId, message, options });
          return sendMessage(tabId, message);
        },
      },
      scripting: {
        async executeScript(options) {
          state.scripted.push(options);
          return [{ result: { fields: [{ field_id: "field-1" }] } }];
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

test("scans with the Firefox content scripts and routes fill to the scanned tab listener", async () => {
  const state = createBackground();
  const scan = await dispatch(state, { type: "NEPFORM_INSPECT" });
  assert.equal(scan.ok, true);
  assert.deepEqual(Array.from(state.scripted[0].files), ["content/content.js", "content/fill.js"]);

  const mappings = [{ fieldId: "field-1", value: "Synthetic Name" }];
  const fill = await dispatch(state, { type: "NEPFORM_FILL", approvedFields: mappings });
  assert.equal(fill.ok, true);
  assert.equal(state.sent[0].tabId, 41);
  assert.equal(state.sent[0].options.frameId, 0);
  assert.equal(state.sent[0].message.type, "NEPFORM_FILL_CONTENT");
  assert.deepEqual(Array.from(state.sent[0].message.approvedFields), mappings);
});

test("refuses to fill a different active tab than the one that was scanned", async () => {
  const state = createBackground();
  await dispatch(state, { type: "NEPFORM_INSPECT" });
  state.tabId = 42;
  const fill = await dispatch(state, { type: "NEPFORM_FILL", approvedFields: [] });
  assert.equal(fill.ok, false);
  assert.match(fill.error, /active page changed/i);
  assert.equal(state.sent.length, 0);
});

test("returns content-script messaging failures to the popup", async () => {
  const state = createBackground({
    sendMessage: async () => { throw new Error("No receiving content script"); },
  });
  await dispatch(state, { type: "NEPFORM_INSPECT" });
  const fill = await dispatch(state, { type: "NEPFORM_FILL", approvedFields: [] });
  assert.equal(fill.ok, false);
  assert.equal(fill.error, "No receiving content script");
});
