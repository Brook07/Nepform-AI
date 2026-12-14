import { matchVerifiedProfile } from "../services/api.js";

const $ = (selector) => document.querySelector(selector);
const panels = { upload: $("#upload-panel"), review: $("#review-panel"), match: $("#match-panel") };
const documentPanel = $("#document-panel");
const API_BASE_URL = "http://127.0.0.1:8000";
let proposedMatches = [];
let inspection = null;
let fillCompleted = false;
let currentTransactionId = null;
let activeDocument = null;
let previewUrl = null;

// Remove legacy transient extracted values so this workflow can only use
// verified profile values returned by the backend match endpoint.
chrome.storage.session?.remove?.("nepformReview").catch?.(() => {});

function showStep(name) {
  documentPanel.classList.add("hidden");
  document.querySelector(".steps").classList.remove("hidden");
  Object.entries(panels).forEach(([key, panel]) => panel?.classList.toggle("hidden", key !== name));
  document.querySelectorAll(".step").forEach((step) => {
    step.classList.toggle("active", step.dataset.step === name);
    if (step.dataset.step === name) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  });
}

function showDocumentPanel() {
  Object.values(panels).forEach((panel) => panel.classList.add("hidden"));
  document.querySelector(".steps").classList.add("hidden");
  documentPanel.classList.remove("hidden");
  loadProviderDisclosure();
}

function setNotice(message = "", isError = false) {
  const notice = $("#notice");
  notice.textContent = message;
  notice.classList.toggle("error", isError);
}

function requestBackground(message) {
  return new Promise((resolve, reject) => {
    chrome.runtime.sendMessage(message, (response) => {
      const runtimeError = chrome.runtime.lastError;
      if (runtimeError) return reject(new Error(runtimeError.message));
      if (!response?.ok) return reject(new Error(response?.error || "The extension could not complete this action."));
      resolve(response.result);
    });
  });
}

$("#open-profile-button").addEventListener("click", showDocumentPanel);

$("#scan-button").addEventListener("click", scanAndMatch);
$("#rescan-button").addEventListener("click", scanAndMatch);

async function scanAndMatch() {
  const button = $("#scan-button");
  button.disabled = true;
  button.textContent = "Scanning this page…";
  showStep("review");
  $("#scan-summary").textContent = "Reading visible field labels, attributes, and nearby context.";
  setNotice("Inspecting this page and matching only against verified profile information.");
  try {
    inspection = await requestBackground({ type: "NEPFORM_INSPECT" });
    const result = await matchVerifiedProfile(inspection);
    const detectedById = new Map((inspection.fields || []).map((field) => [field.field_id, field]));
    proposedMatches = (result.matches || []).map((match) => ({
      ...(detectedById.get(match.field_id) || {}),
      ...match,
      label: detectedById.get(match.field_id)?.label || match.original_label || "Unlabelled field",
      value: match.suggested_value || "",
    }));
    const supportedCount = proposedMatches.filter((field) => field.supported).length;
    $("#scan-summary").textContent = `${inspection.fields?.length || 0} visible controls scanned · ${supportedCount} supported controls · ${inspection.skipped?.length || 0} sensitive or unsupported controls skipped.`;
    renderMatches(result);
    showStep("match");
    const highCount = proposedMatches.filter((field) => field.confidence_band === "high" && field.eligible_for_review).length;
    const mediumCount = proposedMatches.filter((field) => field.confidence_band === "medium" && field.eligible_for_review).length;
    setNotice(highCount || mediumCount
      ? `${highCount} high-confidence and ${mediumCount} medium-confidence profile match${highCount + mediumCount === 1 ? "" : "es"}. Review before filling.`
      : "No verified profile values safely match the visible fields. You can complete the website yourself.");
  } catch (error) {
    showStep("upload");
    setNotice(error.message.includes("Cannot access")
      ? "The browser does not allow inspection on this page. Try a regular website tab."
      : error.message, true);
  } finally {
    button.disabled = false;
    button.innerHTML = 'Scan this page for form fields <span aria-hidden="true">→</span>';
  }
}

