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
  if (message?.type === "NEPFORM_INSPECT" || message?.type === "NEPFORM_FILL") {
    handlePageAction(message)
      .then((result) => sendResponse({ ok: true, result }))
      .catch((error) => sendResponse({ ok: false, error: error.message }));
    return true;
  }
});

async function handlePageAction(message) {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab?.id) throw new Error("No active browser tab is available.");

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
  const response = await chrome.tabs.sendMessage(tab.id, {
    type: "NEPFORM_FILL_CONTENT",
    approvedFields: message.approvedFields,
  }, { frameId: 0 });
  if (!response?.ok) throw new Error(response?.error || "The page did not return a fill result.");
  return response.result;
}
