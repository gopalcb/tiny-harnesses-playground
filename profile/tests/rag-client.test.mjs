import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

// Also support Angular's Node 20 runtime, which cannot import TS directly.
const file = new URL("../../rag-agents/ui/rag-client.ts", import.meta.url);
const js = ts.transpileModule(readFileSync(file, "utf8"), {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const moduleUrl = "data:text/javascript;base64," + Buffer.from(js).toString("base64");
const { streamAnswer, listDocuments, embedDocument, deleteDocument, getModelStatus } =
  await import(moduleUrl);

const sse = body => new Response(body, { headers: { "Content-Type": "text/event-stream; charset=utf-8" } });
const signal = new AbortController().signal;

test("one server session per page, shared on menu changes and isolated after reload", async t => {
  let issued = 0;
  const seen = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    if (url === "/api/rag/session") {
      assert.equal(options.method, "POST");
      return Response.json({ sessionId: String(++issued).repeat(64) });
    }
    seen.push(options.headers.get("X-RAG-Session"));
    return Response.json({ documents: [] });
  });
  await Promise.all([listDocuments(signal), listDocuments(signal)]);
  const revisit = await import(moduleUrl);
  await revisit.listDocuments(signal);
  const reload = await import(moduleUrl + "#reload");
  await reload.listDocuments(signal);
  assert.equal(issued, 2);
  assert.deepEqual(seen, ["1", "1", "1", "2"].map(ch => ch.repeat(64)));
});

test("model checks bypass caches and reject invalid service responses", async t => {
  const responses = [
    Response.json({ status: "running", model: "Qwen3.5-9B-4bit" }),
    Response.json({ status: "running" }),
    Response.json({ status: "connected", model: " qwen3:8b " }),
    Response.json({ status: "connected" }),
    Response.json({ status: "offline", model: "stale" }),
    Response.json({ status: "unexpected" }),
    new Response("<html></html>"),
  ];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/rag/model/status");
    assert.equal(options.mode, "same-origin");
    assert.equal(options.cache, "no-store");
    return responses.shift();
  });
  assert.deepEqual(await getModelStatus(signal), { status: "running", model: "Qwen3.5-9B-4bit" });
  assert.deepEqual(await getModelStatus(signal), { status: "running", model: "" });
  assert.deepEqual(await getModelStatus(signal), { status: "connected", model: "qwen3:8b" });
  assert.deepEqual(await getModelStatus(signal), { status: "connected", model: "" });
  assert.deepEqual(await getModelStatus(signal), { status: "offline", model: "" });
  await assert.rejects(getModelStatus(signal), /Unknown model status/);
  await assert.rejects(getModelStatus(signal), /RAG service/);
});

test("streams before EOF, preserves UTF-8 and forwards only four history questions", async t => {
  let controller;
  const body = new ReadableStream({ start(c) { controller = c; } });
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/rag/chat");
    assert.equal(options.headers.get("X-RAG-Session"), "1".repeat(64));
    assert.equal(options.mode, "same-origin");
    assert.deepEqual(JSON.parse(options.body), { question: "Which city?", history: ["b", "c", "d", "e"] });
    return sse(body);
  });

  const bytes = new TextEncoder().encode(': heartbeat\r\n\r\ndata: {"status":"Working"}\r\n\r\ndata: {"token":"Montréal"}\r\n\r\n');
  for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
  const sources = [{ id: "C1", name: "guide.md", chunk: 1, excerpt: "Montréal" }];
  const events = [];
  await streamAnswer("Which city?", ["a", "b", "c", "d", "e"], signal, event => {
    events.push(event);
    if (event.token === "Montréal") {
      controller.enqueue(new TextEncoder().encode(
        'data: {"token":" 🌎"}\n\ndata: ' + JSON.stringify({ sources }) + '\n\ndata: [DONE]\n\n',
      ));
    }
  });
  assert.deepEqual(events, [{ status: "Working" }, { token: "Montréal" }, { token: " 🌎" }, { sources }]);
});

test("streams retrieval details before errors without displaying unknown tools", async t => {
  const tool = { name: "rag_retrieval", state: "running", queries: [], topK: 25, topN: 5 };
  const failed = { ...tool, state: "failed", durationMs: 37, queries: ["library hours"] };
  const frames = [{ tool: { ...tool, name: "unknown" } }, { tool }, { tool: failed }, { error: "Search failed" }];
  t.mock.method(globalThis, "fetch", async () => sse(frames.map(event =>
    "data: " + JSON.stringify(event) + "\n\n").join("")));
  const updates = [];
  await assert.rejects(streamAnswer("Hours?", [], signal, update => updates.push(update)), /Search failed/);
  assert.deepEqual(updates, [{ tool }, { tool: failed }]);
});

