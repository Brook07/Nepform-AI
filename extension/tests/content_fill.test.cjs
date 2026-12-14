const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../content/fill.js"), "utf8");

function makeElement({
  tag = "INPUT", type = "text", value = "", checked = false, visible = true, disabled = false,
  name = "", id = "", label = "", placeholder = "", autocomplete = "", options = [], onEvent = null,
} = {}) {
  const events = [];
  const attrs = { placeholder, autocomplete, "aria-labelledby": "", "aria-label": "", "aria-disabled": "false" };
  const element = {
    tagName: tag,
    type,
    value,
    checked,
    name,
    id,
    placeholder,
    disabled,
    visible,
    isConnected: true,
    options,
    labels: label ? [{ innerText: label, textContent: label, getClientRects: () => visible ? [{}] : [] }] : [],
    getAttribute: (key) => attrs[key] ?? "",
    getClientRects: () => visible ? [{}] : [],
    dispatchEvent(event) { events.push(event.type); onEvent?.(event, this); return true; },
    events,
  };
  return element;
}

function metadataFor(element, index) {
  const tag = element.tagName.toLowerCase();
  return {
    field_id: `field-${index + 1}`,
    control_type: tag,
    input_type: tag === "input" ? (element.type || "text").toLowerCase() : "",
    id: element.id,
    name: element.name,
    label: element.labels?.[0]?.innerText || "",
    placeholder: element.placeholder || "",
    autocomplete: element.getAttribute("autocomplete") || "",
    aria_label: element.getAttribute("aria-label") || "",
    context: "",
    form_context: "",
  };
}

function makeContext(initialElements, afterInput = null) {
  let currentElements = initialElements;
  const messageListeners = [];
  const makePrototype = () => {
    const prototype = {};
    Object.defineProperty(prototype, "value", {
      set(value) { this.value = value; },
      get() { return this.value; },
    });
    Object.defineProperty(prototype, "checked", {
      set(value) { this.checked = value; },
      get() { return this.checked; },
    });
    return prototype;
  };
  const context = {
    window: { getComputedStyle: () => ({ display: "block", visibility: "visible", opacity: "1" }) },
    HTMLInputElement: { prototype: makePrototype() },
    HTMLTextAreaElement: { prototype: makePrototype() },
    HTMLSelectElement: { prototype: makePrototype() },
    Event: class { constructor(type, init = {}) { this.type = type; Object.assign(this, init); } },
    InputEvent: class { constructor(type, init = {}) { this.type = type; Object.assign(this, init); } },
    setTimeout,
    chrome: { runtime: { onMessage: { addListener(listener) { messageListeners.push(listener); } } } },
  };
  context.globalThis = context;
  context.__NEPFORM_AI_SCAN_FIELDS = () => {
    const visibleElements = currentElements.filter((element) => element.visible !== false && !element.disabled);
    const fields = visibleElements.map(metadataFor);
    context.__NEPFORM_AI_FIELDS = new Map(visibleElements.map((element, index) => [`field-${index + 1}`, element]));
    return { fields };
  };
  if (afterInput) {
    for (const element of initialElements) {
      const previous = element.dispatchEvent;
      element.dispatchEvent = function dispatchEvent(event) {
        const result = previous.call(this, event);
        if (event.type === "input") currentElements = afterInput(this, currentElements);
        return result;
      };
    }
  }
  vm.runInNewContext(source, context);
  return { context, messageListeners, getCurrentElements: () => currentElements };
}

function itemFor(element, value, options = {}) {
  return { ...metadataFor(element, 0), fieldId: "field-1", fieldLabel: element.labels?.[0]?.innerText || "Field", value, ...options };
}

test("fills text and textarea values using native setters and bubbling events", async () => {
  const name = makeElement({ name: "full_name", id: "full-name", label: "Full Name" });
  const address = makeElement({ tag: "TEXTAREA", name: "address", id: "address", label: "Address" });
  const { context } = makeContext([name, address]);
  const result = await context.__NEPFORM_AI_FILL([
    { ...itemFor(name, "Synthetic Name"), fieldId: "field-1" },
    { ...itemFor(address, "Synthetic address"), fieldId: "field-2" },
  ]);
  assert.equal(name.value, "Synthetic Name");
  assert.equal(address.value, "Synthetic address");
  assert.deepEqual(Array.from(result.results, ({ status }) => status), ["filled", "filled"]);
  assert.deepEqual(name.events, ["input", "change"]);
  assert.deepEqual(address.events, ["input", "change"]);
  assert.equal(result.filled_count, 2);
});

