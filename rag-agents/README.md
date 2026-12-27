# RAG Agent Chat

Open **rag-agent-chat** in the profile header. You can chat and ask general questions without uploading anything. The model decides whether each message needs document search. Choose or drop one PDF, DOCX, TXT or Markdown file on the left, then select **Upload & embed**. When the file appears in **Embedded documents**, ask a question on the right. Enter sends, Shift+Enter adds a line, and **Stop** cancels a response. Expand **Sources** to compare citations with the text the model received.

**Reloading the page starts a fresh session.** Switching menus and coming back keeps the files and conversation. Each new tab has an independent session. Ask “How many documents did I upload?” or “List my files” to check the current inventory. A replacement with the same filename counts once.

The two panels have equal width above 780px and stack on smaller screens. The shared Angular shell provides the header, typography, colors, icons and buttons. The UI and Python service share one origin. GitHub Pages serves the UI and sends RAG requests to `https://api.gopalcbala.me`. Deploy frontend changes with the Pages workflow and restart the Python service for backend changes. Both are needed for full tool details.

## Project actions in chat

Try “Generate and embed two sample Markdown travel guides, then list my files” or “Use the shell to create a shuttle timetable in times.txt, upload it, then find the last departure.” The router loads [PROJECT_MAP.md](../PROJECT_MAP.md) from the repository root at startup. It describes the project and the commands the agent should call. Restart the API after changing the map or its instructions.

The agent can use one `shell` call to generate a sample and upload it to the current browser session.

```sh
printf '%s\n' '# Travel policy' 'Receipts are due within seven days.' > travel.md && rag embed travel.md
```

- `rag embed FILE` is a built-in command in the agent’s project shell. It passes file bytes to the same running `Index.add` as **Upload & embed**. This keeps the selected chunking mode, validation, quotas, inventory and session scope. The receipt immediately updates **Embedded documents**. Existing files with different content are protected from automatic replacement.
- Paths start at `gopalcb.github.io-local/`. The agent can inspect source and documentation across the checkout and embed TXT, Markdown, PDF or DOCX files. The shell excludes private runtime directories, hidden files, symlinks, installed dependencies, build output and private prompt files. Keep credentials out of project source. Every chat user can ask about visible files and the configured provider receives command results.
- [project.py](backend/project.py) validates commands and runs supported text utilities through `/bin/sh` with fixed shell syntax and a minimal environment. Listing, draft operations and embedding are built in. Output to the model is limited to 6,000 characters. Use `sed -n 'START,ENDp' FILE` to read a range.
- Edits live in the session’s `drafts.sqlite3` and can shadow project files. Removing a draft restores the original view. The limit is 32 drafts, 1 MB each and 4 MB total. Removing a draft and deleting an indexed document are separate operations.


## Run locally