function renderMatches(response) {
  fillCompleted = false;
  const container = $("#match-list");
  container.replaceChildren();
  for (const field of proposedMatches) {
    const card = document.createElement("article");
    card.className = `match-card${field.has_profile_value ? "" : " unmatched"}`;
    card.dataset.fieldId = field.field_id;

    const row = document.createElement("div");
    row.className = "match-topline";
    const labelGroup = document.createElement("div");
    labelGroup.className = "match-label-group";
    const label = document.createElement("span");
    label.className = "match-label";
    label.textContent = field.label || field.name || field.id || "Unlabelled field";
    const detail = document.createElement("small");
    detail.textContent = `${field.control_type}${field.input_type ? ` · ${field.input_type}` : ""}${field.semantic_category ? ` · ${field.semantic_category.replaceAll("_", " ")}` : ""}`;
    labelGroup.append(label, detail);
    const badge = document.createElement("span");
    badge.className = `confidence-badge ${field.confidence_band || "low"}`;
    badge.textContent = `${field.confidence_band || "low"} · ${Math.round((field.confidence || 0) * 100)}%`;
    row.append(labelGroup, badge);
    card.append(row);

    if (field.has_profile_value && field.suggested_value) {
      const value = document.createElement("input");
      value.type = "text";
      value.className = "suggested-value";
      value.value = field.suggested_value;
      value.maxLength = 2000;
      value.readOnly = !field.eligible_for_review;
      value.setAttribute("aria-label", `Review profile value for ${label.textContent}`);
      card.append(value);

      const selectionLabel = document.createElement("label");
      selectionLabel.className = "match-hint select-suggestion";
      const selection = document.createElement("input");
      selection.type = "checkbox";
      selection.className = "include-field";
      selection.disabled = !field.eligible_for_review;
      selection.checked = field.confidence_band === "high" && field.eligible_for_review;
      const selectionMessage = !field.supported
        ? "This detected control is not supported for filling."
        : field.compatibility !== "compatible"
          ? "This profile value is not compatible with this control."
          : field.confidence_band === "low"
            ? "Low-confidence suggestion cannot be filled."
            : field.confidence_band === "medium"
              ? " Select to approve this medium-confidence match"
              : " Include this field";
      selectionLabel.append(selection, document.createTextNode(selectionMessage));
      card.append(selectionLabel);

      const hint = document.createElement("p");
      hint.className = "match-hint";
      hint.textContent = `${field.explanation} Source profile field: ${field.suggested_profile_field}.`;
      card.append(hint);
      if (inspection?.nonempty_field_ids?.includes(field.field_id)) {
        const overwrite = document.createElement("label");
        overwrite.className = "match-hint overwrite-label";
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.className = "overwrite-field";
        overwrite.append(checkbox, document.createTextNode(" Allow replacing the existing page value"));
        card.append(overwrite);
      }
    } else {
      const hint = document.createElement("p");
      hint.className = "match-hint";
      hint.textContent = field.has_profile_value
        ? field.explanation
        : `No verified profile value is available. ${field.explanation}`;
      card.append(hint);
    }
    container.append(card);
  }
  if (!proposedMatches.length) {
    const empty = document.createElement("p");
    empty.className = "match-hint";
    empty.textContent = "No supported form controls were found on this page.";
    container.append(empty);
  }
  const skipped = document.createElement("p");
  skipped.className = "match-hint skipped-summary";
  skipped.textContent = `${response.skipped_count || 0} sensitive or unsupported controls were excluded. Form matching ${response.model_name ? `used ${response.model_name}` : "used the local bilingual rules"}.`;
  container.append(skipped);
  updateFillButtons();
}

function fillableFields(mode) {
  const cards = Array.from($("#match-list").querySelectorAll(".match-card"));
  return proposedMatches.flatMap((field) => {
    if (!field.eligible_for_review || !field.suggested_value) return [];
    const card = cards.find((candidate) => candidate.dataset.fieldId === String(field.field_id));
    if (!card) return [];
    if (mode === "high" && field.confidence_band !== "high") return [];
    if (mode === "selected" && !card.querySelector(".include-field")?.checked) return [];
    const value = card.querySelector(".suggested-value")?.value || "";
    if (!value.trim()) return [];
    return [{
      field_id: field.field_id,
      fieldLabel: field.label,
      control_type: field.control_type,
      input_type: field.input_type,
      id: field.id,
      name: field.name,
      label: field.label,
      placeholder: field.placeholder,
      autocomplete: field.autocomplete,
      aria_label: field.aria_label,
      context: field.context,
      form_context: field.form_context,
      options: field.options || [],
      source_field_key: field.suggested_profile_field,
      confidence_band: field.confidence_band,
      explicitUserApproval: true,
      value,
      overwriteExisting: Boolean(card.querySelector(".overwrite-field")?.checked),
    }];
  });
}

function updateFillButtons() {
  const highCount = fillableFields("high").length;
  const selectedCount = fillableFields("selected").length;
  const highButton = $("#fill-high-button");
  highButton.disabled = highCount === 0 || fillCompleted;
  highButton.textContent = `Fill all ${highCount} high-confidence match${highCount === 1 ? "" : "es"}`;
  $("#fill-button").disabled = selectedCount === 0 || fillCompleted;
}

