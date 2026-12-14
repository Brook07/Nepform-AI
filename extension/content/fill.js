(() => {
  const metadataKeys = [
    "control_type", "input_type", "id", "name", "label", "placeholder", "autocomplete",
    "aria_label", "context", "form_context",
  ];

  function sameField(scanned, expected) {
    return metadataKeys.every((key) => scanned[key] === expected[key]);
  }

  function locateField(expected) {
    const stableIdentity = [expected.id, expected.name, expected.label, expected.placeholder, expected.autocomplete, expected.aria_label, expected.context]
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
    const mapped = globalThis.__NEPFORM_AI_FIELDS?.get(matches[0].field_id);
    const elements = Array.isArray(mapped) ? mapped.filter((element) => element?.isConnected) : mapped?.isConnected ? [mapped] : [];
    if (!elements.length) {
      return { error: "The field changed during the scan and could not be re-identified." };
    }
    return { field: matches[0], element: elements[0], elements };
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

  const transactions = globalThis.__NEPFORM_AI_UNDO_TRANSACTIONS || new Map();
  globalThis.__NEPFORM_AI_UNDO_TRANSACTIONS = transactions;

  function snapshotControl(element) {
    return {
      value: element.value,
      checked: "checked" in element ? element.checked : undefined,
      selected: element.tagName === "SELECT"
        ? Array.from(element.options, (option) => option.selected)
        : undefined,
    };
  }

  function applySnapshot(element, snapshot) {
    const tag = element.tagName.toLowerCase();
    const prototype = tag === "textarea" ? HTMLTextAreaElement.prototype
      : tag === "select" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(prototype, "value")?.set?.call(element, snapshot.value);
    if (snapshot.checked !== undefined && "checked" in element) {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "checked")?.set?.call(element, snapshot.checked);
    }
    if (snapshot.selected && tag === "select") {
      element.options.forEach((option, index) => { option.selected = snapshot.selected[index] === true; });
    }
    element.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
    element.dispatchEvent(new Event("change", { bubbles: true, composed: true }));
  }

  function snapshotField(elements, isRadio) {
    return isRadio ? elements.map(snapshotControl) : snapshotControl(elements[0]);
  }

  function applyFieldSnapshot(elements, snapshot) {
    const snapshots = Array.isArray(snapshot) ? snapshot : [snapshot];
    elements.forEach((element, index) => {
      if (snapshots[index]) applySnapshot(element, snapshots[index]);
    });
  }

  function radioSnapshotsMatch(elements, snapshots) {
    return JSON.stringify(elements.map(snapshotControl)) === JSON.stringify(snapshots);
  }

  async function undoTransaction(transactionId) {
    const transaction = transactions.get(transactionId);
    if (!transaction) return { restored_count: 0, conflicts: [], error: "Undo is no longer available for this page." };
    const conflicts = [];
    let restored = 0;
    for (const change of transaction) {
      const located = locateField(change.identity);
      if (!located.element) { conflicts.push(`${change.label}: the field is no longer available.`); continue; }
      const isRadio = change.identity.input_type === "radio";
      const unchanged = isRadio
        ? radioSnapshotsMatch(located.elements, change.applied)
        : JSON.stringify(snapshotControl(located.element)) === JSON.stringify(change.applied);
      if (!unchanged) {
        conflicts.push(`${change.label}: the field changed after NepForm filled it, so it was left unchanged.`);
        continue;
      }
      applyFieldSnapshot(located.elements, change.original);
      restored += 1;
    }
    transactions.delete(transactionId);
    return { restored_count: restored, conflicts };
  }

  async function fillDocumentValues(items) {
    const results = [];
    const changes = [];
    for (const item of items) {
      if (item.confidence_band === "low") {
        results.push(resultRecord(item, "skipped", "Low-confidence matches are never filled."));
        continue;
      }
      if (item.confidence_band === "medium" && item.explicitUserApproval !== true) {
        results.push(resultRecord(item, "skipped", "Select and explicitly approve medium-confidence matches before filling."));
        continue;
      }
      const located = locateField(item);
      if (!located.field) {
        results.push(resultRecord(item, "skipped", located.error));
        continue;
      }

      let { field, element } = located;
      const controls = located.elements;
      const tag = field.control_type;
      const inputType = field.input_type;
      if (element.disabled || element.getAttribute("aria-disabled") === "true") {
        results.push(resultRecord(item, "skipped", "The field is disabled."));
        continue;
      }
      const hasExisting = inputType === "radio" ? controls.some((control) => control.checked) : Boolean(element.value);
      if (hasExisting && !item.overwriteExisting) {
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
      let radioTarget = null;
      if (inputType === "radio") {
        const wanted = String(item.value).trim().normalize("NFKC").toLocaleLowerCase();
        radioTarget = controls.find((control) => {
          const labels = Array.from(control.labels || []).map((label) => label.innerText || label.textContent || "");
          return [control.value, ...labels].some((value) => String(value).trim().normalize("NFKC").toLocaleLowerCase() === wanted);
        });
        if (!radioTarget) {
          results.push(resultRecord(item, "skipped", "No radio choice exactly matches the verified profile value."));
          continue;
        }
        element = radioTarget;
      }
      if (inputType === "checkbox") {
        results.push(resultRecord(item, "skipped", "Checkbox controls need explicit boolean profile semantics."));
        continue;
      }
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

      const prototype = inputType === "radio" ? HTMLInputElement.prototype : tag === "textarea"
        ? HTMLTextAreaElement.prototype
        : tag === "select" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      const property = inputType === "radio" ? "checked" : "value";
      const setter = Object.getOwnPropertyDescriptor(prototype, property)?.set;
      if (!setter) {
        results.push(resultRecord(item, "failed", "The browser does not expose a native value setter for this control."));
        continue;
      }

      try {
        const original = snapshotField(controls, inputType === "radio");
        setter.call(element, inputType === "radio" ? true : valueToApply);
        let inputEvent;
        try {
          inputEvent = new InputEvent("input", {
            bubbles: true,
            composed: true,
            inputType: "insertText",
            data: inputType === "radio" ? element.value : valueToApply,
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
        const retained = inputType === "radio"
          ? verified.elements.some((control) => control.checked && control.value === radioTarget.value)
          : String(verified.element.value) === String(valueToApply);
        if (!retained) {
          results.push(resultRecord(item, "failed", "The page did not retain the document value after input events."));
          continue;
        }
        changes.push({
          identity: item,
          label: item.fieldLabel || item.label || item.name || item.id,
          original,
          applied: snapshotField(verified.elements, inputType === "radio"),
        });
        results.push(resultRecord(item, "filled", "The document value was applied and verified."));
      } catch (error) {
        results.push(resultRecord(item, "failed", `The value could not be applied: ${error.message}`));
      }
    }

    const filled = results.filter((result) => result.status === "filled");
    const skipped = results.filter((result) => result.status === "skipped");
    const failed = results.filter((result) => result.status === "failed");
    const transaction_id = changes.length
      ? (globalThis.crypto?.randomUUID?.() || `nepform-${Date.now()}-${Math.random().toString(36).slice(2)}`)
      : null;
    if (transaction_id) transactions.set(transaction_id, changes);
    return {
      success: filled.length > 0 && failed.length === 0,
      results,
      filled_count: filled.length,
      skipped_count: skipped.length,
      failed_count: failed.length,
      filled: filled.map((result) => result.field_id),
      transaction_id,
      skipped: skipped.map((result) => `${result.field}: ${result.message}`),
      failed: failed.map((result) => `${result.field}: ${result.message}`),
    };
  }

  globalThis.__NEPFORM_AI_FILL = fillDocumentValues;
  globalThis.__NEPFORM_AI_UNDO = undoTransaction;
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
