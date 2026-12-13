import { normalizeExtractedFields } from "../services/document.js";
import { suggestMatches } from "../services/form-matching.js";
import { uploadDocument } from "../services/api.js";

const $ = (selector) => document.querySelector(selector);
const panels = { upload: $("#upload-panel"), review: $("#review-panel"), match: $("#match-panel") };
let extractedFields = [];
let proposedMatches = [];
let fillCompleted = false;
let previewUrl = null;
let currentTransactionId = null;
const SESSION_KEY = "nepformReview";
const SESSION_TTL_MS = 15 * 60 * 1000;

restoreReview();

async function restoreReview() {
  try {
    const saved = (await chrome.storage.session.get(SESSION_KEY))[SESSION_KEY];
    if (!saved) return;
    if (saved.expiresAt <= Date.now()) {
      await chrome.storage.session.remove(SESSION_KEY);
      return;
    }
    extractedFields = saved.fields;
    renderExtractedFields();
    showStep("review");
    setNotice("Your temporary review is ready. It will be cleared after 15 minutes.");
  } catch {
    // Session storage can be unavailable in restricted browser contexts.
  }
}

async function saveReview() {
  await chrome.storage.session.set({
    [SESSION_KEY]: { fields: extractedFields, expiresAt: Date.now() + SESSION_TTL_MS },
  });
}

