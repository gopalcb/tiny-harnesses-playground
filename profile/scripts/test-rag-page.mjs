// Smoke-test the production route shell, lazy component and shared header in a DOM.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setTimeout as wait } from "node:timers/promises";
import { JSDOM } from "jsdom";

const build = new URL("../dist/profile/browser/", import.meta.url);
const base = "/tiny-harnesses-playground/";
const dom = new JSDOM(readFileSync(new URL("rag-agents/index.html", build), "utf8"), {
  url: "http://localhost" + base,
  runScripts: "outside-only",
  pretendToBeVisual: true,
});
const { window } = dom;
for (const key of ["window", "document", "location", "history", "HTMLElement", "Element", "Node",
  "requestAnimationFrame", "cancelAnimationFrame", "DOMParser", "MutationObserver", "Event"]) {
  globalThis[key] = window[key];
}
globalThis.getComputedStyle = window.getComputedStyle.bind(window);
window.scrollTo = () => {};
window.eval(document.querySelector("script:not([src])").textContent);
const requests = [];
const chatRequests = [];
let finishSearch;
let modelStatus = "offline";
const markdown = [
  "## Opening hours", "", "**9 am** [C1]", "", "- Weekdays", "- Saturdays",
  "", "| Day | Time |", "| --- | --- |", "| Monday | 9 am |",
  "", "```js", "const time = 9;", "```",
  "", "[unsafe](javascript:alert(1)) ![pixel](https://example.org/image)",
  "", '<img src="https://example.org" onerror="alert(1)"><script>alert(1)</script>',
].join("\n");
globalThis.fetch = async (url, options) => {
  const path = new URL(url, location.href).pathname;
  requests.push(path);
  if (path === base + "content/workspace.json") return new Response(readFileSync(new URL("content/workspace.json", build)));
  if (path === "/api/rag/session") return Response.json({ sessionId: "c".repeat(64) });
  if (path === "/api/rag/model/status") return Response.json({ status: modelStatus, model: "Qwen3.5-9B-4bit" });
  assert.equal(options.headers.get("X-RAG-Session"), "c".repeat(64));
  if (path === "/api/rag/chat") {
    chatRequests.push(JSON.parse(options.body));
    const { question } = JSON.parse(options.body);
    const tokens = question === "Markdown" ? [markdown.slice(0, 21), markdown.slice(21)] : ["Answer to " + question];
    const frames = tokens.map(token => `data: ${JSON.stringify({ token })}\n\n`).join("");
    if (question === "File count") {
      const tool = { name: "document_inventory", state: "completed", count: 1, files: ["handbook.md"] };
      return new Response("data: " + JSON.stringify({tool}) + "\n\n" + frames + "data: [DONE]\n\n", {
        headers: { "Content-Type": "text/event-stream" },
      });
    }
    if (question === "Markdown") {
      const tool = { name: "rag_retrieval", state: "running", queries: [], topK: 25, topN: 5 };
      const encoder = new TextEncoder();
      const body = new ReadableStream({
        start(controller) {
          const emit = () => controller.enqueue(encoder.encode(`data: ${JSON.stringify({ tool })}\n\n`));
          emit();
          finishSearch = () => {
            Object.assign(tool, {
              state: "completed", durationMs: 1260, queries: ["weekend hours", "Markdown"],
              results: [{ id: "C1", name: "handbook.md", chunk: 3 }],
            });
            emit();
            controller.enqueue(encoder.encode(frames + "data: [DONE]\n\n"));
            controller.close();
          };
        },
      });
      return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
    }
    return new Response(frames + "data: [DONE]\n\n", {
      headers: { "Content-Type": "text/event-stream" },
    });
  }
  if (path === "/api/rag/documents") return Response.json({ documents: [
    { id: "fixture", name: "handbook.md", chunks: 3, size: 1234, chunking: "semantic" },
  ] });
  throw new Error("Unexpected request " + path);
};