$("#match-list").addEventListener("change", updateFillButtons);
$("#match-list").addEventListener("input", updateFillButtons);
$("#fill-high-button").addEventListener("click", () => fillApproved("high"));
$("#fill-button").addEventListener("click", () => fillApproved("selected"));

async function fillApproved(mode) {
  const approvedFields = fillableFields(mode);
  if (!approvedFields.length) return setNotice("There are no approved matching values to fill.", true);
  const button = mode === "high" ? $("#fill-high-button") : $("#fill-button");
  button.disabled = true;
  button.textContent = "Filling selected fields…";
  try {
    const result = await requestBackground({ type: "NEPFORM_FILL", approvedFields });
    if (result.error) throw new Error(result.error);
    fillCompleted = result.filled_count > 0 && result.skipped_count === 0 && result.failed_count === 0;
    currentTransactionId = result.transaction_id || null;
    $("#undo-button").classList.toggle("hidden", !currentTransactionId);
    const unmatched = proposedMatches.filter((field) => !field.has_profile_value).map((field) => ({
      field: field.label || field.name || field.id || "Unlabelled field",
      status: "skipped",
      message: "No verified profile value matched this field.",
    }));
    const allResults = [...result.results, ...unmatched];
    const skippedCount = result.skipped_count + unmatched.length;
    const counts = `${result.filled_count} filled, ${skippedCount} skipped, ${result.failed_count} failed.`;
    const details = allResults.map((item) => `${item.field}: ${item.status} — ${item.message}`).join("\n");
    setNotice(`${counts}${details ? `\n${details}` : ""}${result.filled_count ? "\nThe form was not submitted." : ""}`, result.failed_count > 0);
  } catch (error) {
    setNotice(error.message, true);
  } finally {
    updateFillButtons();
  }
}

$("#undo-button").addEventListener("click", async () => {
  if (!currentTransactionId) return;
  const button = $("#undo-button");
  button.disabled = true;
  try {
    const result = await requestBackground({ type: "NEPFORM_UNDO", transactionId: currentTransactionId });
    currentTransactionId = null;
    button.classList.add("hidden");
    setNotice(`${result.restored_count} field${result.restored_count === 1 ? "" : "s"} restored.${result.conflicts.length ? `\n${result.conflicts.join("\n")}` : ""}`, result.conflicts.length > 0);
  } catch (error) {
    setNotice(error.message, true);
    button.disabled = false;
  }
});

$("#back-button").addEventListener("click", () => {
  showStep("upload");
  setNotice();
});

$("#new-workflow-button").addEventListener("click", () => {
  proposedMatches = [];
  inspection = null;
  fillCompleted = false;
  currentTransactionId = null;
  $("#undo-button").classList.add("hidden");
  showStep("upload");
  setNotice("Ready to scan the active webpage.");
});

async function backendRequest(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    credentials: "omit",
    cache: "no-store",
    ...options,
  });
  let payload = null;
  try { payload = response.status === 204 ? null : await response.json(); }
  catch { throw new Error("The local backend returned an invalid response."); }
  if (!response.ok) {
    const detail = typeof payload?.detail === "string" ? payload.detail : `Backend request failed (${response.status}).`;
    throw new Error(detail);
  }
  return payload;
}

async function loadProviderDisclosure() {
  const disclosure = $("#document-disclosure");
  const consent = $("#document-consent");
  const upload = $("#document-upload-button");
  consent.checked = false;
  consent.disabled = true;
  upload.disabled = true;
  try {
    const config = await backendRequest("/documents/config");
    disclosure.textContent = `${config.disclosure} The backend retains the source image and extraction locally until you delete the document.`;
    const data = config.provider === "gemini" ? "document image" : "OCR text";
    const provider = config.provider === "deepseek" ? "DeepSeek" : config.provider === "gemma" ? "Google Gemini (Gemma model)" : "Google Gemini";
    $("#document-consent-label").textContent = `I agree to send the ${data} described above to ${provider} for extraction.`;
    consent.disabled = false;
    setNotice("Review the provider disclosure, select a file, and approve data sharing to continue.");
  } catch (error) {
    disclosure.textContent = `Could not load provider details: ${error.message}`;
    setNotice("Start the local backend to upload and review a document.", true);
  }
}

