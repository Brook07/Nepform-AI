const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../content/fill.js"), "utf8");

function makeElement({tag = "INPUT", type = "text", value = "", visible = true, disabled = false, name = "", options = []} = {}) {
  const events = [];
  const element = {
    tagName: tag,
    type,
    value,
    name,
    id: "",
    placeholder: "",
    disabled,
    isConnected: true,
    options,
    getAttribute: () => "",
    getClientRects: () => visible ? [{}] : [],
    dispatchEvent: (event) => events.push(event.type),
    events,
  };
  return element;
}

function runFill(fields, items) {
  const inputPrototype = {value: ""};
  Object.defineProperty(inputPrototype, "value", {set(value) { this._value = value; }, get() { return this._value; }});
  const textareaPrototype = {value: ""};
  Object.defineProperty(textareaPrototype, "value", {set(value) { this._value = value; }, get() { return this._value; }});
  const context = {
    globalThis: {},
    window: {getComputedStyle: () => ({display: "block", visibility: "visible", opacity: "1"})},
    HTMLInputElement: {prototype: inputPrototype},
    HTMLTextAreaElement: {prototype: textareaPrototype},
    Event: class { constructor(type) { this.type = type; } },
  };
  context.globalThis = context;
  context.__NEPFORM_AI_FIELDS = new Map(Object.entries(fields));
  vm.runInNewContext(source, context);
  return context.__NEPFORM_AI_FILL(items);
}

test("fills only approved text and textarea values and dispatches events without submission", () => {
  const name = makeElement();
  const address = makeElement({tag: "TEXTAREA"});
  const rejected = makeElement();
  const result = runFill({"name": name, "address": address, "rejected": rejected}, [
    {fieldId: "name", value: "Synthetic Name"},
    {fieldId: "address", value: "Synthetic address"},
  ]);
  assert.deepEqual(Array.from(result.filled), ["name", "address"]);
  assert.equal(name._value, "Synthetic Name");
  assert.equal(address._value, "Synthetic address");
  assert.equal(rejected.value, "");
  assert.deepEqual(Array.from(name.events), ["input", "change"]);
});

test("preserves nonempty values unless explicit overwrite approval is sent", () => {
  const element = makeElement({value: "keep this"});
  const blocked = runFill({field: element}, [{fieldId: "field", value: "replace"}]);
  assert.equal(element.value, "keep this");
  assert.match(blocked.skipped[0], /existing value preserved/);
  const replaced = runFill({field: element}, [{fieldId: "field", value: "replace", overwriteExisting: true}]);
  assert.equal(replaced.filled[0], "field");
  assert.equal(element._value, "replace");
});

test("fills select by exact option label/value and rejects missing options", () => {
  const select = makeElement({tag: "SELECT", options: [
    {value: "m", textContent: "Male", disabled: false},
    {value: "f", textContent: "Female", disabled: false},
  ]});
  const result = runFill({gender: select}, [{fieldId: "gender", value: "Male"}]);
  assert.equal(select.value, "m");
  assert.deepEqual(Array.from(result.filled), ["gender"]);
  const noOption = runFill({gender: select}, [{fieldId: "gender", value: "Other", overwriteExisting: true}]);
  assert.match(noOption.skipped[0], /no matching option/);
});

test("skips dynamic, hidden, disabled, password and unsupported submit controls", () => {
  const detached = makeElement(); detached.isConnected = false;
  const hidden = makeElement({visible: false});
  const disabled = makeElement({disabled: true});
  const password = makeElement({type: "password"});
  const submit = makeElement({type: "submit"});
  const result = runFill({detached, hidden, disabled, password, submit}, [
    ...["detached", "hidden", "disabled", "password", "submit"].map((fieldId) => ({fieldId, value: "synthetic", overwriteExisting: true})),
  ]);
  assert.deepEqual(Array.from(result.filled), []);
  assert.equal(result.skipped.length, 5);
  assert.equal(typeof result.submit, "undefined");
});