test("errors and interrupted streams cannot silently complete a turn", async t => {
  const responses = [
    sse('data: {"token":"partial"}\n\n'),
    sse('data: {"error":"Cannot query index"}\n\ndata: [DONE]\n\n'),
    sse('data: [DONE]\n\n'),
    Response.json({ detail: "No documents" }, { status: 409 }),
  ];
  t.mock.method(globalThis, "fetch", async () => responses.shift());
  for (const reason of [/connection closed/, /Cannot query index/, /empty answer/, /No documents/]) {
    await assert.rejects(streamAnswer("test", [], signal, () => {}), reason);
  }
});

test("Stop aborts the request and releases the response", async t => {
  const stop = new AbortController();
  t.mock.method(globalThis, "fetch", async (_, options) => sse(new ReadableStream({
    start(controller) {
      options.signal.addEventListener("abort", () => controller.error(options.signal.reason));
      controller.enqueue(new TextEncoder().encode('data: {"token":"partial"}\n\n'));
    },
  })));
  await assert.rejects(streamAnswer("test", [], stop.signal, () => stop.abort()), { name: "AbortError" });
});

test("manages files on the same origin and reports static hosting fallback", async t => {
  const doc = { id: "demo", name: "guide.md", size: 2, chunks: 1 };
  const responses = [
    new Response("<!doctype html>"), Response.json({ documents: [] }),
    Response.json({ document: doc }), new Response(null, { status: 204 }),
  ];
  const fetch = t.mock.method(globalThis, "fetch", async () => responses.shift());
  await assert.rejects(listDocuments(signal), /RAG service/);
  assert.deepEqual(await listDocuments(signal), []);
  assert.deepEqual(await embedDocument(new File(["Hi"], doc.name), signal), doc);
  await deleteDocument(doc.id, signal);
  const [, , upload, remove] = fetch.mock.calls;
  assert.equal(upload.arguments[0], "/api/rag/documents");
  assert.equal(upload.arguments[1].method, "POST");
  assert.equal(upload.arguments[1].headers.get("X-RAG-Session"), "1".repeat(64));
  assert.equal(remove.arguments[1].headers.get("X-RAG-Session"), "1".repeat(64));
  assert.equal(upload.arguments[1].body.get("file").name, doc.name);
  assert.equal(remove.arguments[0], "/api/rag/documents/demo");
  assert.equal(remove.arguments[1].method, "DELETE");
});

test("Pages uses the public endpoints without cookies", async t => {
  globalThis.location = new URL("https://gopalcb.github.io/tiny-harnesses-playground/rag-agents/");
  t.after(() => { delete globalThis.location; });
  const { api } = await import("../../canvas-agent/ui/api.js");
  assert.equal(api("chat"), "https://api.gopalcbala.me/api/chat");
  const rag = await import(moduleUrl + "#pages");
  const seen = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    seen.push(url);
    assert.equal(options.mode, "cors");
    assert.equal(options.credentials, "omit");
    if (url.endsWith("/session")) return Response.json({ sessionId: "a".repeat(64) });
    assert.equal(options.headers.get("X-RAG-Session"), "a".repeat(64));
    return Response.json({ documents: [] });
  });
  await rag.listDocuments(signal);
  assert.deepEqual(seen, [
    "https://api.gopalcbala.me/api/rag/session",
    "https://api.gopalcbala.me/api/rag/documents",
  ]);
});

test("RAG ignores transport keepalives when measuring five minutes of model inactivity", async t => {
  const setTimer = t.mock.method(globalThis, "setTimeout");
  t.mock.method(globalThis, "fetch", async () => sse(new ReadableStream({
    start(controller) {
      for (const record of [": keepalive", 'data: {"token":"hi"}', ": keepalive", "data: [DONE]"]) {
        controller.enqueue(new TextEncoder().encode(record + "\n\n"));
      }
      controller.close();
    },
  })));
  await streamAnswer("hi", [], signal, () => {});
  // Initial wait, one token, then DONE. Neither keepalive extends the timeout.
  const delays = setTimer.mock.calls.map(call => call.arguments[1]).filter(ms => ms >= 100_000);
  assert.deepEqual(delays, [300_000, 300_000, 300_000]);
});
