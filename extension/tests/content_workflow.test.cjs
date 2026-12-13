const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const contentSource = fs.readFileSync(path.join(__dirname, "../content/content.js"), "utf8");
const fillSource = fs.readFileSync(path.join(__dirname, "../content/fill.js"), "utf8");

function makeInput({ value = "", onInput = null } = {}) {
  const events = [];
  const label = {
    innerText: "Full Name",
    textContent: "Full Name",
    getClientRects: () => [{}],
  };
  return {
    tagName: "INPUT",
    type: "text",
    name: "full_name",
    id: "full-name",
    placeholder: "",
    autocomplete: "",
    required: true,
    disabled: false,
    value,
    isConnected: true,
    labels: [label],
    events,
    getAttribute(name) { return name === "autocomplete" ? "" : ""; },
    getClientRects: () => [{}],
    dispatchEvent(event) {
      events.push(event.type);
      if (event.type === "input") onInput?.(this);
      return true;
    },
  };
}

test("real scan-to-content-message fill survives a DOM rerender and verifies the replacement input", async () => {
  let currentInput;
  let replacementInput;
  currentInput = makeInput({
    onInput: () => {
      replacementInput = makeInput({ value: "Document Name" });
      currentInput.isConnected = false;
      currentInput = replacementInput;
    },
  });
  const initialInput = currentInput;
  const listeners = [];
  const inputPrototype = {};
  Object.defineProperty(inputPrototype, "value", {
    set(value) { this.value = value; },
    get() { return this.value; },
  });
  const context = {
    document: {
      querySelectorAll: () => [currentInput],
      getElementById: () => null,
    },
    window: { getComputedStyle: () => ({ display: "block", visibility: "visible", opacity: "1" }) },
    HTMLInputElement: { prototype: inputPrototype },
    HTMLTextAreaElement: { prototype: {} },
    HTMLSelectElement: { prototype: {} },
    Event: class { constructor(type, init = {}) { this.type = type; Object.assign(this, init); } },
    InputEvent: class { constructor(type, init = {}) { this.type = type; Object.assign(this, init); } },
    setTimeout,
    clearTimeout,
    chrome: { runtime: { onMessage: { addListener(listener) { listeners.push(listener); } } } },
  };
  context.globalThis = context;

  const inspection = vm.runInNewContext(contentSource, context);
  vm.runInNewContext(fillSource, context);
  assert.equal(inspection.fields.length, 1);
  assert.equal(inspection.fields[0].id, "full-name");
  assert.equal(listeners.length, 1);

  const mapping = { ...inspection.fields[0], fieldLabel: "Full Name", value: "Document Name" };
  let response;
  const keepsChannelOpen = listeners[0](
    { type: "NEPFORM_FILL_CONTENT", approvedFields: [mapping] },
    {},
    (value) => { response = value; },
  );
  assert.equal(keepsChannelOpen, true);
  await new Promise((resolve) => setTimeout(resolve, 0));

  assert.equal(response.ok, true);
  assert.equal(response.result.filled_count, 1);
  assert.equal(response.result.results[0].status, "filled");
  assert.equal(replacementInput.value, "Document Name");
  assert.deepEqual(initialInput.events, ["input", "change"]);
  assert.equal(response.result.results[0].message, "The document value was applied and verified.");
});
