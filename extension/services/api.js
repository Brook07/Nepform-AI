import { validateDocument } from "./document.js";

const API_BASE_URL = "http://127.0.0.1:8000";

export async function matchVerifiedProfile(inspection) {
  const response = await fetch(`${API_BASE_URL}/forms/match`, {
    method: "POST",
    credentials: "omit",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      fields: inspection.fields || [],
      skipped: inspection.skipped || [],
    }),
  });
  let payload;
  try { payload = await response.json(); }
  catch { throw new Error("The local profile service returned an invalid response."); }
  if (!response.ok) {
    const detail = typeof payload.detail === "string" ? payload.detail : "Could not match this form to your verified profile.";
    throw new Error(detail);
  }
  return payload;
}

export async function uploadDocument(file, onProgress = () => {}) {
  validateDocument(file);
  const body = new FormData();
  body.append("file", file, file.name);

  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `${API_BASE_URL}/documents/extract`);
    request.responseType = "json";
    // Classification + structured extraction can require two model calls;
    // uncertain layouts may also run the local OCR fallback.
    request.timeout = 240_000;
    request.withCredentials = false;
    request.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) onProgress("uploading", event.loaded, event.total);
    });
    request.addEventListener("load", () => {
      if (request.status < 200 || request.status >= 300) {
        const detail = request.response?.detail;
        if (typeof detail === "string") return reject(new Error(detail));
        if (request.status >= 500) return reject(new Error("Document processing is temporarily unavailable. Try again later."));
        return reject(new Error(`Document upload was rejected (HTTP ${request.status}).`));
      }
      onProgress("processing", file.size, file.size);
      resolve(request.response);
    });
    request.addEventListener("error", () => reject(new Error("Could not reach the local backend. Start it at http://127.0.0.1:8000 and try again.")));
    request.addEventListener("timeout", () => reject(new Error("Document processing exceeded four minutes. Try a smaller, clearer image or check the backend/Gemini connection.")));
    request.send(body);
  });
}
