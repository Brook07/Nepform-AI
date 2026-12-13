const statusMessage = document.querySelector("#status-message");
const uploadForm = document.querySelector("#upload-form");
const fileInput = document.querySelector("#document-file");
const reviewSection = document.querySelector("#review-section");
const fieldList = document.querySelector("#field-list");
const rawLines = document.querySelector("#raw-lines");
const documentList = document.querySelector("#document-list");
const profileView = document.querySelector("#profile-view");
let activeDocument = null;

const fieldLabels = {
  full_name_ne: "Full name (Nepali)", full_name_en: "Full name (English)",
  date_of_birth_bs: "Date of birth (BS)", date_of_birth_ad: "Date of birth (AD)",
  citizenship_number: "Citizenship number", gender: "Gender", father_name: "Father’s name",
  mother_name: "Mother’s name", permanent_address: "Permanent address", district: "District",
  municipality: "Municipality", ward_number: "Ward number", issuing_authority: "Issuing authority",
  issue_date_bs: "Issue date (BS)", issue_date_ad: "Issue date (AD)",
};

function setStatus(message, isError = false) {
  statusMessage.textContent = message;
  statusMessage.classList.toggle("error", isError);
}

async function request(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try { detail = (await response.json()).detail || detail; } catch { /* keep generic error */ }
    throw new Error(detail);
  }
  return response.status === 204 ? null : response.json();
}

function renderExtraction(extraction) {
  activeDocument = extraction;
  reviewSection.classList.remove("hidden");
  rawLines.replaceChildren();
  extraction.raw_ocr_text.forEach((line) => {
    const item = document.createElement("li");
    item.textContent = line.text;
    rawLines.append(item);
  });

  fieldList.replaceChildren();
  const reviewFields = extraction.document_type === "citizenship"
    ? Object.entries(extraction.fields)
    : [
      ...Object.entries(extraction.common_fields || {}).map(([key, field]) => [`common_fields.${key}`, field]),
      ...Object.entries(extraction.document_fields || {}).map(([key, field]) => [`document_fields.${key}`, field]),
    ];
  Object.entries(reviewFields).forEach(([, [key, field]]) => {
    const card = document.createElement("article");
    const lowConfidence = field.confidence !== null && field.confidence < 0.65;
    card.className = `field-card ${field.status}${lowConfidence ? " low-confidence" : ""}`;

    const heading = document.createElement("div");
    heading.className = "field-head";
    const titleGroup = document.createElement("div");
    const title = document.createElement("h3");
    title.className = "field-title";
    title.textContent = fieldLabels[key] || key;
    const fieldKey = document.createElement("p");
    fieldKey.className = "field-key";
    fieldKey.textContent = key;
    titleGroup.append(title, fieldKey);
    const badge = document.createElement("span");
    badge.className = `badge ${field.status}`;
    badge.textContent = field.user_verified ? "Confirmed" : field.status.replaceAll("_", " ");
    heading.append(titleGroup, badge);

    const originalLabel = document.createElement("p");
    originalLabel.className = "source-text";
    originalLabel.textContent = "Original OCR text";
    const original = document.createElement("p");
    original.className = "original-value";
    original.textContent = field.original_text || "No matching OCR line";

    const candidate = document.createElement("input");
    candidate.className = "candidate-input";
    candidate.type = "text";
    candidate.maxLength = 2000;
    candidate.setAttribute("aria-label", `${fieldLabels[key] || key} reviewed value`);
    candidate.value = field.normalized_value || "";
    candidate.placeholder = field.status === "unreadable" ? "Enter the value after checking the document" : "No candidate extracted";

    const meta = document.createElement("p");
    meta.className = "field-meta";
    const confidence = field.confidence === null ? "Confidence unavailable" : `OCR confidence ${(field.confidence * 100).toFixed(1)}%`;
    const source = field.source ? ` · source line${field.source.line_indices.length === 1 ? "" : "s"} ${field.source.line_indices.map((index) => index + 1).join(", ") || "user review"}` : "";
    meta.textContent = `${confidence}${source}`;

    const actions = document.createElement("div");
    actions.className = "field-actions";
    const confirm = document.createElement("button");
    confirm.className = "secondary";
    confirm.type = "button";
    confirm.textContent = field.user_verified ? "Update confirmed field" : "Save and confirm field";
    confirm.addEventListener("click", async () => {
      try {
        const updated = await request(`/documents/${activeDocument.document_id}/fields/${key}`, {
          method: "PATCH", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ normalized_value: candidate.value, user_verified: true }),
        });
        renderExtraction(updated);
        setStatus(`${fieldLabels[key] || key} saved and confirmed.`);
      } catch (error) { setStatus(error.message, true); }
    });
    actions.append(confirm);
    card.append(heading, originalLabel, original, candidate, meta, actions);
    fieldList.append(card);
  });
}

