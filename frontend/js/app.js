const statusMessage = document.querySelector("#status-message");
const uploadForm = document.querySelector("#upload-form");
const fileInput = document.querySelector("#document-file");
const providerDisclosure = document.querySelector("#provider-disclosure");
const providerConsent = document.querySelector("#provider-consent");
const providerConsentLabel = document.querySelector("#provider-consent-label");
const uploadButton = uploadForm.querySelector("button[type=submit]");
const dropzone = document.querySelector("#dropzone");
const selectedType = document.querySelector("#document-type");
const processing = document.querySelector("#processing");
const progressBar = document.querySelector("#progress-bar");
const progressLabel = document.querySelector("#progress-label");
const sourcePreview = document.querySelector("#source-preview");
const reviewSection = document.querySelector("#review-section");
const fieldList = document.querySelector("#field-list");
const rawLines = document.querySelector("#raw-lines");
const refinedLines = document.querySelector("#refined-lines");
const documentList = document.querySelector("#document-list");
const profileView = document.querySelector("#profile-view");
const sourceImage = document.querySelector("#source-image");
const sourcePdf = document.querySelector("#source-pdf");
let activeDocument = null;
let previewUrl = null;
let activeMimeType = "image/jpeg";

const fieldLabels = {
  full_name: "Full name", full_name_ne: "Full name (Nepali)", full_name_en: "Full name (English)",
  date_of_birth: "Date of birth", date_of_birth_bs: "Date of birth (BS)", date_of_birth_ad: "Date of birth (AD)",
  citizenship_number: "Citizenship number", certificate_number: "Certificate number", national_id_number: "National identity number",
  passport_number: "Passport number", license_number: "Driving license number", gender: "Gender", nationality: "Nationality",
  address: "Address", permanent_address: "Permanent address", temporary_address: "Temporary address", father_name: "Father’s name",
  mother_name: "Mother’s name", grandfather_name: "Grandfather’s name", grandmother_name: "Grandmother’s name", spouse_name: "Spouse’s name",
  district: "District", municipality: "Municipality", ward_number: "Ward number", issuing_authority: "Issuing authority",
  issue_date: "Issue date", issue_date_bs: "Issue date (BS)", issue_date_ad: "Issue date (AD)", expiry_date: "Expiry date",
};

function setStatus(message, isError = false) {
  statusMessage.textContent = message;
  statusMessage.classList.toggle("error", isError);
  statusMessage.classList.toggle("success", !isError);
}

function updateSubmitState() {
  uploadButton.disabled = !providerConsent.checked || !fileInput.files.length;
}

function displayPreview(file, url = URL.createObjectURL(file)) {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = url;
  sourcePreview.classList.remove("hidden");
  const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
  sourceImage.classList.toggle("hidden", isPdf);
  sourcePdf.classList.toggle("hidden", !isPdf);
  if (isPdf) sourcePdf.src = url;
  else sourceImage.src = url;
  document.querySelector("#file-label").textContent = file.name;
}

function selectFile(file) {
  if (!file) return;
  const accepted = ["image/jpeg", "image/png", "application/pdf"];
  if (!accepted.includes(file.type) || file.size > 10 * 1024 * 1024) {
    setStatus(file.size > 10 * 1024 * 1024 ? "File exceeds the 10 MB limit." : "Choose a JPG, PNG or PDF document.", true);
    fileInput.value = "";
    updateSubmitState();
    return;
  }
  displayPreview(file);
  updateSubmitState();
  setStatus(file.type === "application/pdf" ? "PDF selected. The first page will be processed." : "Document selected. Review its preview before extraction.");
}

fileInput.addEventListener("change", () => selectFile(fileInput.files[0]));
providerConsent.addEventListener("change", updateSubmitState);
dropzone.addEventListener("dragover", (event) => { event.preventDefault(); dropzone.classList.add("dragging"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragging"));
dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("dragging");
  const file = event.dataTransfer.files[0];
  if (file) {
    const transfer = new DataTransfer();
    transfer.items.add(file);
    fileInput.files = transfer.files;
    selectFile(file);
  }
});
dropzone.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") { event.preventDefault(); fileInput.click(); }
});
document.querySelector("#remove-file").addEventListener("click", () => {
  fileInput.value = "";
  sourcePreview.classList.add("hidden");
  sourceImage.removeAttribute("src");
  sourcePdf.removeAttribute("src");
  document.querySelector("#file-label").textContent = "Drop a document here";
  updateSubmitState();
});