test("fills select values only when an enabled exact option exists", async () => {
  const select = makeElement({ tag: "SELECT", name: "gender", id: "gender", label: "Gender", options: [
    { value: "m", textContent: "Male", disabled: false },
    { value: "f", textContent: "Female", disabled: false },
  ] });
  const { context } = makeContext([select]);
  const good = await context.__NEPFORM_AI_FILL([itemFor(select, "Male")]);
  assert.equal(select.value, "m");
  assert.equal(good.results[0].status, "filled");
  const missing = await context.__NEPFORM_AI_FILL([itemFor(select, "Other", { overwriteExisting: true })]);
  assert.equal(missing.results[0].status, "skipped");
  assert.match(missing.results[0].message, /No enabled select option/);
});

test("fills valid ISO date inputs and does not convert BS or invalid dates", async () => {
  const date = makeElement({ type: "date", name: "dob", id: "dob", label: "Date of Birth" });
  const { context } = makeContext([date]);
  const valid = await context.__NEPFORM_AI_FILL([itemFor(date, "2024-02-29", { source_field_key: "date_of_birth_ad" })]);
  assert.equal(valid.results[0].status, "filled");
  const invalid = await context.__NEPFORM_AI_FILL([itemFor(date, "2080-01-01", { source_field_key: "date_of_birth_bs", overwriteExisting: true })]);
  assert.equal(invalid.results[0].status, "skipped");
  assert.match(invalid.results[0].message, /Only an explicitly AD/);
});

test("reports missing targets and skips ambiguous duplicate metadata", async () => {
  const missingContext = makeContext([]).context;
  const missing = await missingContext.__NEPFORM_AI_FILL([{
    fieldId: "field-1", control_type: "input", input_type: "text", id: "gone", name: "gone",
    label: "Gone", placeholder: "", autocomplete: "", value: "value",
  }]);
  assert.equal(missing.results[0].status, "skipped");

  const first = makeElement({ id: "duplicate", name: "name", label: "Name" });
  const second = makeElement({ id: "duplicate", name: "name", label: "Name" });
  const ambiguousContext = makeContext([first, second]).context;
  const ambiguous = await ambiguousContext.__NEPFORM_AI_FILL([itemFor(first, "Name")]);
  assert.equal(ambiguous.results[0].status, "skipped");
  assert.match(ambiguous.results[0].message, /More than one field/);
  assert.equal(first.value, "");
  assert.equal(second.value, "");
});

test("does not fill hidden or disabled controls", async () => {
  const hidden = makeElement({ id: "hidden", name: "hidden", label: "Hidden", visible: false });
  const disabled = makeElement({ id: "disabled", name: "disabled", label: "Disabled", disabled: true });
  const { context } = makeContext([hidden, disabled]);
  const result = await context.__NEPFORM_AI_FILL([
    { ...itemFor(hidden, "hidden"), id: "hidden", name: "hidden", label: "Hidden" },
    { ...itemFor(disabled, "disabled"), id: "disabled", name: "disabled", label: "Disabled" },
  ]);
  assert.deepEqual(Array.from(result.results, ({ status }) => status), ["skipped", "skipped"]);
  assert.equal(hidden.value, "");
  assert.equal(disabled.value, "");
});

test("preserves existing values unless overwrite approval is set", async () => {
  const element = makeElement({ id: "name", name: "name", label: "Name", value: "keep this" });
  const { context } = makeContext([element]);
  const blocked = await context.__NEPFORM_AI_FILL([itemFor(element, "replace")]);
  assert.equal(blocked.results[0].status, "skipped");
  assert.equal(element.value, "keep this");
  const replaced = await context.__NEPFORM_AI_FILL([itemFor(element, "replace", { overwriteExisting: true })]);
  assert.equal(replaced.results[0].status, "filled");
  assert.equal(element.value, "replace");
});