async function loadDocuments() {
  const documents = await request("/documents");
  documentList.replaceChildren();
  if (!documents.length) {
    const empty = document.createElement("li");
    empty.className = "muted";
    empty.textContent = "No saved documents.";
    documentList.append(empty);
    return;
  }
  documents.forEach((entry) => {
    const item = document.createElement("li");
    item.className = "document-item";
    const title = document.createElement("span");
    title.textContent = `${entry.document_type} · ${new Date(entry.created_at).toLocaleString()}`;
    const open = document.createElement("button");
    open.className = "secondary";
    open.type = "button";
    open.textContent = "Review";
    open.addEventListener("click", async () => {
      try { renderExtraction(await request(`/documents/${entry.id}`)); setStatus("Loaded saved document candidates."); }
      catch (error) { setStatus(error.message, true); }
    });
    item.append(title, open);
    documentList.append(item);
  });
}

uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!fileInput.files.length) return;
  const button = uploadForm.querySelector("button");
  button.disabled = true;
  setStatus("Uploading and extracting text…");
  try {
    const body = new FormData();
    body.append("file", fileInput.files[0]);
    const result = await request("/documents/upload", { method: "POST", body });
    renderExtraction(result);
    await loadDocuments();
    setStatus("Extraction complete. Review every candidate before confirming any field.");
  } catch (error) { setStatus(error.message, true); }
  finally { button.disabled = false; }
});

document.querySelector("#confirm-profile").addEventListener("click", async () => {
  if (!activeDocument) return setStatus("Upload or open a document first.", true);
  try {
    const profile = await request("/profile/confirm", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ document_ids: [activeDocument.document_id] }),
    });
    renderProfile(profile);
    setStatus("Confirmed fields are now in your local profile.");
  } catch (error) { setStatus(error.message, true); }
});

document.querySelector("#delete-document").addEventListener("click", async () => {
  if (!activeDocument || !window.confirm("Delete this document and profile values sourced from it?")) return;
  try {
    await request(`/documents/${activeDocument.document_id}`, { method: "DELETE" });
    activeDocument = null;
    reviewSection.classList.add("hidden");
    await loadDocuments();
    setStatus("Document and its source-linked profile values were deleted.");
  } catch (error) { setStatus(error.message, true); }
});

function renderProfile(profile) {
  profileView.replaceChildren();
  const entries = Object.entries(profile.fields || {});
  if (!entries.length) {
    profileView.textContent = profile.confirmed ? "The profile has no confirmed fields." : "No confirmed profile yet.";
    return;
  }
  entries.forEach(([key, field]) => {
    const row = document.createElement("div");
    row.className = "profile-entry";
    const label = document.createElement("strong");
    label.textContent = fieldLabels[key] || key;
    const value = document.createElement("span");
    value.textContent = field.normalized_value || "";
    row.append(label, value);
    profileView.append(row);
  });
}

document.querySelector("#show-profile").addEventListener("click", async () => {
  try { renderProfile(await request("/profile")); setStatus("Loaded your local profile."); }
  catch (error) { setStatus(error.message, true); }
});

document.querySelector("#delete-profile").addEventListener("click", async () => {
  if (!window.confirm("Delete all confirmed profile fields? Saved OCR documents remain until deleted.")) return;
  try {
    await request("/profile", { method: "DELETE" });
    renderProfile({ fields: {}, confirmed: false });
    setStatus("Local profile deleted. Source documents remain available for separate deletion.");
  } catch (error) { setStatus(error.message, true); }
});

loadDocuments().catch((error) => setStatus(`Could not load local documents: ${error.message}`, true));
