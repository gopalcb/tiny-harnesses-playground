export interface RagDocument {
  id: string;
  name: string;
  size: number;
  chunks: number;
  chunking: "semantic" | "fixed";
}

export interface Source {
  id: string;
  name: string;
  chunk: number;
  excerpt: string;
}

interface ToolStatus {
  state: "running" | "completed" | "failed" | "stopped";
  durationMs?: number;
  elapsedMs?: number;
  call?: number;
  error?: string;
}

export type ToolCall = ToolStatus & ({
  name: "shell";
  command?: string;
  commandTruncated?: boolean;
  output?: string;
  truncated?: boolean;
  written?: string;
  removed?: string;
  document?: RagDocument;
} | {
  name: "document_inventory";
  operation?: "list" | "details" | "count";
  count?: number;
  files?: string[];
} | {
  name: "rag_retrieval";
  queries: string[];
  topK: number;
  topN: number;
  results?: Omit<Source, "excerpt">[];
});

export type Update = { status: string } | { token: string } | { sources: Source[] } | { tool: ToolCall };

const apiOrigin = globalThis.location?.origin === "https://gopalcb.github.io" ? "https://api.gopalcbala.me" : "";
const transport: RequestInit = { mode: apiOrigin ? "cors" : "same-origin", credentials: "omit" };
const documentsUrl = "/api/rag/documents";
const offline = "Can’t reach the RAG service. Check that it’s running and try again.";

export function errorMessage(error: unknown): string {
  if (error instanceof Error && error.name === "TimeoutError") return "The request timed out. Try again.";
  if (error instanceof TypeError || error instanceof SyntaxError) return offline;
  return error instanceof Error ? error.message : offline;
}

// The module survives Angular route changes. A new page load gets a new token.
// Avoid local/session storage and shared cookies so tabs stay independent.
let pageSession: Promise<string> | undefined;

async function startSession(): Promise<string> {
  const response = await fetch(apiOrigin + "/api/rag/session", {
    method: "POST", ...transport, cache: "no-store", signal: AbortSignal.timeout(15_000),
  });
  if (!response.ok || !response.headers.get("Content-Type")?.includes("application/json")) throw new Error(offline);
  const { sessionId } = await response.json();
  if (typeof sessionId !== "string" || !/^[a-f0-9]{64}$/.test(sessionId)) throw new Error(offline);
  return sessionId;
}

async function request(url: string, options: RequestInit, type = "application/json") {
  const headers = new Headers(options.headers);
  if (url !== "/api/rag/model/status") {
    pageSession ??= startSession().catch(error => {
      pageSession = undefined;
      throw error;
    });
    headers.set("X-RAG-Session", await pageSession);
  }
  const response = await fetch(apiOrigin + url, { ...options, headers, ...transport });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : offline);
  }
  // A static host may return the site's HTML shell with a successful status.
  if (response.status !== 204 && !response.headers.get("Content-Type")?.includes(type)) throw new Error(offline);
  return response;
}

export async function getModelStatus(signal: AbortSignal): Promise<{
  status: "running" | "connected" | "offline" | "unavailable"; model: string;
}> {
  const response = await request("/api/rag/model/status", {
    cache: "no-store", signal: AbortSignal.any([signal, AbortSignal.timeout(5_000)]),
  });
  const { status, model }: { status: unknown; model?: unknown } = await response.json();
  if (status === "running" || status === "connected" || status === "offline" || status === "unavailable") {
    const available = status === "running" || status === "connected";
    return { status, model: available && typeof model === "string" ? model.trim() : "" };
  }
  throw new Error("Unknown model status.");
}

export async function listDocuments(signal: AbortSignal): Promise<RagDocument[]> {
  const response = await request(documentsUrl, { cache: "no-store", signal: AbortSignal.any([signal, AbortSignal.timeout(30_000)]) });
  const { documents } = await response.json();
  if (!Array.isArray(documents)) throw new Error(offline);
  return documents;
}

export async function embedDocument(file: File, signal: AbortSignal): Promise<RagDocument> {
  const body = new FormData();
  body.set("file", file);
  const response = await request(documentsUrl, {
    method: "POST", body, signal: AbortSignal.any([signal, AbortSignal.timeout(600_000)]),
  });
  const { document } = await response.json();
  if (!document?.id) throw new Error(offline);
  return document;
}

export async function deleteDocument(id: string, signal: AbortSignal) {
  await request(documentsUrl + "/" + encodeURIComponent(id), {
    method: "DELETE", signal: AbortSignal.any([signal, AbortSignal.timeout(30_000)]),
  });
}

const MODEL_IDLE_MS = 300_000;

// The POST endpoint sends SSE. HTTP chunks can split UTF-8 characters or
// contain several events. Keep unfinished records until the next read.
export async function streamAnswer(
  question: string, history: string[], signal: AbortSignal, onUpdate: (update: Update) => void,
) {
  const idle = new AbortController();
  const timeout = () => idle.abort(new DOMException("Request timed out", "TimeoutError"));
  let timer = setTimeout(timeout, MODEL_IDLE_MS);
  let reader: ReadableStreamDefaultReader<string> | undefined;
  try {
    const response = await request("/api/rag/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ question, history: history.slice(-4) }),
      signal: AbortSignal.any([signal, idle.signal]),
    }, "text/event-stream");
    if (!response.body) throw new Error(offline);
    reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let pending = "";
    let hasAnswer = false;
    while (true) {
      const { done, value } = await reader.read();
      if (done) throw new Error("The connection closed before the answer was complete.");
      const records = (pending + value).split(/\r?\n\r?\n/);
      pending = records.pop()!;
      for (const record of records) {
        const data = record.split(/\r?\n/).filter(line => line.startsWith("data:"))
          .map(line => line.slice(5).trimStart()).join("\n");
        if (!data) continue;
        // Transport keepalives must not extend the model's idle limit.
        clearTimeout(timer);
        timer = setTimeout(timeout, MODEL_IDLE_MS);
        if (data === "[DONE]") {
          if (!hasAnswer) throw new Error("The agent returned an empty answer.");
          return;
        }
        const event = JSON.parse(data);
        if (typeof event.error === "string") throw new Error(event.error);
        if (typeof event.token === "string") {
          hasAnswer ||= !!event.token.trim();
          onUpdate({ token: event.token });
        } else if (typeof event.status === "string") onUpdate({ status: event.status });
        else if (event.tool && ["running", "completed", "failed"].includes(event.tool.state)) {
          const tool = event.tool;
          const inventory = tool.name === "document_inventory" &&
            (tool.state !== "completed" || (Array.isArray(tool.files) && tool.count === tool.files.length));
          const retrieval = tool.name === "rag_retrieval" && Array.isArray(tool.queries) &&
            (tool.state !== "completed" || Array.isArray(tool.results));
          const shell = tool.name === "shell" &&
            (tool.document === undefined || (typeof tool.document?.id === "string" &&
              typeof tool.document.name === "string" && Number.isInteger(tool.document.size) &&
              Number.isInteger(tool.document.chunks) && ["semantic", "fixed"].includes(tool.document.chunking)));
          if (inventory || retrieval || shell) {
            if (tool.state === "running") hasAnswer = false;
            onUpdate({ tool });
          }
        }
        else if (Array.isArray(event.sources)) onUpdate({ sources: event.sources });
      }
    }
  } finally {
    clearTimeout(timer);
    await reader?.cancel().catch(() => {});
  }
}
