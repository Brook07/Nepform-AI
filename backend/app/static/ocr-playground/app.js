const API_URL = "/ocr/extract";
const imageInput = document.querySelector("#image-input");
const dropzone = document.querySelector("#dropzone");
const previewWrap = document.querySelector("#preview-wrap");
const preview = document.querySelector("#image-preview");
const extractButton = document.querySelector("#extract-button");
const statusBox = document.querySelector("#status");
const output = document.querySelector("#extracted-text");
const lineList = document.querySelector("#line-list");
const copyButton = document.querySelector("#copy-button");
const lineCount = document.querySelector("#line-count");
const consentCheckbox = document.querySelector("#consent-checkbox");
const providerChip = document.querySelector("#provider-chip");
const privacyDisclosure = document.querySelector("#privacy-disclosure");
let selectedFile = null;
let previewUrl = null;
let requestInProgress = false;
let providerConfigured = false;

fetch("/ocr/config")
  .then((response) => response.ok ? response.json() : Promise.reject(new Error("Could not load OCR provider settings.")))
  .then((config) => {
    providerConfigured = Boolean(config.configured);
    providerChip.textContent = `${config.model} · LM Studio local`;
    privacyDisclosure.textContent = config.disclosure;
    if (!config.configured) {
      privacyDisclosure.textContent += " Start the LM Studio Local Server and load the configured model to enable this playground.";
      setStatus("LM Studio Local Server may not be running or the model may not be loaded.", "error");
    }
    consentCheckbox.disabled = !config.configured;
    updateExtractButton();
  })
  .catch(() => {
    providerChip.textContent = "Backend unavailable";
    privacyDisclosure.textContent = "The selected image is processed by local LM Studio for OCR after consent. Provider configuration could not be loaded.";
    setStatus("Could not load backend provider settings.", "error");
  });

function updateExtractButton() {
  extractButton.disabled = requestInProgress || !providerConfigured || !selectedFile || !consentCheckbox.checked;
}

consentCheckbox.addEventListener("change", updateExtractButton);

function setStatus(message, state = "") {
  statusBox.textContent = message;
  statusBox.classList.toggle("error", state === "error");
  statusBox.classList.toggle("loading", state === "loading");
}

function validateFile(file) {
  if (!file) return "Choose an image first.";
  if (!["image/jpeg", "image/png"].includes(file.type)) return "Choose a JPG, JPEG or PNG image.";
  if (file.size > 10 * 1024 * 1024) return "The image exceeds the 10 MB upload limit.";
  return "";
}

function selectFile(file) {
  const error = validateFile(file);
  if (error) {
    selectedFile = null;
    imageInput.value = "";
    extractButton.disabled = true;
    setStatus(error, "error");
    return;
  }
  selectedFile = file;
  consentCheckbox.checked = false;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = URL.createObjectURL(file);
  preview.src = previewUrl;
  previewWrap.classList.remove("hidden");
  document.querySelector("#file-name").textContent = file.name;
  document.querySelector("#file-meta").textContent = `${file.type.toUpperCase()} · ${(file.size / 1024).toFixed(1)} KB`;
  updateExtractButton();
  setStatus("Image ready. Review the data notice and consent before sending it to local LM Studio.");
}

imageInput.addEventListener("change", () => selectFile(imageInput.files?.[0]));
dropzone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropzone.classList.add("dragging");
});
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragging"));
dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("dragging");
  const file = event.dataTransfer?.files?.[0];
  if (!file) return;
  selectFile(file);
  if (selectedFile) {
    const transfer = new DataTransfer();
    transfer.items.add(file);
    imageInput.files = transfer.files;
  }
});
dropzone.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    imageInput.click();
  }
});