Requirements are macOS or Linux with Unix domain sockets and a POSIX shell, Node 22 with npm, [uv](https://docs.astral.sh/uv/), Python 3.13 and an OpenAI-compatible Chat Completions server with streamed function calling. The launcher uses uv's managed Python if needed. The API can index documents while the chat model is offline.

1. Start your existing MLX chat server at `http://127.0.0.1:7001`. The default model alias is `default_model`. For a separate MLX installation with local weights, an example is `mlx_lm.server --model /path/to/local/model --host 127.0.0.1 --port 7001`. An alternative provider can be configured with the variables below.
2. From the repository root run `./rag-agents/start.command`. It installs missing frontend dependencies, builds the profile, syncs the locked Python environment and serves the build and API on loopback.
3. Visit [RAG Agent Chat](http://127.0.0.1:8010/rag-agents/). Leave the terminal running. Control-C stops this service. It does not manage the model server.

The first embedding and the first search can download two sets of model weights from Hugging Face into the normal model cache. Use `HF_HUB_OFFLINE=1` to require cached weights. For a quick test **without downloading neural weights**, run `RAG_LIGHTWEIGHT=1 ./rag-agents/start.command`. This uses hashed term vectors in Chroma and lexical reranking. It still needs a chat model to answer. The two index modes use separate collections, so switching modes requires re-embedding the files.

### Configuration

Set environment variables before starting the Python process. Keep provider credentials in the backend environment. The app does not read the reference project's credentials or write to its volume.

| Variable | Default | Purpose |
| --- | --- | --- |
| `RAG_LLM_URL` | `http://127.0.0.1:7001/v1` | Model server URL. A bare origin gets `/v1` automatically. Remote endpoints must use HTTPS. Explicit URLs omit the MLX-specific template setting. |
| `LOCAL_LLM_MANAGER_CHAT_PORT` | `7001` | Overrides the MLX port when no explicit URL is set. The default MLX path requests `enable_thinking=false`. |
| `RAG_LLM_MODEL` | `default_model` | Chat model ID for tool selection and answers. Use an instruction model with streamed tool calls, `max_tokens` and a sufficient context window. |
| `RAG_LLM_KEY` | `local` | Bearer token if the provider requires one. The fallback is a placeholder for unauthenticated loopback servers. |
| `RAG_TOP_K` | 25 | Number of fused child candidates, maximum 100. |
| `RAG_TOP_N` | 5 | Maximum distinct context passages. Must be 1–8 and no larger than K. |
| `RAG_DATA_DIR` | `rag-agents/data` | Private root for Chroma, session metadata, tool workspaces and application logs. Use one API process per directory. |
| `RAG_DB_PATH` | unset | Legacy explicit Chroma directory. When set, this overrides the Chroma location and also supplies the runtime root unless `RAG_DATA_DIR` is set. |
| `RAG_CHUNKING` | `semantic` | Choose `semantic` or `fixed` for new uploads. Lightweight mode uses `fixed` and cannot run semantic chunking. |
| `RAG_LIGHTWEIGHT` | unset | Set to `1` to use the lexical test mode. |
| `RAG_HOSTS` | `localhost,127.0.0.1` | Comma-separated accepted HTTP hostnames without ports. |

For a custom provider, set `RAG_LLM_URL` and `RAG_LLM_MODEL`, plus the key if needed. The configured provider receives the question and limited history for tool selection. Inventory results supply the count and, when requested, filenames or file metadata. When the tool returns passages, the provider receives the question, history and selected passages for answering. Remote requests may incur charges. Only send content the provider is authorized to process.

### Development

Run from the repository root. The development launcher starts the Python API and waits for the health endpoint to respond before starting Angular.

```sh
cd profile
npm ci
npm start
```

Open [the development page](http://127.0.0.1:4200/rag-agents). Angular forwards `/api/rag/**` through `profile/proxy.conf.json`. If a RAG API already responds on port 8010, the launcher reuses it. Control-C stops only the processes it started. A chat model server is still required for answers.

For Angular alone use `npm run start:ui`. To run just the API from `rag-agents/`, use `uv run --locked --python 3.13 python -m uvicorn backend.app:app --host 127.0.0.1 --port 8010 --no-access-log`. If Vite reports `ECONNREFUSED`, start the API or restart with `npm start`, then click **Retry** in the document panel.

## Semantic chunking

New uploads use the same MiniLM instance for deciding where to split and embedding the resulting passages. There is no extra model download for chunking. Each file in **Embedded documents** shows the strategy used to index it.

1. The service screens the extracted text in overlapping windows and checks each parent before sending content to the encoder. Markdown headings starting with `#` and DOCX Heading 1–6 styles start new sections. Blank lines, DOCX paragraphs and PDF page breaks provide paragraph boundaries.
2. [The splitter](backend/semantic.py) groups text into parents up to 400 words and 6,000 characters. It favors paragraph and sentence endings. Each child retains its parent for context and citations.
3. Inside a parent, MiniLM embeds each sentence with up to one neighbor on each side. The splitter compares neighboring normalized vectors using cosine distance. A distance above the parent's 95th percentile suggests a topic change. For two sentences, it compares them directly using a 0.35 distance threshold. Small parents under 100 tokens skip this extra inference.
4. The splitter favors paragraph and topic boundaries that leave at least 50 tokens on both sides. Short sections can stand alone. It caps each child at 220 WordPieces using the encoder's own tokenizer, falling back to sentence or word boundaries for long passages. Text comes from original character offsets so casing and punctuation survive. The semantic children do not overlap.

**Existing indexes** remain searchable. Re-upload a file under the same name to replace older fixed-size chunks with semantic ones. A repeated upload with identical content and strategy skips embedding. Changing the strategy does not automatically rewrite other documents.

**Compare strategies** by running the API with `RAG_CHUNKING=fixed` and re-uploading the same files. Fixed mode uses 400-word parents, 100-word children and 15-word overlaps. Use a separate `RAG_DB_PATH` for a side-by-side evaluation. Restart the Python API after changing environment variables. Compare ingestion time, relevant passages in the top five and source accuracy on the same questions.

## How it works

### Backend modules

| File | Responsibility |
| --- | --- |
| [app.py](backend/app.py) | FastAPI routes, session headers, request limits and startup configuration. |
| [agent.py](backend/agent.py) | Validates every turn and streams the wrapped model’s direct answer or the result of a document search. |
| [agent_wrapper.py](backend/agent_wrapper.py) | Binds inventory, retrieval and project shell tools to the current session. |
| [retrieval_cli.py](backend/retrieval_cli.py) | Starts the retrieval command through the copied shell runner and serves one private index request. |
| [storage.py](backend/storage.py) | Issues session tokens, resolves private directories, refreshes the SQLite inventory and rotates application logs. |
| [document_inventory.py](agent-wrappers/tools/document_inventory.py) | Reads the current session’s active file metadata in read-only SQLite mode. |
| [rag_retrieval.py](agent-wrappers/tools/rag_retrieval.py) | Validates search terms and requests hybrid search and reranking from the running index. |
| [guards.py](backend/guards.py) | Input normalization, prompt injection checks and passage screening. |
| [chat.py](backend/chat.py) | Model health checks and grounded generation requests, streamed text, citation checks and SSE formatting. |
| [system_instructions.md](backend/system_instructions.md) | Routing policy and grounded response rules. Keep the `# Document assistant` and `# Inclusion questions` headings separating the routing, answer and question-specific rules. Restart the API after editing this file. |
| [index.py](backend/index.py) | Shared entry point for document operations, deduplication, quotas and synchronization across reads and writes. |
| [embedding.py](backend/embedding.py) | Chunking strategy and the shared document, sentence and query encoder. |
| [ingestion.py](backend/ingestion.py) and [semantic.py](backend/semantic.py) | Safe text extraction, hierarchical splitting and semantic boundary detection. |
| [chromadb.py](backend/chromadb.py) | Persistent collections, document revisions, workspace filters, upserts and deletion. |
| [retrieval.py](backend/retrieval.py) | BM25 and vector search, rank fusion, cross-encoder reranking and parent passage selection. |

### Request flow

| Stage | Implementation |
| --- | --- |
| Ingest | `backend/ingestion.py` validates the filename, content and limits. TXT and MD use UTF-8, PDFs use pypdf and DOCX uses the main body XML with defusedxml. It preserves paragraph breaks and screens the text before applying the selected chunking strategy. |
| Persist | `backend/embedding.py` embeds leaves using [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2). Chroma persists vectors, leaf and parent text, metadata, content digest and active revision. Uploading unchanged content under the same normalized name and strategy is idempotent. Changing it replaces the document. |
| Validate | `backend/guards.py` checks the question and up to four previous questions from completed turns before model calls. It removes invisible controls, normalizes Unicode and uses [prompt-injection-sanitizer](https://pypi.org/project/prompt-injection-sanitizer/) with additional role, instruction override and disclosure checks. It screens the rewritten query and retrieved text too. |
| Route | Every validated message, including a greeting or a recheck request, goes to the model. Up to four previous questions are included with at most 600 characters each. The model uses them to resolve follow-ups and can ask for clarification. |
| Answer directly | With automatic tool choice, the model can answer conversational, creative and general questions in the same streamed request. The API forwards public answer text and an empty sources list. No upload, index read or CLI call is required. |
| Choose a tool | The model has up to 12 turns with tracing disabled. Explicit create-and-embed requests select the shell for the first call. Subsequent tool choice is automatic. It can inspect project files, prepare drafts and embed documents before searching. It may call `document_inventory` to inspect files, then answer or search their contents. It may call `rag_retrieval` with a standalone query. The server checks the query and searches it alongside the original question. Unsafe, multiline or oversized refinements are dropped. The workspace and retrieval limits always come from server context. |
| Retrieve | Chroma cosine search and BM25 both use only the current workspace and active revisions. Reciprocal rank fusion combines the rankings for each query. The [MS MARCO MiniLM cross-encoder](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2) reranks the top K against the refined query. Up to N distinct screened parents provide grounded context. |
| Generate | The model receives the screened passages, brief history and question as JSON. The server verifies a supporting quote before streaming the Markdown answer, filters unknown citation IDs and includes the cited passages. The answer stage has no tools. Tool selection and retrieval share a five-minute deadline. The final answer has its own five-minute deadline and 1,024-token budget. |
| Display | `ui/rag-client.ts` parses UTF-8 SSE over POST and supports cancellation. The Angular `RagAnswerPipe` renders streamed Markdown with Marked and sanitizes the result using a DOMPurify allowlist before Angular binds the HTML. Links, images and raw HTML are disabled. Questions and excerpts remain plain text. |

### Tool call details

The **Workflows** timeline shows the number of calls and elapsed time. Expand a row to see its inputs, result, duration or error. **shell** shows the command, output and any draft or embedding receipt, including filename, size, chunks and chunking method. Long commands preserve both ends and indicate truncation. Treat visible file contents as public to anyone who can access this demo.

The browser applies each embedding receipt immediately and refreshes the session inventory after chat, including interrupted streams. **Refresh documents** requests the inventory without reloading the page. If an older Pages build lacks that button, navigate to another menu and back in the same tab. Reloading the browser starts a different session.

Expand **document_inventory** to see the active file count and names in this session. An inventory request reads SQLite metadata without embedding a query. Neither the number of chunks nor the retrieval limit changes the file count. A combined question can show both tool calls.

Expand **rag_retrieval** above an answer to inspect the search. The row shows the validated queries, the configured retrieval and reranking limits, and the file and chunk number for each passage returned. The elapsed time includes CLI startup, search and reranking. **Sources** below the answer contains only the passages cited by the answer. A search may return candidates even if none supports an answer.

The row appears when the tool is called. It updates in place on completion or failure. Stopping during a search marks the row as stopped in the browser. Greetings and other turns without a tool have no row. Tool events include selected arguments and bounded shell results. The API masks common credential patterns, omits SDK context and rejected query rewrites, and lists retrieval references separately from cited excerpts.

### Answer scope

The model follows the tool selection rules in [system_instructions.md](backend/system_instructions.md). A greeting such as “Hi” should get a brief reply. “Hi, summarize the candidate’s experience” should trigger a search. Direct replies use the model’s general knowledge and have no document verification. Only a tool call reads the uploaded documents. If a model misses the intended scope, name the file or ask it to check the uploads.

The model starts each supported document response with a private line such as `C1|Pickup is at Bay 714.`. The API verifies that the ID belongs to the retrieved passages and that the quote occurs in that passage after normalizing whitespace, typographic quotes, dashes and final punctuation. A model-added period on a copied phrase can otherwise cause a false rejection. The check still requires a contiguous match within the designated passage. Only the following answer reaches the browser. If the answer omits all inline citations, the API appends the verified source label. Keep this first-line format when changing the instructions. When asked why an item appears in a document, the agent is instructed to distinguish the documented facts from any unstated reason for including them.

When retrieval yields nothing, the model returns `NO_EVIDENCE`, or the quote cannot be verified, the user receives guidance to ask about a specific section or upload a relevant document. No sources accompany that message. The quote check confirms the presence of text. A model can still misinterpret the text or miss relevant passages, so use **Sources** to check important claims.

### Agent wrapper and CLI

The local copy of [openai_wrapper.py](agent-wrappers/openai-agent-wrapper/openai_wrapper.py), its default YAML and JSON files, [agent_configs.py](agent_configs.py) and the three reference tools come from `lib.custom-llm-services`. Keep these files unchanged when modifying RAG behavior. The service requires no sibling checkout. The old `RAG_AGENT_WRAPPERS` override has been removed.

1. For every validated message, [agent.py](backend/agent.py) uses the copied wrapper's `create_agent` and `stream_agent` with [rag.yaml](agent-wrappers/rag.yaml). The [local transport adapter](llm-chats-and-agents/chat_service.py) sends SDK requests to the configured Chat Completions provider without creating desktop threads. The wrapper handles the SDK run, permission callback, rate-limit retries and cancellation.
2. Alongside `shell(command)`, the wrapper permits `document_inventory(operation)` and `rag_retrieval(query)`. A count sends only the total to the model. List and details requests can also send names or metadata. The inventory CLI uses a fixed read-only SQL statement in a server-selected directory. Duplicate calls cannot start another search. The original [shell runner](agent-wrappers/tools/run_shell.py) launches the new retrieval CLI with a fixed command. It never receives user or model text in command arguments. Unrestricted host commands, arbitrary SQL and web crawler remain unavailable to the model. The standalone web crawler still requires its upstream desktop environment and dependencies.
3. The retrieval CLI connects to a one-use Unix socket inside a private temporary directory. It checks the proposed rewrite and requests a search using the accepted query variants. The API validates the request and supplies the browser workspace, K and N. The existing process owns Chroma and the loaded neural models. Only a result count returns through the CLI, so passage text stays out of command output and avoids the runner's 1,000-character limit.
4. The runner enforces a 30-second timeout. A failed command ends the search. If cold starts exceed the timeout, cache the embedding and reranking weights and retry. The server removes the temporary socket on completion, failure or cancellation.
5. After an inventory lookup the model can answer or request a search. Tool execution stops after the first content search. The existing [grounded answer stream](backend/chat.py) sends the selected passages to the model with tools disabled. It checks quotes, citations and the provider's finish reason before completing the browser response.

### Session and storage layout

The browser requests one random 256-bit session token on first opening the chat in a loaded page. The API client shares one in-memory promise across Angular routes and concurrent requests. No token is written to persistent browser storage or shared via cookies. The transcript also lives in page memory. **Clear chat** clears the conversation and keeps the session and files.

The server hashes the session token and accepts only a session it previously issued. That digest scopes Chroma reads, writes, deletions, search and source expansion. The model cannot choose the session, supply SQL or select a database path.

- `data/chroma/` contains Chroma’s SQLite database, index files, chunks and embeddings. Lightweight and neural embeddings use separate collections.
- `data/sessions/<digest>/<mode>/metadata.sqlite3` stores one row per active document with its ID, filename, byte size, chunk count and chunking method. This folder is also the agent workspace. Upload and delete operations update the table. Before an inventory read the service refreshes its bounded snapshot from Chroma to recover from interrupted writes. The CLI reads only that session’s table. Temporary CLI output is removed at the end of each call.
- `data/logs/rag.log` holds application events, timing and error classes. Log rotation keeps up to three backups of 2 MB each. Application logs omit prompts, file contents and tokens. Console output and the external model server have separate logging settings.

Reloading removes access through that page without deleting stored records. The service has no automatic purge. Previous cookie-based workspaces remain isolated from new sessions. To move an existing default deployment, stop the API and move `.data` to `data/chroma` before restarting, only if the destination is empty. Do not merge live Chroma directories. Keep the data root private and out of version control.

### API contract

Start with `POST /api/rag/session` and send the returned `sessionId` in the `X-RAG-Session` header on every file and chat request. Missing, malformed and unknown tokens return 401. This is a bearer credential. Keep it out of URLs and logs. Use the same origin for requests and preserve the Host header. POST requests require a bounded Content-Length.

| Method and path | Request | Success |
| --- | --- | --- |
| GET `/api/rag/health` | None | 200 when the API is ready |
| POST `/api/rag/session` | Empty | 201 with `{sessionId}` |
| GET `/api/rag/model/status` | None | 200 with `status` set to `running`, `connected`, `offline` or `unavailable` and an optional `model` display name |
| GET `/api/rag/documents` | None | 200 with `{documents: [{id, name, size, chunks, chunking}]}` |
| POST `/api/rag/documents` | Multipart field `file` | 201 with `{document: {id, name, size, chunks, chunking}}` |
| DELETE `/api/rag/documents/{id}` | Document ID from list | 204 |
| POST `/api/rag/chat` | JSON `{"question":"Where is pickup?","history":[]}` | 200 with `text/event-stream` |

The chat footer checks the model on page load, every 15 seconds while visible, when the tab becomes visible and after a chat error. Each backend probe has a three-second deadline and sends no prompts or document data. **Model running** means the local MLX `/health` endpoint reports OK for the default setup. When available, the footer shows the short name from the local MLX listener’s `--model` argument. If `lsof` or `ps` is unavailable, it keeps the plain status label. **Model connected** means the compatible provider lists the configured model, or lists at least one model when using the default alias. The footer shows the configured model ID when available, for example **Model connected (qwen3:8b)**. It omits paths and the default alias. A catalog check cannot confirm generation. **Model server offline** indicates a connection failure or timeout. **Model unavailable** indicates a provider error or missing model. **Model status unknown** means the browser could not obtain a valid status from the RAG API.

Before streaming, errors use HTTP status and `{"detail":"…"}`. During streaming each record consists of a `data:` line and a blank line. A direct reply streams text and ends with an empty sources array and `[DONE]`. A document search includes tool events as shown below.

```text
data: {"status":"Checking your question…"}

data: {"status":"Searching and reranking passages…"}

data: {"tool":{"name":"rag_retrieval","state":"running","topK":25,"topN":5,"queries":[]}}

data: {"tool":{"name":"rag_retrieval","state":"completed","topK":25,"topN":5,"queries":["Where is pickup?"],"durationMs":113,"results":[{"id":"C1","name":"guide.md","chunk":1}]}}

data: {"status":"Writing the answer…"}

data: {"token":"Pickup is at Bay 714 [C1]."}

data: {"sources":[{"id":"C1","name":"guide.md","chunk":1,"excerpt":"Pickup is at Bay 714."}]}

data: [DONE]

```

A stream failure emits `{"error":"…"}`. Treat a missing terminal marker or a partial answer as incomplete. Source numbers refer to matched leaf chunks, with their surrounding parent passages shown for context. Only cited labels appear in Sources. Matching an ID does not establish that a claim is true.

## Limits and operations

- Each upload accepts one nonempty file up to 10 MiB and 500,000 extracted characters. Limits include 250 unlocked PDF pages, 12 MiB for the DOCX body XML, 1,000 chunks per file, 32 documents and 4,000 chunks per workspace. Scanned PDFs need OCR first. Images, macros, layout, headers and footers are not extracted from DOCX.
- Questions are limited to 4,000 characters. The local scanner is a pinned beta dependency. It can reject legitimate security material and miss novel attacks. See [OWASP prompt injection guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html). For high-risk uses add a separately evaluated classifier, output review and domain-specific retrieval evaluations. A streamed answer becomes visible before the entire response can be reviewed.
- The browser holds the current conversation in memory. **Clear chat** removes turns only. **Delete** removes that document's records from the active index. Old answers and excerpts already visible remain until cleared. Uploads may spool to temporary disk during parsing. Only extracted content and metadata are intentionally retained in Chroma. Establish a retention and backup policy before shared use.
- This is a single-process local service. Before public use, add authenticated accounts, server-side authorization, rate and resource limits, isolated file parsing, retention jobs, encrypted storage and monitoring. Session tokens provide no user account authentication. Keep data and secrets out of the static artifact and logs. The lexical pass scans the bounded workspace. A larger deployment needs a dedicated lexical index and a shared database service.
- For a hosted installation serve the Angular build and route `/api/rag/` to the API on the same HTTPS origin. Preserve the public host and scheme using a trusted proxy, set `RAG_HOSTS`, allow multipart uploads with overhead, disable response buffering for SSE, and configure adequate timeouts. GitHub Pages alone cannot supply this routing. The workflow publishes only `profile/dist/profile/browser`.
- If Retry reports a missing service, check the API port and proxy. For embedding errors check model-cache access and the database directory. For incomplete responses check the model ID, endpoint, context limit, key and streaming support. With a smaller context window lower `RAG_TOP_N`. The default MiniLM models favor English.

## Verification

From the repository root, run the test suites and the compiled route smoke test.

```sh
(cd rag-agents && HF_HUB_OFFLINE=1 uv run --locked python -m pytest -q)
(cd profile && npm test && npm run build && node scripts/test-rag-page.mjs)
```

The offline tests use real temporary Chroma databases, all four file formats, controlled neural scores and an HTTP model fixture that exercises the copied wrapper and actual CLI subprocess. Tests check CLI failure, simultaneous requests, command argument isolation and long results. They cover greetings with and without documents, tool selection, blocked unknown tools, duplicate calls, isolation, stale revisions, prompt attacks, unsafe query refinements, source filtering, interrupted responses and cancellation. Node tests exercise fragmented UTF-8, SSE errors and CRUD. The jsdom smoke test boots the production Angular route with a fixture document. It checks DOM structure, not visual layout.

With the model server running, use `cd rag-agents && RAG_LIVE_TEST=1 uv run --locked python -m pytest -q tests/test_live.py` for a temporary neural index and real generation. This can download model weights and uses the configured provider. It checks a greeting before upload, a live inventory count, a synthetic pickup location with its citation and a general question after document retrieval.

For a manual pass, upload two files with distinct facts, ask a follow-up question, compare Sources, stop a long answer, replace a file, switch menus and verify the files remain. Reload and verify that the conversation and file list start empty. Check both a desktop and a narrow phone viewport.