async function loadExtractionDisclosure() {
  try {
    const config = await request("/documents/config");
    providerDisclosure.textContent = `${config.disclosure} The uploaded source image and extraction are retained locally until you delete the document.`;
    providerConsentLabel.textContent = "I agree to process this document locally with LM Studio. No image or OCR text is sent to a cloud service.";
    providerConsent.disabled = false;
  } catch (error) {
    providerDisclosure.textContent = `Could not load provider privacy details: ${error.message}`;
    setStatus("Cannot upload until the configured provider and data handling are available.", true);
  }
}

loadExtractionDisclosure();

async function request(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : body.detail?.message || detail;
      const error = new Error(detail);
      error.fieldKey = body.detail?.field_key;
      error.status = response.status;
      throw error;
    } catch (error) {
      if (error instanceof Error && error.status) throw error;
    }
    throw new Error(detail);
  }
  return response.status === 204 ? null : response.json();
}

function fieldRows(extraction) {
  const rows = [];
  if (extraction.common_fields) {
    Object.entries(extraction.common_fields).forEach(([key, field]) => rows.push([`common_fields.${key}`, field]));
  }
  Object.entries(extraction.document_fields || {}).forEach(([key, field]) => rows.push([`document_fields.${key}`, field]));
  if (!rows.length || extraction.document_type === "citizenship") {
    Object.entries(extraction.fields || {}).forEach(([key, field]) => rows.push([key, field]));
  }
  return rows;
}

function needsManualReview(field) {
  const indices = field.source?.line_indices || [];
  return indices.some((index) => activeDocument.raw_ocr_text?.[index]?.low_confidence);
}

function displayLabel(key) {
  const field = key.includes(".") ? key.split(".").at(-1) : key;
  return fieldLabels[field] || field.replaceAll("_", " ");
}