extractButton.addEventListener("click", () => {
  const error = validateFile(selectedFile);
  if (error) return setStatus(error, "error");
  if (!providerConfigured) return setStatus("LM Studio is not configured on the backend.", "error");
  if (!consentCheckbox.checked) return setStatus("Consent is required before processing this image with local LM Studio.", "error");
  if (requestInProgress) return;

  const request = new XMLHttpRequest();
  const body = new FormData();
  body.append("file", selectedFile, selectedFile.name);
  body.append("consent", "true");
  requestInProgress = true;
  extractButton.disabled = true;
  extractButton.textContent = "Extracting…";
  setStatus("Preparing image upload…", "loading");

  request.open("POST", API_URL);
  request.responseType = "json";
  request.timeout = 240_000;
  request.upload.addEventListener("progress", (event) => {
    if (event.lengthComputable) {
      const percent = Math.round((event.loaded / event.total) * 100);
      setStatus(`Uploading image… ${percent}%`, "loading");
    }
  });
  request.upload.addEventListener("load", () => {
    setStatus("Upload complete. Extracting Nepali and English text with local LM Studio…", "loading");
  });
  request.addEventListener("load", () => {
    if (request.status < 200 || request.status >= 300) {
      const message = typeof request.response?.detail === "string"
        ? request.response.detail
        : `OCR request failed (HTTP ${request.status}).`;
      return finishWithError(message);
    }
    showResult(request.response);
  });
  request.addEventListener("error", () => finishWithError("Could not reach the local backend. Start FastAPI and retry."));
    request.addEventListener("timeout", () => finishWithError("Local OCR took longer than four minutes. Try again or use a smaller image."));
  request.addEventListener("loadend", () => {
    requestInProgress = false;
    updateExtractButton();
    extractButton.textContent = "Extract Text";
  });
  request.send(body);
});

function finishWithError(message) {
  setStatus(message, "error");
}

function showResult(result) {
  const lines = Array.isArray(result.lines) ? result.lines : [];
  output.value = result.extracted_text || "";
  copyButton.disabled = !output.value;
  lineCount.textContent = `${result.line_count ?? lines.length} ${lines.length === 1 ? "line" : "lines"}`;
  lineList.replaceChildren();
  if (!lines.length) {
    const empty = document.createElement("li");
    empty.className = "empty-lines";
    empty.textContent = "No text detected in this image.";
    lineList.append(empty);
    setStatus("OCR finished, but no text was detected.");
    return;
  }

  lines.forEach((line, index) => {
    const item = document.createElement("li");
    item.className = "line-item";
    const text = document.createElement("span");
    text.className = "line-text";
    text.textContent = `${index + 1}. ${line.text}`;
    item.append(text);
    if (typeof line.confidence === "number") {
      const confidence = document.createElement("span");
      confidence.className = `line-confidence${line.low_confidence ? " low" : ""}`;
      confidence.textContent = `${(line.confidence * 100).toFixed(1)}%`;
      confidence.title = line.low_confidence ? "Low OCR confidence; verify against the image." : "OCR confidence";
      item.append(confidence);
    }
    if (Array.isArray(line.bounding_box) && line.bounding_box.length) {
      const coordinates = document.createElement("span");
      coordinates.className = "line-coordinates";
      coordinates.textContent = `Box: ${line.bounding_box.map(([x, y]) => `(${Number(x).toFixed(1)}, ${Number(y).toFixed(1)})`).join(" ")}`;
      item.append(coordinates);
    }
    lineList.append(item);
  });
  setStatus(`OCR complete. LM Studio returned ${lines.length} ${lines.length === 1 ? "line" : "lines"}. Verify the result against the image.`);
}

copyButton.addEventListener("click", async () => {
  if (!output.value) return;
  try {
    await navigator.clipboard.writeText(output.value);
    setStatus("Extracted text copied to clipboard.");
  } catch {
    output.focus();
    output.select();
    const copied = document.execCommand("copy");
    setStatus(copied ? "Extracted text copied to clipboard." : "Select the text above and copy it.", copied ? "" : "error");
  }
});

document.querySelector("#clear-button").addEventListener("click", () => {
  selectedFile = null;
  consentCheckbox.checked = false;
  imageInput.value = "";
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  preview.removeAttribute("src");
  previewWrap.classList.add("hidden");
  document.querySelector("#file-name").textContent = "Drop an image here or browse";
  document.querySelector("#file-meta").textContent = "";
  output.value = "";
  lineCount.textContent = "No result";
  lineList.replaceChildren();
  const empty = document.createElement("li");
  empty.className = "empty-lines";
  empty.textContent = "No lines extracted yet.";
  lineList.append(empty);
  copyButton.disabled = true;
  updateExtractButton();
  setStatus("Choose an image to begin.");
});
