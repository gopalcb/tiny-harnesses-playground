import { api } from "./api.js";
// Only the random namespace is stored here. The server owns the saved responses.
function memoryId() {
  const key = "canvas-agent.memory";
  const fresh = crypto.randomUUID();
  try {
    const saved = localStorage.getItem(key);
    if (/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(saved)) return saved;
    localStorage.setItem(key, fresh);
  } catch {
    // Blocked storage limits recall to this page's lifetime.
  }
  return fresh;
}

export function setupMemory() {
  const id = memoryId();
  const open = document.getElementById("memory");
  const dialog = document.getElementById("memory-dialog");
  const remove = document.getElementById("clear-memory");
  const status = document.getElementById("memory-status");
  open.onclick = () => {
    status.textContent = "";
    remove.disabled = false;
    dialog.showModal();
  };
  remove.onclick = async () => {
    remove.disabled = true;
    status.textContent = "Clearing saved responses…";
    try {
      const response = await fetch(api("memory"), {
        method: "DELETE",
        credentials: "omit",
        headers: { "X-Canvas-Memory": id },
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) throw new Error();
      status.textContent = "Saved responses cleared.";
    } catch {
      status.textContent = "Couldn’t clear saved responses. Try again.";
      remove.disabled = false;
    }
  };
  return { id, setBusy(busy) { open.disabled = busy; } };
}
