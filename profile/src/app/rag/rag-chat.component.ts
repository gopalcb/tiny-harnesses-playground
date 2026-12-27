import { Component, ElementRef, type WritableSignal, afterRenderEffect, computed, signal, viewChild } from "@angular/core";
import { WoButtonComponent } from "../../theme/controls";
import { IconComponent } from "../components/icon/icon.component";
import { RagAnswerPipe } from "./rag-answer.pipe";
import {
  RagDocument, Source, ToolCall, deleteDocument, embedDocument, errorMessage, getModelStatus, listDocuments, streamAnswer,
} from "../../../../rag-agents/ui/rag-client";

const modelLabels = {
  checking: "Checking model…",
  running: "Model running",
  connected: "Model connected",
  offline: "Model server offline",
  unavailable: "Model unavailable",
  unknown: "Model status unknown",
};

interface Turn {
  question: string;
  answer: string;
  sources: Source[];
  tools: ToolCall[];
  elapsedMs: WritableSignal<number>;
  status: string;
  error?: string;
  stopped?: boolean;
}

// Keep the transcript while the user visits another menu in this page.
const pageTurns = signal<Turn[]>([]);

function formatOutput(output: string): string {
  // A status prefix such as [OK] can precede a JSON report.
  for (const start of [output.search(/[\[{]/), output.indexOf("{")]) {
    if (start < 0) continue;
    try {
      const formatted = JSON.stringify(JSON.parse(output.slice(start)), null, 2);
      const prefix = output.slice(0, start).trimEnd();
      return prefix ? prefix + "\n" + formatted : formatted;
    } catch { /* Plain command output may also include braces. */ }
  }
  return output;
}

@Component({
  imports: [IconComponent, WoButtonComponent, RagAnswerPipe],
  templateUrl: "../../../../rag-agents/ui/rag-chat.component.html",
  styleUrl: "../../../../rag-agents/ui/rag-chat.component.css",
})
export class RagChatComponent {
  readonly documents = signal<RagDocument[]>([]);
  readonly file = signal<File | null>(null);
  readonly replacing = computed(() => this.documents().some(d => d.name === this.file()?.name.normalize("NFKC").trim()));
  readonly dragging = signal(false);
  readonly operation = signal<"loading" | "embedding" | "deleting" | null>(null);
  readonly offline = signal("");
  readonly modelStatus = signal<{ status: keyof typeof modelLabels; model?: string }>({ status: "checking" });
  readonly modelLabel = computed(() => {
    const { status, model } = this.modelStatus();
    return modelLabels[status] + (model ? ` (${model})` : "");
  });
  readonly notice = signal("");
  readonly problem = signal("");

  readonly turns = pageTurns;
  readonly draft = signal("");
  readonly stream = signal<AbortController | null>(null);
  readonly busy = computed(() => !!this.operation() || !!this.stream());
  readonly ready = computed(() => !!this.documents().length && !this.offline());
  readonly transcript = viewChild.required<ElementRef<HTMLElement>>("transcript");
  readonly composer = viewChild.required<ElementRef<HTMLTextAreaElement>>("composer");
  private readonly lifetime = new AbortController();
  private modelTimer?: number;
  private documentVersion = 0;
  private checkingModel = false;
  private followAnswer = true;

  constructor() {
    afterRenderEffect(() => {
      this.turns();
      const log = this.transcript().nativeElement;
      if (this.followAnswer) log.scrollTop = log.scrollHeight;
    });
  }

  ngOnInit() {
    void this.load();
    void this.checkModel();
    this.modelTimer = window.setInterval(() => void this.checkModel(), 15_000);
    document.addEventListener("visibilitychange", this.checkModel);
  }

  ngOnDestroy() {
    window.clearInterval(this.modelTimer);
    document.removeEventListener("visibilitychange", this.checkModel);
    this.lifetime.abort();
    this.stream()?.abort();
  }

  private readonly checkModel = async () => {
    if (this.checkingModel || document.hidden || this.lifetime.signal.aborted) return;
    this.checkingModel = true;
    try {
      this.modelStatus.set(await getModelStatus(this.lifetime.signal));
    } catch {
      this.modelStatus.set({ status: "unknown" });
    } finally {
      this.checkingModel = false;
    }
  };

  async load(background = false) {
    if (this.busy()) return;
    const version = ++this.documentVersion;
    if (!background) {
      this.operation.set("loading");
      this.offline.set("");
      this.problem.set("");
    }
    try {
      const docs = await listDocuments(this.lifetime.signal);
      if (version === this.documentVersion) this.documents.set(docs);
    } catch (error) {
      if (version !== this.documentVersion || this.lifetime.signal.aborted) return;
      if (background) this.problem.set("Couldn’t update the document list. Refresh documents to try again.");
      else this.offline.set(errorMessage(error));
    } finally {
      if (!background) this.operation.set(null);
    }
  }

  size(bytes: number) {
    if (bytes < 1024) return bytes + " B";
    return bytes < 1048576 ? (bytes / 1024).toFixed(1) + " KiB" : (bytes / 1048576).toFixed(1) + " MiB";
  }

  duration(ms: number) {
    return ms < 1000 ? ms + " ms" : (ms / 1000).toFixed(1) + " s";
  }

  drop(event: DragEvent) {
    event.preventDefault();
    this.dragging.set(false);
    this.select(event.dataTransfer?.files ?? null);
  }

  select(files: FileList | null) {
    if (this.busy() || !files?.length) return;
    this.notice.set("");
    this.problem.set("");
    this.file.set(null);
    const file = files[0];
    if (files.length > 1) this.problem.set("Choose one file at a time.");
    else if (!/\.(txt|md|pdf|docx)$/i.test(file.name)) this.problem.set("Choose a TXT, MD, PDF or DOCX file.");
    else if (!file.size || file.size > 10 * 1024 * 1024) this.problem.set("Choose a non-empty file up to 10 MiB.");
    else this.file.set(file);
  }

  async upload() {
    const file = this.file();
    if (!file || this.busy() || this.offline()) return;
    this.operation.set("embedding");
    this.problem.set("");
    this.notice.set("");
    try {
      const doc = await embedDocument(file, this.lifetime.signal);
      this.showDocument(doc);
      this.file.set(null);
    } catch (error) {
      this.problem.set(errorMessage(error));
    } finally {
      this.operation.set(null);
    }
  }

  private showDocument(doc: RagDocument) {
    ++this.documentVersion;
    this.problem.set("");
    this.documents.update(docs => [doc, ...docs.filter(d => d.id !== doc.id)]);
    this.notice.set(doc.name + " is ready for chat.");
  }

  async remove(doc: RagDocument) {
    if (this.busy() || !confirm('Delete “' + doc.name + '” from ChromaDB? Existing answers will stay in this chat.')) return;
    this.operation.set("deleting");
    this.problem.set("");
    this.notice.set("");
    try {
      await deleteDocument(doc.id, this.lifetime.signal);
      ++this.documentVersion;
      this.documents.update(docs => docs.filter(d => d.id !== doc.id));
      this.notice.set(doc.name + " was deleted.");
    } catch (error) {
      this.problem.set(errorMessage(error));
    } finally {
      this.operation.set(null);
    }
  }

  onScroll(log: HTMLElement) {
    this.followAnswer = log.scrollHeight - log.scrollTop - log.clientHeight < 48;
  }

  onToolToggle(open: boolean) {
    if (open) this.followAnswer = false;
    else this.onScroll(this.transcript().nativeElement);
  }

  onKey(event: KeyboardEvent) {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!event.repeat) void this.send();
    }
  }

  async send(retry?: string) {
    const question = retry ?? this.draft().trim();
    if (!question || this.busy() || this.offline()) return;
    const previous = retry ? this.turns().slice(0, -1) : this.turns();
    // A clarification can refer to an unanswered question. Only send the
    // questions, never prior model output.
    const history = previous.filter(t => !t.error && !t.stopped).map(t => t.question);
    const stream = new AbortController();
    this.stream.set(stream);
    if (!retry) this.draft.set("");
    this.followAnswer = true;
    this.composer().nativeElement.focus({ preventScroll: true });
    const start = performance.now();
    const elapsed = () => Math.round(performance.now() - start);
    const turn: Turn = { question, answer: "", sources: [], tools: [], elapsedMs: signal(0), status: "Checking your question…" };
    const render = () => this.turns.set([...previous, { ...turn }]);
    // Ticking the workflow clock must not retrigger transcript scrolling.
    const timer = window.setInterval(() => turn.elapsedMs.set(elapsed()), 1000);
    render();
    try {
      await streamAnswer(question, history, stream.signal, update => {
        if ("token" in update) turn.answer += update.token;
        else if ("status" in update) turn.status = update.status;
        else if ("tool" in update) {
          // Some models introduce a search before emitting the tool call.
          const tool = update.tool;
          turn.elapsedMs.set(elapsed());
          if (tool.name === "shell" && tool.output && !tool.truncated) tool.output = formatOutput(tool.output);
          if (tool.state === "running") turn.answer = "";
          if (tool.name === "shell" && tool.state === "completed" && tool.document) {
            this.showDocument(tool.document);
          }
          const index = turn.tools.findIndex(t => t.call === tool.call && t.name === tool.name && t.state === "running");
          const elapsedMs = tool.elapsedMs ?? turn.tools[index]?.elapsedMs ?? elapsed();
          if (index >= 0) turn.tools[index] = { ...tool, elapsedMs };
          else turn.tools.push({ ...tool, elapsedMs });
        }
        else turn.sources = update.sources;
        render();
      });
    } catch (error) {
      if (stream.signal.aborted) turn.stopped = true;
      else {
        turn.error = errorMessage(error);
        void this.checkModel();
      }
    } finally {
      window.clearInterval(timer);
      turn.elapsedMs.set(elapsed());
      for (const tool of turn.tools) {
        if (tool.state === "running") tool.state = turn.stopped ? "stopped" : "failed";
      }
      turn.status = "";
      render();
      this.stream.set(null);
      // A write can commit even if the stream drops before its receipt arrives.
      // Reconcile with the current page session without clearing visible files.
      if (!this.lifetime.signal.aborted) void this.load(true);
    }
  }
}
