// All event payloads are text, including model-generated markup and tool output.
const node = (tag, text = "") => {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
};
const time = ms => ms < 1000 ? Math.round(ms) + " ms" : (ms / 1000).toFixed(1) + " s";

// Tool results often have a short verdict followed by a JSON report. Format
// that report separately so quotes, newlines and CSS stay readable.
function describe(data) {
  if (typeof data === "string") return data;
  if (typeof data.output === "string") {
    const split = data.output.indexOf("{");
    let output = data.output;
    if (split >= 0) {
      try {
        const report = JSON.parse(output.slice(split));
        output = output.slice(0, split).trim() + "\n" + JSON.stringify(report, null, 2);
      } catch { /* Plain text such as CSS can also contain braces. */ }
    }
    return data.name + " · " + time(data.duration_ms) + "\n" + output;
  }
  return JSON.stringify(data, null, 2);
}

export function createDetails(turn) {
  const started = performance.now();
  const panel = node("details");
  panel.className = "details";
  panel.open = true;
  const heading = node("summary", "Workflows");
  const counts = node("span");
  const list = node("ol");
  heading.append(counts);
  panel.append(heading, list);
  turn.append(panel);
  let tools = 0, checks = 0;
  function update() {
    counts.textContent = [
      tools ? tools + (tools === 1 ? " tool call" : " tool calls") : "",
      checks ? checks + (checks === 1 ? " test" : " tests") : "",
      time(performance.now() - started),
    ].filter(Boolean).join(" · ");
  }
  function add({ kind, title, data, elapsed_ms }) {
    if (kind === "browser") {
      const report = data.browser ?? data;
      const passed = !report.errors.length;
      kind = passed ? "result" : "error";
      title = (passed ? "Stage test passed" : "Draft needs changes") +
        " · " + report.width + " × " + report.height;
      data = report;
    }
    if (kind === "tool") tools++;
    if (kind === "test") checks++;
    const item = node("li");
    item.dataset.kind = kind;
    const timestamp = node("time", time(elapsed_ms ?? (performance.now() - started)));
    if (data != null) {
      const entry = node("details");
      const summary = node("summary", title);
      const body = node("pre", describe(data));
      body.tabIndex = 0;
      entry.append(summary, body);
      item.append(entry);
    } else item.append(node("span", title));
    item.prepend(timestamp);
    list.append(item);
    update();
  }
  const timer = setInterval(update, 1000);
  update();
  return {
    add,
    finish() {
      clearInterval(timer);
      update();
      panel.classList.add("finished");
    },
  };
}
