const MAX_FILE_SIZE = 10 * 1024 * 1024;
const ACCEPTED_TYPES = new Set(["image/jpeg", "image/png"]);

export function validateDocument(file) {
  if (!file) throw new Error("Choose a document to continue.");
  if (!ACCEPTED_TYPES.has(file.type)) throw new Error("Choose a JPEG or PNG image.");
  if (file.size > MAX_FILE_SIZE) throw new Error("The document must be 10 MB or smaller.");
  if (!file.size) throw new Error("The selected document is empty.");
  return file;
}

export function normalizeExtractedFields(response) {
  const rawFields = response?.fields;
  if (!rawFields || typeof rawFields !== "object" || Array.isArray(rawFields)) {
    throw new Error("The processing service returned no reviewable fields.");
  }
  return Object.entries(rawFields).map(([key, candidate]) => {
    const item = candidate && typeof candidate === "object" ? candidate : { value: candidate };
    const value = item.normalized_value ?? item.value ?? item.original_text ?? "";
    return {
      key,
      label: key.replaceAll("_", " "),
      value: String(value ?? ""),
      original: String(item.original_text ?? value ?? ""),
      confidence: Number.isFinite(Number(item.confidence)) ? Number(item.confidence) : null,
    };
  }).filter((field) => field.value.trim());
}
