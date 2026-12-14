(() => {
  function scanPageFields() {
    const supportedInputTypes = new Set([
      "text", "email", "number", "date", "tel", "search", "url", "checkbox", "radio",
    ]);
    const secretPattern = /password|passcode|credit.?card|card.?number|cvv|cvc|security.?code|payment|bank.?account|routing.?number|social.?security|\bssn\b|one.?time.?code|\botp\b|captcha|verification.?code/i;
    const sensitiveAutocomplete = /^(cc-|current-password$|new-password$|one-time-code$)/i;
    const elements = Array.from(document.querySelectorAll("input, textarea, select"));
    const fields = [];
    const skipped = [];
    const nonemptyFieldIds = [];
    const elementsById = new Map();
    const scannedRadioGroups = new Set();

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

    function describedText(element) {
      const ids = (element.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean);
      return clean(ids.map((id) => document.getElementById(id))
        .filter((node) => node && visible(node))
        .map((node) => node.innerText || node.textContent).join(" "));
    }

    function fieldContext(element) {
      const parts = [];
      const fieldset = element.closest?.("fieldset");
      const legend = fieldset?.querySelector?.("legend");
      if (legend) parts.push(clean(legend.innerText || legend.textContent));
      const described = describedText(element);
      if (described) parts.push(described);
      const previous = element.parentElement?.previousElementSibling;
      if (previous && ["LABEL", "P", "SPAN"].includes(previous.tagName)) {
        const text = clean(previous.innerText || previous.textContent);
        if (text) parts.push(text);
      }
      return Array.from(new Set(parts.filter(Boolean))).join(" · ").slice(0, 300);
    }

    function formContext(element) {
      const form = element.form;
      return clean([
        form?.getAttribute("aria-label"), form?.name, form?.id,
      ].filter(Boolean).join(" · ")).slice(0, 300);
    }

    elements.forEach((element) => {
      const tag = element.tagName.toLowerCase();
      const inputType = tag === "input" ? (element.type || "text").toLowerCase() : "";
      const label = getLabel(element);
      const autocomplete = (element.getAttribute("autocomplete") || "").trim();
      const ariaLabel = clean(element.getAttribute("aria-label"));
      const context = fieldContext(element);
      const metadata = [label, ariaLabel, element.name, element.id, element.placeholder, autocomplete, context].join(" ");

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

      if (tag === "input" && inputType === "radio") {
        const groupKey = `${element.form?.id || "form"}:${element.name || element.id || fields.length}`;
        if (scannedRadioGroups.has(groupKey)) return;
        scannedRadioGroups.add(groupKey);
        const controls = elements.filter((candidate) => (
          candidate.tagName?.toLowerCase() === "input"
          && (candidate.type || "text").toLowerCase() === "radio"
          && candidate.name === element.name
          && candidate.form === element.form
          && visible(candidate)
          && !candidate.disabled
        ));
        const fieldset = element.closest?.("fieldset");
        const legend = fieldset?.querySelector?.("legend");
        const groupLabel = clean(legend?.innerText || legend?.textContent || element.getAttribute("aria-label") || element.name || getLabel(element));
        const groupContext = fieldContext(element);
        const fieldId = `field-${fields.length + 1}`;
        const field = {
          field_id: fieldId,
          control_type: "input",
          input_type: "radio",
          label: groupLabel,
          name: clean(element.name),
          id: clean(element.id),
          placeholder: "",
          autocomplete: clean(autocomplete),
          aria_label: clean(element.getAttribute("aria-label")),
          context: groupContext,
          form_context: formContext(element),
          required: controls.some((control) => Boolean(control.required || control.getAttribute("aria-required") === "true")),
          options: controls.flatMap((control) => [
            clean(control.value),
            getLabel(control),
          ]).filter(Boolean).slice(0, 50),
        };
        elementsById.set(fieldId, controls);
        if (controls.some((control) => control.checked)) nonemptyFieldIds.push(fieldId);
        fields.push(field);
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
        aria_label: ariaLabel,
        context,
        form_context: formContext(element),
        required: Boolean(element.required || element.getAttribute("aria-required") === "true"),
        options: tag === "select"
          ? Array.from(element.options).filter((option) => !option.disabled).map((option) => clean(option.textContent)).filter(Boolean).slice(0, 50)
          : [],
      };
      elementsById.set(fieldId, element);
      if (inputType === "checkbox" || inputType === "radio") {
        if (element.checked) nonemptyFieldIds.push(fieldId);
      } else if (tag !== "select" && String(element.value || "").length > 0) nonemptyFieldIds.push(fieldId);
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
