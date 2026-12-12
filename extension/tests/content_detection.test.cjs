const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../content/content.js"), "utf8");

function makeElement(options = {}) {
  const attributes = options.attributes || {};
  const element = {
    tagName: (options.tagName || "INPUT").toUpperCase(),
    type: options.type || "text",
    name: options.name || "",
    id: options.id || "",
    placeholder: options.placeholder || "",
    autocomplete: options.autocomplete || "",
    required: Boolean(options.required),
    disabled: Boolean(options.disabled),
    labels: options.labels || [],
    value: options.value || "secret-value-must-never-be-read",
    options: options.options || [],
    getClientRects: () => options.visible === false ? [] : [{}],
    getAttribute(name) { return attributes[name] ?? ""; },
  };
  if (options.placeholder) element.getAttribute = (name) => name === "placeholder" ? options.placeholder : (attributes[name] ?? "");
  return element;
}

function inspect(elements, labelNodes = {}) {
  const document = {
    querySelectorAll: () => elements,
    getElementById: (id) => labelNodes[id] || null,
  };
  const window = {
    getComputedStyle: (element) => ({
      display: element.display || "block",
      visibility: element.visibility || "visible",
    }),
  };
  return JSON.parse(JSON.stringify(vm.runInNewContext(source, { document, window })));
}

test("collects visible labels and matching metadata for common controls without values", () => {
  const nameLabel = { innerText: "पूरा नाम / Full Name", getClientRects: () => [{}] };
  const fields = inspect([
    makeElement({ id: "person-name", name: "full_name", labels: [nameLabel], required: true }),
    makeElement({ tagName: "TEXTAREA", name: "address", placeholder: "स्थायी ठेगाना" }),
    makeElement({ tagName: "SELECT", id: "district", autocomplete: "address-level2" }),
  ]);

  assert.equal(fields.fields.length, 3);
  assert.equal(fields.fields[0].label, "पूरा नाम / Full Name");
  assert.equal(fields.fields[0].required, true);
  assert.equal(fields.fields[0].value, undefined);
  assert.equal(fields.fields[1].control_type, "textarea");
  assert.equal(fields.fields[2].control_type, "select");
  assert.equal(fields.fields[0].options.length, 0);
  assert.deepEqual(fields.nonempty_field_ids, ["field-1", "field-2", "field-3"]);
  assert.equal(JSON.stringify(fields).includes("secret-value-must-never-be-read"), false);
});

test("omits hidden and disabled controls and reports sensitive or unsupported inputs", () => {
  const fields = inspect([
    makeElement({ type: "hidden", name: "token" }),
    makeElement({ type: "text", name: "disabled", disabled: true }),
    makeElement({ type: "password", name: "password" }),
    makeElement({ type: "text", name: "card_number", autocomplete: "cc-number" }),
    makeElement({ type: "file", name: "document" }),
  ]);

  assert.deepEqual(fields.fields, []);
  assert.deepEqual(fields.skipped, [
    { control_type: "input", reason: "sensitive" },
    { control_type: "input", reason: "sensitive" },
    { control_type: "input", reason: "unsupported" },
  ]);
});
