"use strict";

const $ = (selector) => document.querySelector(selector);
const state = { file: null, objectUrl: null, ocr: null, extraction: null, documentId: null, step: 1, showMissing: false };
const labels = {
  certificate_number: "Citizenship certificate number", full_name_ne: "Full name (नेपाली)", full_name_en: "Full name (English)",
  full_name: "Full name", given_name: "Given name", surname: "Surname", passport_number: "Passport number", passport_type: "Passport type",
  country_code: "Country code", nationality: "Nationality", gender: "Gender", date_of_birth: "Date of birth", date_of_birth_bs: "Date of birth (BS)",
  date_of_birth_ad: "Date of birth (AD)", place_of_birth: "Place of birth", issue_date: "Issue date", issue_date_bs: "Issue date (BS)",
  issue_date_ad: "Issue date (AD)", expiry_date: "Expiry date", card_issue_date: "Card issue date", license_number: "License number",
  license_category: "License category", license_type: "License type", national_id_number: "National ID number", citizenship_number: "Citizenship number",
  permanent_address: "Permanent address", temporary_address: "Temporary address", address: "Address", district: "District", municipality: "Municipality",
  ward_number: "Ward number", father_name: "Father's name", mother_name: "Mother's name", spouse_name: "Spouse's name", parent_or_spouse_name: "Parent or spouse",
  grandfather_name: "Grandfather's name", grandmother_name: "Grandmother's name", blood_group: "Blood group", contact_number: "Contact number",
  issuing_authority: "Issuing authority", issuing_district: "Issuing district", issuing_office: "Issuing office", citizenship_type: "Citizenship type",
  father_address: "Father's address", mother_address: "Mother's address", spouse_address: "Spouse's address", father_citizenship: "Father's citizenship number",
  mother_citizenship: "Mother's citizenship number", spouse_citizenship: "Spouse's citizenship number", personal_identification_number: "Personal identification number", mrz: "Machine-readable zone",
};
const status = (message, kind = "") => { const el = $("#status-message"); el.textContent = message; el.className = `status-message ${kind}`; };
const esc = (value) => String(value ?? "");
const fieldLabel = (key) => labels[key] || labels[key.split(".").at(-1)] || key.split(".").at(-1).replaceAll("_", " ");
const showStep = (step) => {
  state.step = step;
  [1, 2, 3].forEach((number) => { $(`#step-${number}`).classList.toggle("hidden", number !== step); const link = $(`.step-link[data-step="${number}"]`); link.classList.toggle("active", number === step); link.classList.toggle("complete", number < step); });
};
const setProgress = (label, percent = 0, visible = true) => { $("#stage-progress").classList.toggle("hidden", !visible); $("#progress-label").textContent = label; $("#progress-bar").style.width = `${percent}%`; };
const fileForm = (extra = {}) => { const data = new FormData(); data.append("file", state.file); data.append("consent", "true"); Object.entries(extra).forEach(([key, value]) => data.append(key, value)); return data; };
async function request(url, options = {}) {
  const response = await fetch(url, options); let body = null;
  try { body = await response.json(); } catch { /* Empty response, such as HTTP 204. */ }
  if (!response.ok) throw new Error(body?.detail?.message || body?.detail || `Request failed (${response.status})`);
  return body;
}
function updateStartButton() { $("#start-ocr").disabled = !(state.file && $("#provider-consent").checked); }
function setFile(file) {
  if (!file) return;
  if (!/^(image\/(jpeg|png)|application\/pdf)$/.test(file.type) && !/\.(jpe?g|png|pdf)$/i.test(file.name)) { status("Choose a JPG, PNG, or PDF file.", "error"); return; }
  if (file.size > 10 * 1024 * 1024) { status("The file exceeds the 10 MB limit.", "error"); return; }
  if (state.objectUrl) URL.revokeObjectURL(state.objectUrl);
  state.file = file; state.objectUrl = URL.createObjectURL(file); state.ocr = null; state.extraction = null; state.documentId = null;
  $("#file-label").textContent = file.name; $("#upload-preview").classList.remove("hidden"); $("#upload-image").classList.toggle("hidden", file.type === "application/pdf"); $("#upload-pdf").classList.toggle("hidden", file.type !== "application/pdf");
  if (file.type === "application/pdf") $("#upload-pdf").src = state.objectUrl; else $("#upload-image").src = state.objectUrl;
  updateStartButton(); status("Document ready. Start OCR when you are ready.");
}
function textLines(lines) { return (lines || []).map((line) => line?.text || "").filter(Boolean).join("\n"); }
function renderLines(target, lines) {
  const container = $(target); container.replaceChildren();
  (lines || []).forEach((line, index) => { const li = document.createElement("li"); const confidence = line.confidence == null ? "confidence unavailable" : `${Math.round(line.confidence * 100)}% OCR confidence`; li.textContent = `${index + 1}. ${line.text || ""}  ·  ${confidence}`; container.append(li); });
}
function renderSummary(extraction) {
  const summary = $("#structured-summary"); summary.replaceChildren(); summary.classList.remove("hidden");
  const values = Object.entries(extraction.document_fields || {}).filter(([, field]) => field?.status === "found" && field.normalized_value);
  const heading = document.createElement("strong"); heading.textContent = `${values.length} supported field${values.length === 1 ? "" : "s"} found`; summary.append(heading);
  if (!values.length) { const p = document.createElement("p"); p.textContent = "Qwen found no values with sufficient document evidence. Review the OCR or source image."; summary.append(p); return; }
  const list = document.createElement("ul"); values.slice(0, 6).forEach(([key, field]) => { const li = document.createElement("li"); li.textContent = `${labels[key] || key}: ${field.normalized_value}`; list.append(li); }); summary.append(list);
}
async function runOcr(event) {
  event.preventDefault(); if (!state.file || !$("#provider-consent").checked) return;
  showStep(2); $("#run-qwen").disabled = true; $("#to-review").disabled = true; $("#raw-ocr").textContent = "Running local OCR…"; $("#raw-ocr").classList.remove("placeholder");
  setProgress("Stage 1 of 2 · Extracting original text with OCR…", 15); status("OCR is processing the document.");
  try {
    const result = await request("/ocr/process", { method: "POST", body: fileForm() }); state.ocr = result.raw_ocr_text || [];
    $("#raw-count").textContent = `${result.line_count} lines${result.confidence_available ? " · confidence available" : ""}`;
    $("#raw-ocr").textContent = textLines(state.ocr) || "No text was recognized."; $("#raw-ocr").classList.toggle("placeholder", !state.ocr.length);
    $("#run-qwen").disabled = !state.ocr.length; $("#selected-doc-label").textContent = $("#document-type").selectedOptions[0].textContent; $('.step-link[data-step="2"]').disabled = false;
    setProgress("OCR complete · Review the original text, then start Qwen.", 50); status("OCR complete. Inspect the original text before Qwen refinement.", "success");
  } catch (error) { $("#raw-ocr").textContent = error.message; status(error.message, "error"); setProgress("OCR failed", 0); }
}
async function runQwen() {
  if (!state.ocr?.length || !state.file) return;
  $("#run-qwen").disabled = true; $("#qwen-state").textContent = "Processing…"; $("#refined-ocr").textContent = "Sending OCR text and source image to local Qwen…"; $("#refined-ocr").classList.remove("placeholder");
  setProgress("Stage 2 of 2 · Local Qwen is checking the source and extracting fields…", 65); status("Qwen is processing OCR text with the source image as evidence.");
  try {
    const data = fileForm({ document_type: $("#document-type").value, raw_ocr_text: JSON.stringify(state.ocr) });
    state.extraction = await request("/documents/review", { method: "POST", body: data }); state.documentId = state.extraction.document_id;
    $("#qwen-state").textContent = "Complete"; $("#refined-ocr").textContent = textLines(state.extraction.refined_ocr_text) || "No refined text returned.";
    renderSummary(state.extraction); $("#to-review").disabled = false; $('.step-link[data-step="3"]').disabled = false;
    setProgress("Qwen complete · Candidate fields are ready for your review.", 100); status("Extraction complete. Review and verify values before saving.", "success");
  } catch (error) { $("#qwen-state").textContent = "Failed"; $("#refined-ocr").textContent = error.message; status(error.message, "error"); setProgress("Qwen processing failed", 50); $("#run-qwen").disabled = false; }
}
function fieldStatus(field) { return field.status || (field.normalized_value ? "found" : "missing"); }
function renderFields() {
  const container = $("#field-list"); container.replaceChildren();
  const entries = Object.entries(state.extraction?.document_fields || {});
  const missing = entries.filter(([, field]) => fieldStatus(field) !== "found"); const shown = entries.filter(([, field]) => state.showMissing || fieldStatus(field) === "found");
  $("#toggle-missing").classList.toggle("hidden", missing.length === 0); $("#toggle-missing").textContent = state.showMissing ? "Hide missing or unreadable fields" : `Show ${missing.length} missing or uncertain fields`;
  $("#review-reasons").classList.toggle("hidden", !(state.extraction?.review_reasons || []).length); $("#review-reasons").textContent = (state.extraction?.review_reasons || []).join(" · ");
  if (!shown.length) { const empty = document.createElement("p"); empty.className = "muted"; empty.textContent = "No fields were extracted for this document type."; container.append(empty); }
  shown.forEach(([key, field]) => {
    const card = document.createElement("article"); card.className = `field-card ${fieldStatus(field) !== "found" ? "uncertain" : ""}`;
    const head = document.createElement("div"); head.className = "field-card-heading"; const title = document.createElement("label"); title.textContent = labels[key] || key.replaceAll("_", " ");
    const badge = document.createElement("span"); badge.className = "tiny-badge"; badge.textContent = fieldStatus(field) === "found" ? (field.user_verified ? "Verified" : "Needs review") : fieldStatus(field).replaceAll("_", " "); head.append(title, badge); card.append(head);
    const input = document.createElement("textarea"); input.rows = 1; input.value = field.normalized_value || ""; input.placeholder = fieldStatus(field) === "missing" ? "Not found in document" : "Unreadable"; input.setAttribute("aria-label", labels[key] || key); card.append(input);
    const evidence = document.createElement("p"); evidence.className = "field-evidence"; evidence.textContent = `Evidence: ${field.source_evidence?.join(" · ") || field.source_text || "No source evidence returned"}`; card.append(evidence);
    const meta = document.createElement("p"); meta.className = "field-meta"; const ai = field.confidence == null ? "AI confidence unavailable" : `AI confidence ${Math.round(field.confidence * 100)}% (not calibrated)`; const ocr = field.ocr_confidence == null ? "OCR confidence unavailable" : `OCR confidence ${Math.round(field.ocr_confidence * 100)}%`; meta.textContent = `${ai} · ${ocr}${field.correction_reason ? ` · Correction: ${field.correction_reason}` : ""}`; card.append(meta);
    const actions = document.createElement("div"); actions.className = "field-actions"; const save = document.createElement("button"); save.type = "button"; save.className = "text-button"; save.textContent = "Save field"; const verify = document.createElement("button"); verify.type = "button"; verify.className = "text-button verify-field"; verify.textContent = field.user_verified ? "Verified ✓" : "Verify value"; verify.disabled = fieldStatus(field) !== "found" && !input.value.trim();
    save.addEventListener("click", () => patchField(key, input.value, false)); verify.addEventListener("click", () => patchField(key, input.value, true)); actions.append(save, verify); card.append(actions); container.append(card);
  });
  $("#approve-document").disabled = !entries.some(([, field]) => field.user_verified);
}
async function patchField(key, value, verified) {
  try { state.extraction = await request(`/documents/${state.documentId}/fields/${encodeURIComponent(`document_fields.${key}`)}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ normalized_value: value || null, user_verified: verified }) }); renderFields(); status(verified ? "Field verified." : "Field correction saved.", "success"); }
  catch (error) { status(error.message, "error"); }
}
async function renderReview() {
  if (!state.extraction) return;
  $("#review-description").textContent = `${$("#selected-doc-label").textContent} · Review evidence and verify each value you want to save.`;
  $("#source-type").textContent = state.extraction.document_type.replaceAll("_", " "); $("#review-raw").replaceChildren(); $("#review-refined").replaceChildren();
  state.extraction.raw_ocr_text.forEach((line) => { const li = document.createElement("li"); li.textContent = line.text; $("#review-raw").append(li); });
  state.extraction.refined_ocr_text.forEach((line) => { const li = document.createElement("li"); li.textContent = line.text; $("#review-refined").append(li); });
  renderFields();
  if (state.file && state.objectUrl) { const pdf = state.file.type === "application/pdf"; $("#review-image").classList.toggle("hidden", pdf); $("#review-pdf").classList.toggle("hidden", !pdf); if (pdf) $("#review-pdf").src = state.objectUrl; else $("#review-image").src = state.objectUrl; }
  else {
    try {
      const response = await fetch(`/documents/${state.documentId}/image`); if (!response.ok) throw new Error("Source image is unavailable.");
      const blob = await response.blob(); if (state.objectUrl) URL.revokeObjectURL(state.objectUrl); state.objectUrl = URL.createObjectURL(blob);
      const pdf = blob.type === "application/pdf"; $("#review-image").classList.toggle("hidden", pdf); $("#review-pdf").classList.toggle("hidden", !pdf);
      if (pdf) $("#review-pdf").src = state.objectUrl; else $("#review-image").src = state.objectUrl;
    } catch (error) { status(error.message, "error"); }
  }
  $("#delete-document").disabled = !state.documentId;
}
async function approve() {
  try { await request(`/documents/${state.documentId}/approve`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) }); status("Verified fields saved to your local profile.", "success"); $("#approve-document").textContent = "Approved ✓"; }
  catch (error) { status(error.message, "error"); }
}
function renderDocuments(items) {
  const list = $("#document-list"); list.replaceChildren();
  if (!items.length) { const li = document.createElement("li"); li.textContent = "No saved documents."; list.append(li); return; }
  items.forEach((item) => { const li = document.createElement("li"); const button = document.createElement("button"); button.type = "button"; button.className = "document-item"; button.textContent = `${item.document_type || "Document"} · ${item.created_at || item.document_id || "saved"}`; button.addEventListener("click", async () => { try { state.extraction = await request(`/documents/${item.document_id}`); state.documentId = state.extraction.document_id; state.file = null; $("#selected-doc-label").textContent = state.extraction.document_type.replaceAll("_", " "); renderReview(); $('.step-link[data-step="3"]').disabled = false; showStep(3); $("#library-dialog").close(); } catch (error) { status(error.message, "error"); } }); li.append(button); list.append(li); });
}
async function loadLibrary() {
  try {
    const [documents, profile] = await Promise.all([request("/documents"), request("/profile")]); renderDocuments(documents);
    const view = $("#profile-view"); view.replaceChildren(); const fields = Object.entries(profile.fields || {});
    if (!fields.length) { view.textContent = "No verified profile values."; return; }
    fields.forEach(([key, item]) => { const p = document.createElement("p"); p.textContent = `${fieldLabel(key)}: ${item.normalized_value || item.value || ""}`; view.append(p); });
  } catch (error) { status(error.message, "error"); }
}
$("#upload-form").addEventListener("submit", runOcr);
$("#run-qwen").addEventListener("click", runQwen);
$("#to-review").addEventListener("click", () => { renderReview(); showStep(3); });
$("#back-to-upload").addEventListener("click", () => showStep(1)); $("#back-to-process").addEventListener("click", () => showStep(2));
$("#approve-document").addEventListener("click", approve); $("#toggle-missing").addEventListener("click", () => { state.showMissing = !state.showMissing; renderFields(); });
$("#provider-consent").addEventListener("change", updateStartButton); $("#document-file").addEventListener("change", (event) => setFile(event.target.files[0]));
$("#dropzone").addEventListener("dragover", (event) => { event.preventDefault(); $("#dropzone").classList.add("dragging"); }); $("#dropzone").addEventListener("dragleave", () => $("#dropzone").classList.remove("dragging"));
$("#dropzone").addEventListener("drop", (event) => { event.preventDefault(); $("#dropzone").classList.remove("dragging"); const file = event.dataTransfer.files[0]; if (file) { const transfer = new DataTransfer(); transfer.items.add(file); $("#document-file").files = transfer.files; setFile(file); } });
$("#dropzone").addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); $("#document-file").click(); } });
$("#remove-file").addEventListener("click", () => { if (state.objectUrl) URL.revokeObjectURL(state.objectUrl); state.file = null; state.objectUrl = null; $("#document-file").value = ""; $("#upload-preview").classList.add("hidden"); $("#file-label").textContent = "Drop a document here"; updateStartButton(); });
$('.step-link[data-step="1"]').addEventListener("click", () => showStep(1)); $('.step-link[data-step="2"]').addEventListener("click", () => { if (state.ocr) showStep(2); }); $('.step-link[data-step="3"]').addEventListener("click", () => { if (state.extraction) { renderReview(); showStep(3); } });
$("#open-library").addEventListener("click", async () => { await loadLibrary(); $("#library-dialog").showModal(); }); $("#close-library").addEventListener("click", () => $("#library-dialog").close());
$("#delete-document").addEventListener("click", async () => { if (!state.documentId || !confirm("Delete this saved document and its source image?")) return; try { await request(`/documents/${state.documentId}`, { method: "DELETE" }); state.extraction = null; state.documentId = null; showStep(1); status("Document deleted.", "success"); } catch (error) { status(error.message, "error"); } });
$("#delete-profile").addEventListener("click", async () => { if (!confirm("Delete all verified profile values?")) return; try { await request("/profile", { method: "DELETE" }); await loadLibrary(); status("Verified profile deleted.", "success"); } catch (error) { status(error.message, "error"); } });
request("/ocr/config").then((config) => { $("#provider-disclosure").textContent = config.disclosure; $("#provider-consent").disabled = false; }).catch((error) => { $("#provider-disclosure").textContent = `Could not load processing configuration: ${error.message}`; });
