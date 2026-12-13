// Chrome supports restricting session storage to trusted extension contexts;
// Firefox may not expose this method (or session storage) in every version.
chrome.storage.session?.setAccessLevel?.({ accessLevel: "TRUSTED_CONTEXTS" });

chrome.action.onClicked.addListener(() => {
  if (globalThis.browser?.sidebarAction) {
    browser.sidebarAction.open();
  }
});

let lastInspectedTabId = null;
const inspectedTabStorageKey = "nepformInspectedTabId";

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (["NEPFORM_INSPECT", "NEPFORM_FILL", "NEPFORM_UNDO"].includes(message?.type)) {
    handlePageAction(message)
      .then((result) => sendResponse({ ok: true, result }))
      .catch((error) => sendResponse({ ok: false, error: error.message }));
    return true;
  }
});

async function handlePageAction(message) {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab?.id) throw new Error("No active browser tab is available.");

  if (message.type === "NEPFORM_UNDO") {
    const [execution] = await chrome.scripting.executeScript({
      target: { tabId: tab.id, frameIds: [0] },
      args: [message.transactionId],
      func: async (transactionId) => {
        if (typeof globalThis.__NEPFORM_AI_UNDO !== "function") throw new Error("Undo is no longer available on this page.");
        return globalThis.__NEPFORM_AI_UNDO(transactionId);
      },
    });
    if (!execution?.result) throw new Error("The page did not return an undo result.");
    return execution.result;
  }

  if (message.type === "NEPFORM_INSPECT") {
    const [injection] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      files: ["content/content.js", "content/fill.js"],
    });
    if (!injection?.result) throw new Error("The page did not return form fields.");
    lastInspectedTabId = tab.id;
    try {
      await chrome.storage.session.set({ [inspectedTabStorageKey]: tab.id });
    } catch {
      // Keep the in-memory ID as a fallback for restricted browser contexts.
    }
    return injection.result;
  }

  let scannedTabId = lastInspectedTabId;
  try {
    const saved = await chrome.storage.session.get(inspectedTabStorageKey);
    scannedTabId = saved[inspectedTabStorageKey] ?? scannedTabId;
  } catch {
    // The in-memory ID remains available in browsers without session storage.
  }
  if (scannedTabId !== null && scannedTabId !== tab.id) {
    throw new Error("The active page changed. Scan this page again before filling.");
  }
  // A page navigation or reload after scanning removes its content-script
  // listeners. Reinstall the scripts before sending the fill request so the
  // button does not fail with "Receiving end does not exist".
  await chrome.scripting.executeScript({
    target: { tabId: tab.id, frameIds: [0] },
    files: ["content/content.js", "content/fill.js"],
  });
  const [execution] = await chrome.scripting.executeScript({
    target: { tabId: tab.id, frameIds: [0] },
    args: [message.approvedFields || []],
    func: async (approvedFields) => {
      if (typeof globalThis.__NEPFORM_AI_FILL !== "function") {
        throw new Error("Fill logic did not load on this page. Scan the page again and retry.");
      }
      return globalThis.__NEPFORM_AI_FILL(approvedFields);
    },
  });
  if (!execution?.result) throw new Error("The page did not return a fill result.");
  return execution.result;
}
