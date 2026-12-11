const healthUrl = "http://127.0.0.1:8000/health";
const statusMessage = document.querySelector("#connection-status");
const statusIndicator = document.querySelector("#status-indicator");
const checkButton = document.querySelector("#check-button");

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
