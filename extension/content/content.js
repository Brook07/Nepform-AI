(() => {
  function scanPageFields() {
    const supportedInputTypes = new Set([
      "text", "email", "number", "date", "tel", "search", "url",
    ]);
    const secretPattern = /password|passcode|credit.?card|card.?number|cvv|cvc|security.?code|payment|bank.?account|routing.?number|social.?security|\bssn\b|one.?time.?code|\botp\b/i;
    const sensitiveAutocomplete = /^(cc-|current-password$|new-password$|one-time-code$)/i;
    const elements = Array.from(document.querySelectorAll("input, textarea, select"));
    const fields = [];
    const skipped = [];
    const nonemptyFieldIds = [];
    const elementsById = new Map();

    function visible(element) {
      if (!element.getClientRects().length) return false;
      const style = window.getComputedStyle(element);
      return style.display !== "none" && style.visibility !== "hidden" && style.visibility !== "collapse" && style.opacity !== "0";
    }

    function clean(text) {
      return (text || "").replace(/\s+/gu, " ").trim().slice(0, 300);
    }

    function getLabel(element) {
      const labels = [];
      for (const label of Array.from(element.labels || [])) {
        if (visible(label)) labels.push(clean(label.innerText || label.textContent));
      }
      const labelledBy = element.getAttribute("aria-labelledby");
      if (labelledBy) {
        for (const id of labelledBy.split(/\s+/)) {
          const node = document.getElementById(id);
          if (node && visible(node)) labels.push(clean(node.innerText || node.textContent));
        }
      }
      const ariaLabel = clean(element.getAttribute("aria-label"));
      if (ariaLabel) labels.push(ariaLabel);
      return Array.from(new Set(labels.filter(Boolean))).join(" · ").slice(0, 300);
    }

    elements.forEach((element) => {
      const tag = element.tagName.toLowerCase();
      const inputType = tag === "input" ? (element.type || "text").toLowerCase() : "";
      const label = getLabel(element);
      const autocomplete = (element.getAttribute("autocomplete") || "").trim();
      const metadata = [label, element.name, element.id, element.placeholder, autocomplete].join(" ");

      if (!visible(element) || element.disabled || element.getAttribute("aria-disabled") === "true") return;
      if (tag === "input" && inputType === "hidden") return;
      const hasSensitiveAutocomplete = autocomplete
        .split(/\s+/)
        .some((token) => sensitiveAutocomplete.test(token));
      if (inputType === "password" || hasSensitiveAutocomplete || secretPattern.test(metadata)) {
        skipped.push({ control_type: tag, reason: "sensitive" });
        return;
      }
      if (tag === "input" && !supportedInputTypes.has(inputType)) {
        skipped.push({ control_type: tag, reason: "unsupported" });
        return;
      }

      const fieldId = `field-${fields.length + 1}`;
      const field = {
        field_id: fieldId,
        control_type: tag,
        input_type: inputType,
        label,
        name: clean(element.name),
        id: clean(element.id),
        placeholder: clean(element.getAttribute("placeholder")),
        autocomplete: clean(autocomplete),
        required: Boolean(element.required || element.getAttribute("aria-required") === "true"),
        options: tag === "select"
          ? Array.from(element.options).filter((option) => !option.disabled).map((option) => clean(option.textContent)).filter(Boolean).slice(0, 50)
          : [],
      };
      elementsById.set(fieldId, element);
      if (tag !== "select" && String(element.value || "").length > 0) nonemptyFieldIds.push(fieldId);
      if (tag === "select" && element.value) nonemptyFieldIds.push(fieldId);
      fields.push(field);
    });

    globalThis.__NEPFORM_AI_FIELDS = elementsById;
    const inspection = { fields, skipped, nonempty_field_ids: nonemptyFieldIds };
    globalThis.__NEPFORM_AI_INSPECTION = inspection;
    return inspection;
  }

  globalThis.__NEPFORM_AI_SCAN_FIELDS = scanPageFields;
  return scanPageFields();
})();