function renderExtraction(extraction, filename = "", mimeType = null) {
  activeDocument = extraction;
  if (mimeType) activeMimeType = mimeType;
  reviewSection.classList.remove("hidden");
  const imageUrl = `/documents/${extraction.document_id}/image`;
  if (activeMimeType === "application/pdf") {
    sourceImage.classList.add("hidden");
    sourcePdf.classList.remove("hidden");
    sourcePdf.src = imageUrl;
  } else {
    sourcePdf.classList.add("hidden");
    sourceImage.classList.remove("hidden");
    sourceImage.src = imageUrl;
  }
  sourcePreview.classList.remove("hidden");
  if (filename) document.querySelector("#review-subtitle").textContent = `${filename} · Compare each suggested value with its source evidence.`;
  const reasons = document.querySelector("#review-reasons");
  reasons.textContent = extraction.review_reasons?.length
    ? `Manual review recommended: ${extraction.review_reasons.join("; ")}`
    : "Check each extracted value against the original document before confirming it.";
  reasons.classList.remove("hidden");

  rawLines.replaceChildren();
  (extraction.raw_ocr_text || []).forEach((line) => {
    const item = document.createElement("li");
    item.textContent = `${line.text}${line.low_confidence ? " — low OCR confidence" : ""}`;
    rawLines.append(item);
  });
  refinedLines.replaceChildren();
  (extraction.refined_ocr_text || []).forEach((line) => {
    const item = document.createElement("li");
    item.textContent = line.text;
    refinedLines.append(item);
  });

  fieldList.replaceChildren();
  fieldRows(extraction).forEach(([key, field]) => {
    const card = document.createElement("article");
    const lowConfidence = needsManualReview(field);
    const corrected = field.user_corrected === true;
    card.className = `field-card ${field.status}${lowConfidence ? " low-confidence" : ""}`;

    const heading = document.createElement("div");
    heading.className = "field-head";
    const titleGroup = document.createElement("div");
    const title = document.createElement("h3");
    title.className = "field-title";
    title.textContent = displayLabel(key);
    const fieldKey = document.createElement("p");
    fieldKey.className = "field-key";
    fieldKey.textContent = key;
    titleGroup.append(title, fieldKey);
    const badge = document.createElement("span");
    badge.className = `badge ${field.user_verified ? "verified" : lowConfidence ? "needs-review" : corrected ? "corrected" : field.status}`;
    badge.textContent = field.user_verified ? "Verified" : lowConfidence ? "Manual check" : corrected ? "Corrected · unverified" : "Unverified";
    heading.append(titleGroup, badge);

    const originalLabel = document.createElement("p");
    originalLabel.className = "source-text";
    originalLabel.textContent = "Original extracted text";
    const original = document.createElement("p");
    original.className = "original-value";
    original.textContent = field.original_ocr_text || field.original_text || "No value extracted";

    const evidence = document.createElement("p");
    evidence.className = "evidence-value";
    evidence.textContent = field.source_evidence?.length
      ? `Evidence: ${field.source_evidence.join(" · ")}${field.correction_reason ? ` — ${field.correction_reason}` : ""}`
      : "No source line was confidently mapped to this value.";

    const candidate = document.createElement("input");
    candidate.className = "candidate-input";
    candidate.type = "text";
    candidate.maxLength = 2000;
    candidate.setAttribute("aria-label", `${displayLabel(key)} reviewed value`);
    candidate.value = field.normalized_value || "";
    candidate.placeholder = field.status === "unreadable" ? "Enter the value after checking the document" : "No candidate extracted";

    const meta = document.createElement("p");
    meta.className = "field-meta";
    const extractionConfidence = field.confidence === null ? "Extraction confidence unavailable" : `Extraction confidence ${(field.confidence * 100).toFixed(1)}%`;
    const sourceConfidence = (field.source?.line_indices || []).map((index) => activeDocument.raw_ocr_text?.[index]?.confidence).filter((value) => value !== null && value !== undefined);
    const ocrConfidence = sourceConfidence.length ? `OCR confidence ${(Math.min(...sourceConfidence) * 100).toFixed(1)}%` : "OCR confidence unavailable";
    meta.textContent = `${extractionConfidence} · ${ocrConfidence}`;

    const actions = document.createElement("div");
    actions.className = "field-actions";
    const confirm = document.createElement("button");
    confirm.className = "secondary";
    confirm.type = "button";
    confirm.textContent = field.user_verified ? "Save correction and verify" : "Save and verify field";
    confirm.addEventListener("click", async () => {
      try {
        const updated = await request(`/documents/${activeDocument.document_id}/fields/${encodeURIComponent(key)}`, {
          method: "PATCH", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ normalized_value: candidate.value, user_verified: true }),
        });
        renderExtraction(updated);
        setStatus(`${displayLabel(key)} saved and verified.`);
      } catch (error) { setStatus(error.message, true); }
    });
    actions.append(confirm);
    card.append(heading, originalLabel, original, evidence, candidate, meta, actions);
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
    title.textContent = `${entry.document_type} · ${entry.approved_at ? "approved" : "review pending"} · ${new Date(entry.created_at).toLocaleString()}`;
    const open = document.createElement("button");
    open.className = "secondary";
    open.type = "button";
    open.textContent = "Review";
    open.addEventListener("click", async () => {
      try { renderExtraction(await request(`/documents/${entry.id}`), "", entry.image_mime || "image/jpeg"); setStatus("Loaded saved document candidates."); }
      catch (error) { setStatus(error.message, true); }
    });
    item.append(title, open);
    documentList.append(item);
  });
}

uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!fileInput.files.length) return;
  if (!providerConsent.checked) return setStatus("Consent to the provider data handling before uploading.", true);
  uploadButton.disabled = true;
  processing.classList.remove("hidden");
  progressBar.style.width = "12%";
  progressLabel.textContent = "Validating and preparing the document…";
  const progressStages = ["Running Nepali and English OCR…", "Comparing OCR with the source using local Qwen…", "Validating evidence and preparing fields…"];
  let stage = 0;
  const progressTimer = setInterval(() => {
    stage = Math.min(stage + 1, progressStages.length - 1);
    progressLabel.textContent = progressStages[stage];
    progressBar.style.width = `${35 + stage * 25}%`;
  }, 900);
  setStatus("Processing locally. Larger documents may take a minute or two.");
  try {
    const body = new FormData();
    body.append("file", fileInput.files[0]);
    body.append("consent", "true");
    body.append("document_type", selectedType.value);
    const result = await request("/documents/review", { method: "POST", body });
    progressBar.style.width = "100%";
    progressLabel.textContent = "Extraction ready for your review.";
    renderExtraction(result, fileInput.files[0].name, fileInput.files[0].type);
    await loadDocuments();
    setStatus("Extraction complete. Compare candidates with the source image and verify fields individually.");
  } catch (error) { setStatus(error.message, true); }
  finally {
    clearInterval(progressTimer);
    window.setTimeout(() => processing.classList.add("hidden"), 1200);
    updateSubmitState();
  }
});

document.querySelector("#approve-document").addEventListener("click", async () => {
  if (!activeDocument) return setStatus("Upload or open a document first.", true);
  try {
    let replaceExisting = [];
    for (;;) {
      try {
        await request(`/documents/${activeDocument.document_id}/approve`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ replace_existing: replaceExisting }),
        });
        break;
      } catch (error) {
        if (error.status !== 409 || !error.fieldKey || !window.confirm(`Your profile already has a different verified value for ${displayLabel(error.fieldKey)}. Replace it with this document's verified value?`)) throw error;
        replaceExisting = [...replaceExisting, error.fieldKey];
      }
    }
    await loadDocuments();
    renderProfile(await request("/profile"));
    setStatus("Document approved. Only individually verified fields were saved to your profile.");
  } catch (error) { setStatus(error.message, true); }
});

document.querySelector("#delete-document").addEventListener("click", async () => {
  if (!activeDocument || !window.confirm("Delete this document, its retained image, and profile values sourced from it?")) return;
  try {
    await request(`/documents/${activeDocument.document_id}`, { method: "DELETE" });
    activeDocument = null;
    reviewSection.classList.add("hidden");
    await loadDocuments();
    setStatus("Document, retained image, and source-linked profile values were deleted.");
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
    label.textContent = displayLabel(key);
    const input = document.createElement("input");
    input.value = field.normalized_value || "";
    input.setAttribute("aria-label", `${displayLabel(key)} profile value`);
    const source = document.createElement("small");
    source.textContent = `Verified · source document ${field.source?.document_id || "unavailable"}`;
    const save = document.createElement("button");
    save.className = "secondary";
    save.type = "button";
    save.textContent = "Save profile edit";
    save.addEventListener("click", async () => {
      try {
        const update = (replaceExisting) => request(`/profile/fields/${encodeURIComponent(key)}`, {
          method: "PATCH", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            document_id: field.source.document_id,
            source_field_key: key,
            normalized_value: input.value,
            replace_existing: replaceExisting,
          }),
        });
        try { await update(false); }
        catch (error) {
          if (error.status !== 409 || !window.confirm(`Replace the existing verified ${displayLabel(key)} profile value?`)) throw error;
          await update(true);
        }
        setStatus(`${displayLabel(key)} profile value updated and verified.`);
        renderProfile(await request("/profile"));
      } catch (error) { setStatus(error.message, true); }
    });
    row.append(label, input, source, save);
    profileView.append(row);
  });
}

document.querySelector("#show-profile").addEventListener("click", async () => {
  try { renderProfile(await request("/profile")); setStatus("Loaded your local profile."); }
  catch (error) { setStatus(error.message, true); }
});

document.querySelector("#delete-profile").addEventListener("click", async () => {
  if (!window.confirm("Delete all verified profile fields? Saved source documents remain until deleted.")) return;
  try {
    await request("/profile", { method: "DELETE" });
    renderProfile({ fields: {}, confirmed: false });
    setStatus("Local profile deleted. Source documents remain available for separate deletion.");
  } catch (error) { setStatus(error.message, true); }
});

loadDocuments().catch((error) => setStatus(`Could not load local documents: ${error.message}`, true));
