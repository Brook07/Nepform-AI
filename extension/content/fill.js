(() => {
  globalThis.__NEPFORM_AI_FILL = (items) => {
    const elements = globalThis.__NEPFORM_AI_FIELDS;
    if (!elements) return { error: "Page inspection expired. Inspect the page again." };
    const filled = [];
    const skipped = [];
    for (const item of items) {
      const element = elements.get(item.fieldId);
      if (!element || !element.isConnected) { skipped.push(`${item.fieldId}: field changed or disappeared`); continue; }
      const tag = element.tagName.toLowerCase();
      const type = tag === "input" ? (element.type || "text").toLowerCase() : "";
      const autocomplete = (element.getAttribute("autocomplete") || "").toLowerCase();
      const sensitive = type === "password" || /password|passcode|credit.?card|card.?number|cvv|cvc|payment|bank.?account|routing.?number|social.?security|one.?time.?code|(^|\s)otp($|\s)/i.test([
        element.name, element.id, element.placeholder, element.getAttribute("aria-label"), autocomplete,
      ].join(" "));
      const style = window.getComputedStyle(element);
      if (!element.getClientRects().length || style.display === "none" || style.visibility === "hidden" || style.visibility === "collapse" || style.opacity === "0" || element.disabled || element.getAttribute("aria-disabled") === "true" || sensitive) {
        skipped.push(`${item.fieldId}: field is hidden, disabled, or sensitive`); continue;
      }
      if (element.value && !item.overwriteExisting) { skipped.push(`${item.fieldId}: existing value preserved`); continue; }
      if (tag === "select") {
        const wanted = item.value.trim().normalize("NFC").toLocaleLowerCase();
        const option = Array.from(element.options).find((candidate) => !candidate.disabled && [candidate.value, candidate.textContent.trim()].some((candidateValue) => candidateValue.normalize("NFC").toLocaleLowerCase() === wanted));
        if (!option) { skipped.push(`${item.fieldId}: no matching option`); continue; }
        element.value = option.value;
      } else if (tag === "input" || tag === "textarea") {
        if (["checkbox", "radio", "hidden", "file", "submit", "button", "image", "reset"].includes(type)) { skipped.push(`${item.fieldId}: unsupported input type`); continue; }
        const prototype = tag === "textarea" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
        const setter = Object.getOwnPropertyDescriptor(prototype, "value")?.set;
        if (!setter) { skipped.push(`${item.fieldId}: value setter unavailable`); continue; }
        setter.call(element, item.value);
      } else { skipped.push(`${item.fieldId}: unsupported control`); continue; }
      element.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
      element.dispatchEvent(new Event("change", { bubbles: true }));
      filled.push(item.fieldId);
    }
    return { filled, skipped };
  };
})();