test("blocks low-confidence suggestions and requires explicit medium-confidence approval", async () => {
  const element = makeElement({ id: "name", name: "name", label: "Name" });
  const { context } = makeContext([element]);
  const low = await context.__NEPFORM_AI_FILL([itemFor(element, "Low candidate", { confidence_band: "low" })]);
  assert.equal(low.results[0].status, "skipped");
  assert.match(low.results[0].message, /Low-confidence/);
  assert.equal(element.value, "");

  const mediumUnapproved = await context.__NEPFORM_AI_FILL([itemFor(element, "Medium candidate", { confidence_band: "medium" })]);
  assert.equal(mediumUnapproved.results[0].status, "skipped");
  const mediumApproved = await context.__NEPFORM_AI_FILL([itemFor(element, "Medium candidate", {
    confidence_band: "medium", explicitUserApproval: true,
  })]);
  assert.equal(mediumApproved.results[0].status, "filled");
  assert.equal(element.value, "Medium candidate");
});

test("re-finds a field replaced by a framework rerender and verifies its value", async () => {
  const before = makeElement({ id: "name", name: "name", label: "Name" });
  let after;
  const { context, getCurrentElements } = makeContext([before], (_element) => {
    after = makeElement({ id: "name", name: "name", label: "Name", value: "Updated by framework" });
    return [after];
  });
  const result = await context.__NEPFORM_AI_FILL([itemFor(before, "Updated by framework")]);
  assert.equal(result.results[0].status, "filled");
  assert.equal(getCurrentElements()[0], after);
  assert.equal(after.value, "Updated by framework");
});

test("reports failure instead of success when a controlled page rejects the value", async () => {
  const element = makeElement({
    id: "name",
    name: "name",
    label: "Name",
    onEvent(event, current) {
      if (event.type === "input") current.value = "";
    },
  });
  const { context } = makeContext([element]);
  const result = await context.__NEPFORM_AI_FILL([itemFor(element, "Rejected value")]);
  assert.equal(result.filled_count, 0);
  assert.equal(result.failed_count, 1);
  assert.equal(result.results[0].status, "failed");
  assert.match(result.results[0].message, /did not retain/);
});

test("content message listener returns the structured fill result", async () => {
  const element = makeElement({ id: "name", name: "name", label: "Name" });
  const { context, messageListeners } = makeContext([element]);
  assert.equal(messageListeners.length, 1);
  let response;
  const keepChannelOpen = messageListeners[0](
    { type: "NEPFORM_FILL_CONTENT", approvedFields: [itemFor(element, "Synthetic")] },
    {},
    (value) => { response = value; },
  );
  assert.equal(keepChannelOpen, true);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(response.ok, true);
  assert.equal(response.result.results[0].status, "filled");
});

test("fills a radio group only when a profile value exactly matches an option and supports undo", async () => {
  const female = makeElement({ type: "radio", name: "gender", id: "gender-f", label: "Female", value: "F" });
  const male = makeElement({ type: "radio", name: "gender", id: "gender-m", label: "Male", value: "M" });
  const group = {
    field_id: "gender-group", control_type: "input", input_type: "radio", id: "gender-f",
    name: "gender", label: "Gender", placeholder: "", autocomplete: "", aria_label: "",
    context: "Personal details", form_context: "application", options: ["F", "Female", "M", "Male"],
  };
  const { context } = makeContext([female, male]);
  context.__NEPFORM_AI_SCAN_FIELDS = () => ({ fields: [group] });
  context.__NEPFORM_AI_FIELDS = new Map([["gender-group", [female, male]]]);
  const result = await context.__NEPFORM_AI_FILL([{
    ...group, fieldLabel: "Gender", source_field_key: "gender", value: "Male",
  }]);
  assert.equal(result.filled_count, 1);
  assert.equal(male.checked, true);
  assert.equal(female.checked, false);
  const undone = await context.__NEPFORM_AI_UNDO(result.transaction_id);
  assert.equal(undone.restored_count, 1);
  assert.equal(male.checked, false);
});
