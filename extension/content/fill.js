(() => {
  const metadataKeys = [
    "control_type", "input_type", "id", "name", "label", "placeholder", "autocomplete",
  ];

  function sameField(scanned, expected) {
    return metadataKeys.every((key) => scanned[key] === expected[key]);
  }

  function locateField(expected) {
    const stableIdentity = [expected.id, expected.name, expected.label, expected.placeholder, expected.autocomplete]
      .some((value) => typeof value === "string" && value.trim());
    if (!stableIdentity || typeof globalThis.__NEPFORM_AI_SCAN_FIELDS !== "function") {
      return { error: "The field has no stable identifier. It was left unchanged." };
    }

    const inspection = globalThis.__NEPFORM_AI_SCAN_FIELDS();
    const matches = inspection.fields.filter((field) => sameField(field, expected));
    if (matches.length === 0) {
      return { error: "The field is no longer visible, enabled, or identical to the scanned field." };
    }
    if (matches.length > 1) {
      return { error: "More than one field matches this label and metadata, so it was left unchanged." };
    }
    const element = globalThis.__NEPFORM_AI_FIELDS?.get(matches[0].field_id);
    if (!element?.isConnected) {
      return { error: "The field changed during the scan and could not be re-identified." };
    }
    return { field: matches[0], element };
  }

  function validISODate(value) {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
    if (!match) return false;
    const year = Number(match[1]);
    const month = Number(match[2]);
    const day = Number(match[3]);
    if (year < 1 || month < 1 || month > 12) return false;
    const leapYear = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    const daysInMonth = [31, leapYear ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    return day >= 1 && day <= daysInMonth[month - 1];
  }

  function resultRecord(item, status, message) {
    return {
      field: item.fieldLabel || item.label || item.field_id || item.fieldId,
      field_id: item.field_id || item.fieldId,
      status,
      message,
    };
  }

  function waitForPageUpdate() {
    return new Promise((resolve) => {
      if (typeof requestAnimationFrame === "function") {
        let completed = false;
        let timeoutId = null;
        const finish = () => {
          if (completed) return;
          completed = true;
          if (timeoutId !== null) clearTimeout(timeoutId);
          resolve();
        };
        timeoutId = setTimeout(finish, 80);
        requestAnimationFrame(finish);
      } else {
        setTimeout(resolve, 0);
      }
    });
  }

  async function fillDocumentValues(items) {
    const results = [];
    for (const item of items) {
      const located = locateField(item);
      if (!located.field) {
        results.push(resultRecord(item, "skipped", located.error));
        continue;
      }

      let { field, element } = located;
      const tag = field.control_type;
      const inputType = field.input_type;
      if (element.disabled || element.getAttribute("aria-disabled") === "true") {
        results.push(resultRecord(item, "skipped", "The field is disabled."));
        continue;
      }
      if (element.value && !item.overwriteExisting) {
        results.push(resultRecord(item, "skipped", "The existing value was preserved."));
        continue;
      }
      if (tag === "input" && inputType === "date") {
        if (!String(item.source_field_key || "").endsWith("_ad")) {
          results.push(resultRecord(item, "skipped", "This date input expects a Gregorian date. Only an explicitly AD document value can be used; no date conversion was attempted."));
          continue;
        }
        if (!validISODate(item.value)) {
          results.push(resultRecord(item, "skipped", "The AD document value is not an exact YYYY-MM-DD date; no date conversion was attempted."));
          continue;
        }
      }

      let valueToApply = item.value;
      if (tag === "select") {
        const wanted = item.value.trim().normalize("NFC").toLocaleLowerCase();
        const option = Array.from(element.options).find((candidate) => (
          !candidate.disabled
          && [candidate.value, candidate.textContent.trim()].some((value) => value.normalize("NFC").toLocaleLowerCase() === wanted)
        ));
        if (!option) {
          results.push(resultRecord(item, "skipped", "No enabled select option exactly matches the document value."));
          continue;
        }
        valueToApply = option.value;
      }

      const prototype = tag === "textarea"
        ? HTMLTextAreaElement.prototype
        : tag === "select" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(prototype, "value")?.set;
      if (!setter) {
        results.push(resultRecord(item, "failed", "The browser does not expose a native value setter for this control."));
        continue;
      }

      try {
        setter.call(element, valueToApply);
        let inputEvent;
        try {
          inputEvent = new InputEvent("input", {
            bubbles: true,
            composed: true,
            inputType: "insertText",
            data: valueToApply,
          });
        } catch {
          inputEvent = new Event("input", { bubbles: true, composed: true });
        }
        element.dispatchEvent(inputEvent);
        element.dispatchEvent(new Event("change", { bubbles: true, composed: true }));
        await waitForPageUpdate();

        const verified = locateField(item);
        if (!verified.field) {
          results.push(resultRecord(item, "failed", `The field could not be re-identified after input events: ${verified.error}`));
          continue;
        }
        if (String(verified.element.value) !== String(valueToApply)) {
          results.push(resultRecord(item, "failed", "The page did not retain the document value after input events."));
          continue;
        }
        results.push(resultRecord(item, "filled", "The document value was applied and verified."));
      } catch (error) {
        results.push(resultRecord(item, "failed", `The value could not be applied: ${error.message}`));
      }
    }

    const filled = results.filter((result) => result.status === "filled");
    const skipped = results.filter((result) => result.status === "skipped");
    const failed = results.filter((result) => result.status === "failed");
    return {
      success: filled.length > 0 && failed.length === 0,
      results,
      filled_count: filled.length,
      skipped_count: skipped.length,
      failed_count: failed.length,
      filled: filled.map((result) => result.field_id),
      skipped: skipped.map((result) => `${result.field}: ${result.message}`),
      failed: failed.map((result) => `${result.field}: ${result.message}`),
    };
  }

  globalThis.__NEPFORM_AI_FILL = fillDocumentValues;
  if (!globalThis.__NEPFORM_AI_FILL_LISTENER_REGISTERED) {
    chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
      if (message?.type !== "NEPFORM_FILL_CONTENT") return false;
      fillDocumentValues(message.approvedFields || [])
        .then((result) => sendResponse({ ok: true, result }))
        .catch((error) => sendResponse({ ok: false, error: error.message }));
      return true;
    });
    globalThis.__NEPFORM_AI_FILL_LISTENER_REGISTERED = true;
  }

  return globalThis.__NEPFORM_AI_INSPECTION || null;
})();