$("#document-consent").addEventListener("change", updateDocumentUploadButton);
$("#document-file").addEventListener("change", () => {
  const file = $("#document-file").files?.[0];
  $("#document-file-name").textContent = file?.name || "Choose document image";
  $("#document-consent").checked = false;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = file ? URL.createObjectURL(file) : null;
  const preview = $("#document-preview");
  preview.classList.toggle("hidden", !previewUrl);
  if (previewUrl) preview.src = previewUrl;
  updateDocumentUploadButton();
});

function updateDocumentUploadButton() {
  const file = $("#document-file").files?.[0];
  $("#document-upload-button").disabled = !file || !$("#document-consent").checked;
}

$("#document-upload-button").addEventListener("click", async () => {
  const file = $("#document-file").files?.[0];
  if (!file) return setNotice("Choose a document image first.", true);
  if (!$("#document-consent").checked) return setNotice("Consent to the provider data handling before uploading.", true);
  if (!new Set(["image/png", "image/jpeg"]).has(file.type) || file.size > 10 * 1024 * 1024) {
    return setNotice("Choose a JPEG or PNG image smaller than 10 MB.", true);
  }
  const button = $("#document-upload-button");
  button.disabled = true;
  button.textContent = "Uploading and extracting…";
  try {
    const body = new FormData();
    body.append("file", file, file.name);
    body.append("consent", "true");
    activeDocument = await backendRequest("/documents/review", { method: "POST", body });
    renderDocumentFields(activeDocument);
    $("#document-approve-button").classList.remove("hidden");
    $("#document-delete-button").classList.remove("hidden");
    setNotice("Extraction complete. Verify each value against the document before approving.");
  } catch (error) {
    setNotice(error.message, true);
  } finally {
    button.textContent = "Upload and extract";
    updateDocumentUploadButton();
  }
});

function documentFieldEntries(extraction) {
  const entries = [];
  for (const [key, field] of Object.entries(extraction.common_fields || {})) entries.push([`common_fields.${key}`, field]);
  for (const [key, field] of Object.entries(extraction.document_fields || {})) entries.push([`document_fields.${key}`, field]);
  if (!entries.length || extraction.document_type === "citizenship") {
    for (const [key, field] of Object.entries(extraction.fields || {})) entries.push([key, field]);
  }
  return entries;
}

function renderDocumentFields(extraction) {
  const list = $("#document-fields");
  list.replaceChildren();
  documentFieldEntries(extraction).forEach(([key, field]) => {
    const card = document.createElement("article");
    card.className = "field-card";
    const title = document.createElement("div");
    title.className = "field-title";
    title.textContent = `${key.split(".").at(-1).replaceAll("_", " ")} · ${field.user_verified ? "Verified" : field.status || "Unverified"}`;
    const original = document.createElement("div");
    original.className = "field-original";
    original.textContent = `Source: ${field.original_text || "No extracted value"}`;
    const input = document.createElement("input");
    input.type = "text";
    input.value = field.normalized_value || "";
    input.maxLength = 2000;
    input.setAttribute("aria-label", `Review ${key}`);
    const verify = document.createElement("button");
    verify.className = "secondary";
    verify.type = "button";
    verify.textContent = field.user_verified ? "Save correction and verify" : "Save and verify";
    verify.addEventListener("click", async () => {
      verify.disabled = true;
      try {
        activeDocument = await backendRequest(`/documents/${activeDocument.document_id}/fields/${encodeURIComponent(key)}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ normalized_value: input.value, user_verified: true }),
        });
        renderDocumentFields(activeDocument);
        setNotice(`${key.split(".").at(-1).replaceAll("_", " ")} verified.`);
      } catch (error) {
        verify.disabled = false;
        setNotice(error.message, true);
      }
    });
    card.append(title, original, input, verify);
    list.append(card);
  });
}

$("#document-approve-button").addEventListener("click", async () => {
  if (!activeDocument) return;
  try {
    await backendRequest(`/documents/${activeDocument.document_id}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    setNotice("Verified values approved and saved to your profile. You can now scan a webpage.");
  } catch (error) {
    setNotice(error.message, true);
  }
});

$("#document-delete-button").addEventListener("click", async () => {
  if (!activeDocument || !globalThis.confirm("Delete this document and its source-linked profile values?")) return;
  try {
    await backendRequest(`/documents/${activeDocument.document_id}`, { method: "DELETE" });
    activeDocument = null;
    $("#document-fields").replaceChildren();
    $("#document-approve-button").classList.add("hidden");
    $("#document-delete-button").classList.add("hidden");
    setNotice("Document deleted.");
  } catch (error) { setNotice(error.message, true); }
});

$("#document-back-button").addEventListener("click", () => {
  showStep("upload");
  setNotice("Ready to scan the active webpage.");
});