try {
  const entry = document.querySelector("script[type=module]").getAttribute("src");
  await import(new URL(entry, build));
  for (let attempt = 0; attempt < 100 && !document.querySelector(".library li strong"); attempt++) await wait(20);
  assert.equal(location.pathname, base + "rag-agents");
  assert.equal(document.title, "RAG Agent Chat");
  assert.equal(document.querySelectorAll("nav[aria-label='Main navigation']").length, 1);
  assert.equal(document.querySelector("nav a[aria-current=page]")?.textContent.trim(), "rag-agent-chat");
  assert.equal(document.querySelectorAll("main .workspace > section").length, 2);
  assert.equal(document.querySelector("main h1"), null);
  assert.deepEqual([...document.querySelectorAll(".workspace header h2")].map(h => h.textContent.trim()), [
    "RAG (embedding pipeline)",
    "Agent chat (handle prompt injection, retrieval, reranking, tool calls, output refinement)",
  ]);
  assert.equal(document.querySelector(".library li strong")?.textContent, "handbook.md");
  assert.match(document.querySelector(".library li").textContent, /3 chunks · Semantic/);
  assert.equal(document.querySelector("input[type=file]").accept, ".pdf,.docx,.txt,.md");
  assert.equal(document.querySelector("textarea").maxLength, 4000);
  assert.deepEqual(requests, [base + "content/workspace.json", "/api/rag/session", "/api/rag/model/status", "/api/rag/documents"]);
  const status = document.querySelector(".actions [role=status]");
  assert.equal(status.textContent, "Model server offline");
  assert.equal(document.querySelector("textarea").getAttribute("aria-describedby"), status.id);
  const send = document.querySelector(".actions button");
  assert.equal(window.getComputedStyle(send).getPropertyValue("--tm-control-height").trim(), "28px");
  modelStatus = "connected";
  document.dispatchEvent(new Event("visibilitychange"));
  for (let attempt = 0; attempt < 50 && status.dataset.status !== "connected"; attempt++) await wait(20);
  assert.equal(status.textContent, "Model connected (Qwen3.5-9B-4bit)");
  modelStatus = "running";
  document.dispatchEvent(new Event("visibilitychange"));
  for (let attempt = 0; attempt < 50 && status.dataset.status !== "running"; attempt++) await wait(20);
  assert.equal(status.textContent, "Model running (Qwen3.5-9B-4bit)");
  const composer = document.querySelector("textarea");
  const transcript = document.querySelector(".transcript");
  assert.equal(window.getComputedStyle(document.querySelector(".workspace")).paddingTop, "10px");
  function submit(question) {
    composer.value = question;
    composer.dispatchEvent(new Event("input"));
    composer.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter" }));
  }
  for (const question of ["First", "Second"]) {
    submit(question);
    const latest = () => transcript.querySelector("article:last-child .answer")?.textContent.trim();
    for (let attempt = 0; attempt < 50 && latest() !== "Answer to " + question; attempt++) await wait(20);
    assert.equal(latest(), "Answer to " + question);
    assert.equal(window.getComputedStyle(transcript.firstElementChild).marginTop, "auto");
  }
  assert.deepEqual([...transcript.querySelectorAll(".answer")].map(p => p.textContent.trim()), [
    "Answer to First", "Answer to Second",
  ]);
  // The first response has no sources. Its question still gives a follow-up context.
  assert.deepEqual(chatRequests[1].history, ["First"]);
  assert.equal(transcript.querySelector(".tool-call"), null);
  submit("Markdown");
  for (let attempt = 0; attempt < 50 && !transcript.querySelector(".tool-call"); attempt++) await wait(20);
  const tool = transcript.querySelector(".tool-call");
  assert.equal(tool.dataset.state, "running");
  const actionButtons = () => [...document.querySelectorAll(".actions button")];
  assert.deepEqual(actionButtons().map(b => b.textContent.trim()), ["Clear chat", "Stop"]);
  assert.equal(actionButtons()[0].disabled, true);
  assert.match(tool.textContent, /rag_retrieval/);
  tool.querySelector("summary").click();
  assert.equal(tool.open, true);
  finishSearch();
  for (let attempt = 0; attempt < 50 && !transcript.querySelector(".answer table"); attempt++) await wait(20);
  assert.equal(tool.dataset.state, "completed");
  assert.equal(tool.open, true);
  assert.equal(transcript.querySelectorAll(".tool-call").length, 1);
  assert.match(tool.querySelector("summary").textContent, /1 passage.*1\.3 s/);
  assert.match(tool.textContent, /weekend hours/);
  assert.match(tool.textContent, /25 chunks.*5 passages/);
  assert.match(tool.textContent, /\[C1\] handbook.md · Chunk 3/);
  const answer = transcript.querySelector("article:last-child .answer");
  assert.equal(answer.querySelector("h2")?.textContent, "Opening hours");
  assert.equal(answer.querySelector("strong")?.textContent, "9 am");
  assert.match(answer.textContent, /\[C1\]/);
  assert.equal(answer.querySelectorAll("ul li").length, 2);
  assert.equal(answer.querySelector("table td")?.textContent, "Monday");
  assert.equal(answer.querySelector("pre code")?.textContent.trim(), "const time = 9;");
  assert.equal(answer.querySelector("a, img, script, [onerror]"), null);
  submit("File count");
  const inventory = () => transcript.querySelector("article:last-child .tool-call");
  for (let attempt = 0; attempt < 50 && !inventory()?.textContent.includes("document_inventory"); attempt++) await wait(20);
  assert.match(inventory().textContent, /document_inventory/);
  assert.match(inventory().textContent, /1 file/);
  assert.match(inventory().textContent, /handbook.md/);
  const nav = () => [...document.querySelectorAll(".featured-nav a")];
  const labels = ["rag-agent-chat", "tiny-harness", "rag-memory-mesh-cli", "monorepo-achieve"];
  assert.deepEqual(nav().map(a => a.textContent.trim()), labels);
  const away = nav()[3];
  const click = a => a.dispatchEvent(new window.MouseEvent("click", { bubbles: true, cancelable: true, button: 0 }));
  click(away);
  for (let attempt = 0; attempt < 100 && document.querySelector(".transcript"); attempt++) await wait(20);
  assert.equal(document.querySelector(".transcript"), null);
  assert.deepEqual(nav().map(a => a.textContent.trim()), labels);
  assert.equal(nav()[3].getAttribute("aria-current"), "page");
  click(nav()[0]);
  for (let attempt = 0; attempt < 100 && !document.querySelector(".library li strong"); attempt++) await wait(20);
  assert.equal(document.querySelector(".library li strong")?.textContent, "handbook.md");
  assert.equal(document.querySelectorAll(".transcript article").length, 4);
  assert.equal(requests.filter(path => path === "/api/rag/session").length, 1);
  assert.deepEqual(actionButtons().map(b => b.textContent.trim()), ["Clear chat", "Send"]);
  actionButtons()[0].click();
  for (let attempt = 0; attempt < 50 && document.querySelector(".transcript article"); attempt++) await wait(20);
  assert.equal(document.querySelector(".transcript article"), null);
  assert.equal(document.querySelector(".library li strong")?.textContent, "handbook.md");
  assert.deepEqual(actionButtons().map(b => b.textContent.trim()), ["Send"]);
  console.log("RAG route, session across menus, inventory, model recovery, chat and Markdown passed.");
} finally {
  window.close();
}