function showStep(name) {
  Object.entries(panels).forEach(([key, panel]) => panel.classList.toggle("hidden", key !== name));
  document.querySelectorAll(".step").forEach((step) => {
    step.classList.toggle("active", step.dataset.step === name);
    if (step.dataset.step === name) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  });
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

$("#document-file").addEventListener("change", (event) => {
  const file = event.target.files?.[0];
  $("#file-name").textContent = file?.name || "Choose a document";
  $("#gemini-consent").checked = false;
  $("#upload-button").disabled = !file || !$("#gemini-consent").checked;
  $("#upload-progress").classList.add("hidden");
  $("#upload-bar").value = 0;
  chrome.storage.session.remove(SESSION_KEY);
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = file ? URL.createObjectURL(file) : null;
  $("#document-preview").classList.toggle("hidden", !previewUrl);
  $("#document-preview").src = previewUrl || "";
  $("#remove-file").classList.toggle("hidden", !file);
  $("#upload-button").disabled = !file || !$("#gemini-consent").checked;
  setNotice();
});

$("#remove-file").addEventListener("click", () => {
  $("#document-file").value = "";
  $("#document-file").dispatchEvent(new Event("change"));
});

$("#gemini-consent").addEventListener("change", () => {
  $("#upload-button").disabled = !$("#document-file").files?.[0] || !$("#gemini-consent").checked;
});

$("#upload-button").addEventListener("click", async () => {
  const file = $("#document-file").files?.[0];
  if (!file) return;
  const button = $("#upload-button");
  button.disabled = true;
  button.textContent = "Uploading document…";
  $("#upload-progress").classList.remove("hidden");
  updateUploadProgress("uploading", 0, file.size);
  setNotice("Connecting to the document processing service. This can take a moment.");
  try {
    const result = await uploadDocument(file, updateUploadProgress);
    extractedFields = normalizeExtractedFields(result);
    if (!extractedFields.length) throw new Error("No readable fields were returned. Try a clearer image.");
    await saveReview();
    renderExtractedFields();
    $("#review-preview").src = previewUrl || "";
    $("#review-preview").classList.toggle("hidden", !previewUrl);
    updateUploadProgress("complete", file.size, file.size);
    showStep("review");
    setNotice("Extraction is a suggestion. Compare each value with your document.");
  } catch (error) {
    $("#upload-progress").classList.add("hidden");
    setNotice(error.message, true);
  } finally {
    button.innerHTML = 'Upload and extract <span aria-hidden="true">→</span>';
    button.disabled = !$("#document-file").files?.[0] || !$("#gemini-consent").checked;
  }
});

function updateUploadProgress(stage, loaded, total) {
  const percent = total ? Math.min(100, Math.round((loaded / total) * 100)) : 0;
  const stageText = {
    uploading: percent >= 100 ? "Upload complete — waiting for extraction…" : "Uploading document…",
    processing: "Document uploaded — extracting details…",
    complete: "Extraction complete",
  };
  $("#upload-stage").textContent = stageText[stage] || "Processing document…";
  $("#upload-percent").textContent = `${percent}%`;
  $("#upload-bar").value = percent;
  $("#upload-bar").setAttribute("aria-label", `${stageText[stage] || "Processing document"} ${percent}%`);
}

function renderExtractedFields() {
  const container = $("#extracted-fields");
  container.replaceChildren();
  for (const field of extractedFields) {
    const card = document.createElement("label");
    card.className = "field-card";
    const title = document.createElement("span");
    title.className = "field-title";
    const name = document.createElement("span");
    name.textContent = field.label;
    const confidence = document.createElement("span");
    confidence.textContent = field.confidence === null ? "Review" : `${Math.round(field.confidence * 100)}% confidence`;
    title.append(name, confidence);
    const input = document.createElement("input");
    input.type = "text";
    input.value = field.value;
    input.maxLength = 500;
    input.setAttribute("aria-label", `Verify ${field.label}`);
    input.addEventListener("input", () => {
      field.value = input.value;
      saveReview();
    });
    card.append(title, input);
    if (field.original && field.original !== field.value) {
      const original = document.createElement("span");
      original.className = "field-original";
      original.textContent = `Source text: ${field.original}`;
      card.append(original);
    }
    container.append(card);
  }
}

$("#continue-button").addEventListener("click", async () => {
  const button = $("#continue-button");
  button.disabled = true;
  button.textContent = "Scanning this page…";
  setNotice("Reading visible form labels and control details only.");
  try {
    const result = await requestBackground({ type: "NEPFORM_INSPECT" });
    proposedMatches = suggestMatches(result.fields || [], extractedFields.filter((field) => field.value.trim()));
    renderMatches(result);
    showStep("match");
    const matchedCount = proposedMatches.filter((field) => field.suggestion?.value?.trim()).length;
    setNotice(matchedCount
      ? `${matchedCount} matching document value${matchedCount === 1 ? " is" : "s are"} ready to fill.`
      : "No matching document values found. You can complete the fields on the website yourself.");
  } catch (error) {
    setNotice(error.message.includes("Cannot access") ? "Chrome does not allow this page to be inspected. Try a regular website tab." : error.message, true);
  } finally {
    button.innerHTML = 'Find matching form fields <span aria-hidden="true">→</span>';
    button.disabled = false;
  }
});

function renderMatches(inspection) {
  fillCompleted = false;
  const container = $("#match-list");
  container.replaceChildren();
  for (const field of proposedMatches) {
    const card = document.createElement("article");
    card.className = `match-card${field.suggestion ? "" : " unmatched"}`;
    card.dataset.fieldId = field.field_id;
    const row = document.createElement("div");
    row.className = "match-topline";
    const label = document.createElement("span");
    label.className = "match-label";
    label.textContent = field.label || field.name || field.id || "Unlabelled field";
    row.append(label);
    card.append(row);
    if (field.suggestion) {
      const value = document.createElement("input");
      value.type = "text";
      value.className = "suggested-value";
      value.value = field.suggestion.value;
      value.readOnly = true;
      value.maxLength = 500;
      value.setAttribute("aria-label", `Review value for ${label.textContent}`);
      card.append(value);
      const hint = document.createElement("p");
      hint.className = "match-hint";
      hint.textContent = `Matched from ${field.suggestion.label} in your reviewed document.`;
      card.append(hint);
      const overwrite = document.createElement("label");
      overwrite.className = "match-hint";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.className = "overwrite-field";
      checkbox.disabled = !inspection.nonempty_field_ids?.includes(field.field_id);
      overwrite.append(checkbox, document.createTextNode(" Allow replacing an existing value"));
      card.append(overwrite);
    } else {
      const hint = document.createElement("p");
      hint.className = "match-hint";
      hint.textContent = "No clear document value matched. This field will stay untouched for you to complete.";
      card.append(hint);
    }
    container.append(card);
  }
  updateFillButton();
}

function updateFillButton() {
  const count = Array.from($("#match-list").querySelectorAll(".suggested-value"))
    .filter((input) => input.value.trim()).length;
  const button = $("#fill-button");
  button.disabled = count === 0 || fillCompleted;
  button.textContent = fillCompleted
    ? "Document values filled"
    : count ? `Fill all ${count} matching value${count === 1 ? "" : "s"}` : "No matching values";
  button.dataset.matchCount = String(count);
}

$("#fill-button").addEventListener("click", async () => {
  const cards = Array.from($("#match-list").querySelectorAll(".match-card"));
  const approvedFields = proposedMatches.flatMap((field) => {
    if (!field.suggestion?.value?.trim()) return [];
    const card = cards.find((candidate) => candidate.dataset.fieldId === String(field.field_id));
    const value = card?.querySelector(".suggested-value")?.value || field.suggestion.value;
    if (!value.trim()) return [];
    return [{
      field_id: field.field_id,
      control_type: field.control_type,
      input_type: field.input_type,
      id: field.id,
      name: field.name,
      label: field.label,
      placeholder: field.placeholder,
      autocomplete: field.autocomplete,
      source_field_key: field.suggestion.key,
      value,
      overwriteExisting: Boolean(card?.querySelector(".overwrite-field")?.checked),
    }];
  });
  if (!approvedFields.length) {
    setNotice("There are no matched values to fill. Go back and scan the webpage again.", true);
    return;
  }
  const button = $("#fill-button");
  button.disabled = true;
  button.textContent = "Filling matching values…";
  try {
    const result = await requestBackground({ type: "NEPFORM_FILL", approvedFields });
    if (result.error) throw new Error(result.error);
    await chrome.storage.session.remove(SESSION_KEY);
    fillCompleted = result.filled_count > 0 && result.skipped_count === 0 && result.failed_count === 0;
    currentTransactionId = result.transaction_id || null;
    $("#undo-button").classList.toggle("hidden", !currentTransactionId);
    const unmatched = proposedMatches
      .filter((field) => !field.suggestion)
      .map((field) => ({
        field: field.label || field.name || field.id || "Unlabelled field",
        status: "skipped",
        message: "No reviewed document value matched this field.",
      }));
    const allResults = [...result.results, ...unmatched];
    const skippedCount = result.skipped_count + unmatched.length;
    const counts = `${result.filled_count} filled, ${skippedCount} skipped, ${result.failed_count} failed.`;
    const details = allResults.map((item) => `${item.field}: ${item.status} — ${item.message}`).join("\n");
    setNotice(`${counts}${details ? `\n${details}` : ""}${result.filled_count ? "\nThe form was not submitted." : ""}`, result.failed_count > 0);
  } catch (error) {
    setNotice(error.message, true);
  } finally {
    updateFillButton();
  }
});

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

$("#new-workflow-button").addEventListener("click", async () => {
  if (!window.confirm("Start a new document workflow? Current reviewed document values will be cleared.")) return;
  await chrome.storage.session.remove(SESSION_KEY);
  extractedFields = [];
  proposedMatches = [];
  fillCompleted = false;
  currentTransactionId = null;
  $("#undo-button").classList.add("hidden");
  $("#document-file").value = "";
  $("#document-file").dispatchEvent(new Event("change"));
  showStep("upload");
  setNotice("Previous reviewed values were cleared. Choose a new document.");
});

$("#back-button").addEventListener("click", () => {
  chrome.storage.session.remove(SESSION_KEY);
  extractedFields = [];
  showStep("upload");
  setNotice();
});
$("#rescan-button").addEventListener("click", () => { showStep("review"); $("#continue-button").click(); });
