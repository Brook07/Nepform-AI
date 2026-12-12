const healthUrl = "http://127.0.0.1:8000/health";
const statusMessage = document.querySelector("#connection-status");
const statusIndicator = document.querySelector("#status-indicator");
const checkButton = document.querySelector("#check-button");
const inspectButton = document.querySelector("#inspect-button");
const inspectionStatus = document.querySelector("#inspection-status");
const fieldResults = document.querySelector("#field-results");
const fillButton = document.querySelector("#fill-button");
let inspectedTabId = null;

async function checkBackend() {
  statusMessage.textContent = "Checking local backend…";
  statusIndicator.className = "indicator checking";
  checkButton.disabled = true;

  try {
    const response = await fetch(healthUrl, { signal: AbortSignal.timeout(4000) });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);

    const result = await response.json();
    if (result.status !== "ok") throw new Error("Unexpected health response");

    statusMessage.textContent = "Connected and running";
    statusIndicator.className = "indicator connected";
  } catch {
    statusMessage.textContent = "Not connected. Start the backend and retry.";
    statusIndicator.className = "indicator disconnected";
  } finally {
    checkButton.disabled = false;
  }
}

checkButton.addEventListener("click", checkBackend);
checkBackend();

inspectButton.addEventListener("click", inspectCurrentTab);

async function inspectCurrentTab() {
  inspectButton.disabled = true;
  inspectionStatus.textContent = "Inspecting visible form controls…";
  fieldResults.replaceChildren();
  try {
    const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    if (!tab?.id) throw new Error("No active browser tab was found.");
    const [injected] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      files: ["content/content.js"],
    });
    if (!injected?.result) throw new Error("The page did not return form metadata.");

    inspectedTabId = tab.id;
    const { nonempty_field_ids: nonemptyFieldIds = [], ...metadata } = injected.result;
    const response = await fetch("http://127.0.0.1:8000/forms/match", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(metadata),
      signal: AbortSignal.timeout(6000),
    });
    if (!response.ok) throw new Error(`Local API returned HTTP ${response.status}.`);
    const result = await response.json();
    for (const match of result.matches) {
      const item = document.createElement("li");
      item.className = `match-card${match.eligible_for_review ? "" : " ineligible"}`;
      item.dataset.fieldId = match.field_id;
      const label = document.createElement("strong");
      label.className = "match-label";
      label.textContent = match.original_label || "Unlabelled field";
      const mapping = document.createElement("p");
      mapping.className = "match-meta";
      mapping.textContent = match.suggested_profile_field
        ? `${match.suggested_profile_field} · ${match.method} · ${match.method === "semantic" ? "cosine similarity" : "rule score"} ${match.confidence.toFixed(3)} · ${match.compatibility}`
        : "No safe profile mapping";
      const explanation = document.createElement("p");
      explanation.className = "match-meta";
      explanation.textContent = match.explanation;
      item.append(label, mapping, explanation);
      if (match.suggested_value !== null && match.suggested_value !== undefined) {
        const value = document.createElement("input");
        value.type = "text";
        value.className = "approved-value";
        value.maxLength = 2000;
        value.setAttribute("aria-label", `Reviewed value for ${match.suggested_profile_field}`);
        value.value = match.suggested_value;
        item.append(value);
      }
      const approveLabel = document.createElement("label");
      approveLabel.className = "check-row approve-control";
      const approve = document.createElement("input");
      approve.type = "checkbox";
      approve.className = "approve-field";
      approve.disabled = !match.eligible_for_review || !match.suggested_value;
      const approveText = document.createElement("span");
      approveText.textContent = "Approve this value for filling";
      approveLabel.append(approve, approveText);
      item.append(approveLabel);
      if (nonemptyFieldIds.includes(match.field_id)) {
        const overwriteLabel = document.createElement("label");
        overwriteLabel.className = "check-row";
        const overwrite = document.createElement("input");
        overwrite.type = "checkbox";
        overwrite.className = "overwrite-field";
        const overwriteText = document.createElement("span");
        overwriteText.textContent = "I explicitly approve replacing the existing value";
        overwriteLabel.append(overwrite, overwriteText);
        item.append(overwriteLabel);
      }
      fieldResults.append(item);
    }
    fillButton.disabled = false;
    inspectionStatus.textContent = `${result.matches.length} field(s) reviewed. ${result.skipped_count} sensitive or unsupported control(s) skipped. ${result.model_name ? `Model: ${result.model_name}` : ""}`;
  } catch (error) {
    inspectionStatus.textContent = error.message.includes("Cannot access")
      ? "This browser page does not allow inspection. Try a regular website tab."
      : `Could not inspect this tab: ${error.message}`;
  } finally {
    inspectButton.disabled = false;
  }
}

fillButton.addEventListener("click", async () => {
  if (!inspectedTabId) return;
  const approved = Array.from(fieldResults.querySelectorAll(".match-card")).flatMap((card) => {
    if (!card.querySelector(".approve-field")?.checked) return [];
    const value = card.querySelector(".approved-value")?.value ?? "";
    if (!value.trim()) return [];
    return [{
      fieldId: card.dataset.fieldId,
      value,
      overwriteExisting: Boolean(card.querySelector(".overwrite-field")?.checked),
    }];
  });
  if (!approved.length) {
    inspectionStatus.textContent = "Approve at least one compatible field before filling.";
    return;
  }
  fillButton.disabled = true;
  try {
    await chrome.scripting.executeScript({
      target: { tabId: inspectedTabId }, files: ["content/fill.js"],
    });
    const [result] = await chrome.scripting.executeScript({
      target: { tabId: inspectedTabId },
      args: [approved],
      func: (items) => globalThis.__NEPFORM_AI_FILL?.(items) || { error: "Page inspection expired. Inspect the page again." },
    });
    if (result?.result?.error) throw new Error(result.result.error);
    const details = result?.result || { filled: [], skipped: ["Page did not return a fill result."] };
    const labelsById = new Map(Array.from(fieldResults.querySelectorAll(".match-card")).map((card) => [
      card.dataset.fieldId, card.querySelector(".match-label")?.textContent || card.dataset.fieldId,
    ]));
    const filledLabels = details.filled.map((fieldId) => labelsById.get(fieldId) || fieldId);
    inspectionStatus.textContent = `${filledLabels.length} field(s) filled${filledLabels.length ? `: ${filledLabels.join(", ")}` : ""}. ${details.skipped.length ? `Skipped: ${details.skipped.join("; ")}` : "No fields skipped."} The page was not submitted.`;
  } catch (error) {
    inspectionStatus.textContent = `Could not fill approved fields: ${error.message}`;
  } finally {
    fillButton.disabled = false;
  }
});
