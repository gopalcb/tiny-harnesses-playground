import { api } from "./api.js";

const labels = {
  running: "Running",
  connected: "Connected",
  offline: "Offline",
  disabled: "Model disabled",
  unavailable: "Model unavailable",
  unknown: "Status unknown",
};

export function watchModel() {
  const indicator = document.getElementById("model-status");
  const state = document.getElementById("model-state");
  const name = document.getElementById("model-name");
  const lifetime = new AbortController();
  let pending = false;

  async function refresh() {
    if (pending || document.hidden || lifetime.signal.aborted) return;
    pending = true;
    let result;
    try {
      const response = await fetch(api("model/status"), {
        credentials: "omit",
        cache: "no-store",
        signal: AbortSignal.any([lifetime.signal, AbortSignal.timeout(5000)]),
      });
      if (response.ok) result = await response.json();
    } catch {
      // The chat controls remain usable while the status service is unavailable.
    } finally {
      pending = false;
    }
    if (lifetime.signal.aborted) return;
    const status = Object.hasOwn(labels, result?.status) ? result.status : "unknown";
    const model = result?.model ?? "";
    if (indicator.dataset.status === status && name.textContent === model) return;
    indicator.dataset.status = status;
    state.textContent = labels[status];
    name.textContent = model;
  }

  refresh();
  const timer = setInterval(refresh, 15000);
  document.addEventListener("visibilitychange", refresh, { signal: lifetime.signal });
  return () => {
    clearInterval(timer);
    lifetime.abort();
  };
}
