// Smoke-test the production route shell, lazy component and shared header in a DOM.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setTimeout as wait } from "node:timers/promises";
import { JSDOM } from "jsdom";

const build = new URL("../dist/profile/browser/", import.meta.url);
const base = "/tiny-harnesses-playground/";
const dom = new JSDOM(readFileSync(new URL("rag-agents/index.html", build), "utf8"), {
  url: "https://gopalcb.github.io" + base,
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
const documents = [
  { id: "fixture", name: "handbook.md", chunks: 3, size: 1234, chunking: "semantic" },
];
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
  if (path === "/api/visits") return new Response(null, { status: 204 });
  requests.push(path);
  if (path === base + "content/workspace.json") return new Response(readFileSync(new URL("content/workspace.json", build)));
  assert.equal(new URL(url, location.href).origin, "https://api.gopalcbala.me");
  if (path === "/api/rag/session") return Response.json({ sessionId: "c".repeat(64) });
  if (path === "/api/rag/model/status") return Response.json({ status: modelStatus, model: "Qwen3.5-9B-4bit" });
  assert.equal(options.headers.get("X-RAG-Session"), "c".repeat(64));
  if (path === "/api/rag/chat") {
    chatRequests.push(JSON.parse(options.body));
    const { question } = JSON.parse(options.body);
    const tokens = question === "Markdown" ? [markdown.slice(0, 21), markdown.slice(21)] : ["Answer to " + question];
    const frames = tokens.map(token => `data: ${JSON.stringify({ token })}\n\n`).join("");
    if (question === "Embed without a receipt") {
      documents.unshift({ id: "recovered", name: "recovered.md", chunks: 1, size: 42, chunking: "semantic" });
    }
    if (question === "Generate a sample") {
      const doc = { id: "sample", name: "sample.md", chunks: 1, size: 120, chunking: "fixed" };
      documents.unshift(doc);
      const tools = [
        { name: "shell", call: 1, state: "running" },
        { name: "shell", call: 1, state: "completed", written: "sample.md", command: "echo text > sample.md" },
        { name: "shell", call: 2, state: "running" },
        { name: "shell", call: 2, state: "completed", output: '[OK] <img src=x>text {"ok":true}', command: "cat sample.md" },
        { name: "shell", call: 3, state: "running" },
        { name: "shell", call: 3, state: "completed", document: doc, command: "rag embed sample.md", durationMs: 56 },
      ];
      const events = tools.map(tool => "data: " + JSON.stringify({ tool }) + "\n\n").join("");
      return new Response(events + frames + "data: [DONE]\n\n", {
        headers: { "Content-Type": "text/event-stream" },
      });
    }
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
  if (path === "/api/rag/documents") return Response.json({ documents });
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
  let composer = document.querySelector("textarea");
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
  assert.equal(document.querySelector('[aria-label="Refresh documents"]').disabled, true);
  const actionButtons = () => [...document.querySelectorAll(".actions button")];
  assert.deepEqual(actionButtons().map(b => b.textContent.trim()), ["Clear chat", "Stop"]);
  assert.equal(actionButtons()[0].disabled, true);
  assert.match(tool.textContent, /rag_retrieval/);
  tool.querySelector("summary").click();
  assert.equal(tool.open, true);
  await wait(20);
  Object.defineProperty(transcript, "scrollHeight", { configurable: true, value: 800 });
  transcript.scrollTop = 123;
  await wait(1050);
  assert.equal(transcript.scrollTop, 123);
  finishSearch();
  for (let attempt = 0; attempt < 50 && !transcript.querySelector(".answer table"); attempt++) await wait(20);
  assert.equal(tool.dataset.state, "completed");
  assert.equal(transcript.scrollTop, 123);
  delete transcript.scrollHeight;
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
  composer = document.querySelector("textarea");
  submit("Generate a sample");
  for (let attempt = 0; attempt < 50 && document.querySelectorAll(".library li strong").length < 2; attempt++) await wait(20);
  assert.deepEqual([...document.querySelectorAll(".library li strong")].map(el => el.textContent.trim()), ["sample.md", "handbook.md"]);
  const actions = document.querySelectorAll("article:last-child .tool-call");
  assert.equal(actions.length, 3);
  const workflow = document.querySelector("article:last-child .workflows");
  assert.equal(workflow.open, true);
  assert.match(workflow.querySelector("summary").textContent, /3 tool calls/);
  assert.match(actions[0].textContent, /Saved draft sample.md/);
  assert.match(actions[0].textContent, /echo text > sample.md/);
  assert.match(actions[1].textContent, /<img src=x>text/);
  assert.match(actions[1].textContent, /\n  "ok": true\n/);
  assert.equal(actions[1].querySelector("img"), null);
  assert.equal(actions[1].querySelector("pre").tabIndex, 0);
  assert.match(actions[2].textContent, /Embedded.*56 ms/);
  assert.match(actions[2].textContent, /rag embed sample.md/);
  assert.match(actions[2].textContent, /sample.md · 120 B · 1 chunk · Fixed-size/);
  submit("Embed without a receipt");
  for (let attempt = 0; attempt < 50 && document.querySelectorAll(".library li strong").length < 3; attempt++) await wait(20);
  assert.equal(document.querySelector(".library li strong")?.textContent, "recovered.md");
  documents.shift();
  document.querySelector('[aria-label="Refresh documents"]').click();
  for (let attempt = 0; attempt < 50 && document.querySelector(".library li strong")?.textContent !== "sample.md"; attempt++) await wait(20);
  assert.equal(document.querySelector(".library li strong")?.textContent, "sample.md");
  assert.equal(requests.filter(path => path === "/api/rag/session").length, 1);
  actionButtons()[0].click();
  for (let attempt = 0; attempt < 50 && document.querySelector(".transcript article"); attempt++) await wait(20);
  assert.equal(document.querySelector(".transcript article"), null);
  assert.equal(document.querySelector(".library li strong")?.textContent, "sample.md");
  assert.deepEqual(actionButtons().map(b => b.textContent.trim()), ["Send"]);
  console.log("RAG route, session across menus, inventory, agent uploads, model recovery, chat and Markdown passed.");
} finally {
  window.close();
}
