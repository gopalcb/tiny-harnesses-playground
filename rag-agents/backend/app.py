"""RAG API. Run a single process per persistent Chroma directory."""

import asyncio
import os
import re
from contextlib import AsyncExitStack, aclosing, asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agent_configs import MODEL_TIMEOUT_SECONDS

from .agent import RagAgent, logger
from .chat import Chat, mlx_model_name
from .guards import UnsafePrompt
from .index import Index
from .ingestion import MAX_BYTES, UploadError
from .storage import runtime_log

PREFIX = "/api/rag"
SESSION_HEADER = "X-RAG-Session"
SSE_KEEPALIVE_SECONDS = 15


async def with_keepalive(events):
    # Keep one task for the lifetime of the agent's async contexts. Timing out
    # a queue read must never cancel the model request itself.
    queue = asyncio.Queue()

    async def produce():
        async with aclosing(events):
            async for frame in events:
                queue.put_nowait(frame)

    producer = asyncio.create_task(produce())
    producer.add_done_callback(lambda _: queue.put_nowait(None))
    try:
        while True:
            try:
                frame = await asyncio.wait_for(queue.get(), SSE_KEEPALIVE_SECONDS)
            except TimeoutError:
                yield ": keepalive\n\n"
                continue
            if frame is None:
                await producer
                break
            yield frame
    finally:
        if not producer.done():
            producer.cancel()
            with suppress(asyncio.CancelledError):
                await producer


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str
    history: list[str] = Field(default_factory=list, max_length=4)


def workspace(request: Request) -> str:
    token = request.headers.get(SESSION_HEADER, "")
    key = request.app.state.index.files.resolve(token)
    if key is None:
        raise HTTPException(401, "Reload the page to start a document session.")
    return key


def _model_client() -> AsyncOpenAI:
    port = os.getenv("LOCAL_LLM_MANAGER_CHAT_PORT", "7001")
    url = os.getenv("RAG_LLM_URL", f"http://127.0.0.1:{port}/v1")
    host = urlsplit(url)
    if host.scheme != "https" and not (
        host.scheme == "http" and host.hostname in {"localhost", "127.0.0.1", "::1"}
    ):
        raise ValueError("RAG_LLM_URL must use HTTPS or a loopback HTTP address.")
    if host.path in {"", "/"}:
        url = host._replace(path="/v1").geturl()
    return AsyncOpenAI(
        base_url=url,
        api_key=os.getenv("RAG_LLM_KEY") or "local",
        timeout=MODEL_TIMEOUT_SECONDS,
        max_retries=0,
    )


def create_app(*, index=None, chat=None):
    @asynccontextmanager
    async def lifespan(app):
        legacy = os.getenv("RAG_DB_PATH")
        root = Path(
            os.getenv("RAG_DATA_DIR")
            or legacy
            or Path(__file__).resolve().parents[1] / "data"
        )
        app.state.index = index or Index(
            root,
            chroma_path=Path(legacy) if legacy else None,
            lightweight=os.getenv("RAG_LIGHTWEIGHT") == "1",
            chunking=os.getenv("RAG_CHUNKING"),
        )
        async with AsyncExitStack() as stack:
            stack.enter_context(runtime_log(app.state.index.files.root, logger))
            model = chat
            if model is None:
                client = await stack.enter_async_context(_model_client())
                model = Chat(client, os.getenv("RAG_LLM_MODEL", "default_model"))
            app.state.agent = RagAgent(
                app.state.index,
                model,
                int(os.getenv("RAG_TOP_K", "25")),
                int(os.getenv("RAG_TOP_N", "5")),
            )
            yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def protect(request, call_next):
        origin = request.headers.get("origin")
        if origin and origin not in (pages_origin, str(request.base_url).rstrip("/")):
            return JSONResponse(
                {"detail": "Origin not allowed."}, status_code=403
            )
        if request.method == "POST":
            limit = (
                MAX_BYTES + 65536
                if request.url.path == PREFIX + "/documents"
                else 128 * 1024
            )
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 10 or int(length) > limit:
                return JSONResponse(
                    {"detail": "Provide a bounded request within the size limit."}, 413
                )
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - keep parser and DB errors private.
            logger.error("RAG request failed (%s)", type(exc).__name__)
            response = JSONResponse(
                {
                    "detail": "Document service unavailable. Check the server and models."
                },
                503,
            )
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    pages_origin = os.getenv("AGENT_PAGES_ORIGIN")
    if pages_origin:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[pages_origin],
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Content-Type", "X-RAG-Session"],
        )
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=os.getenv("RAG_HOSTS", "localhost,127.0.0.1").split(","),
    )

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        return JSONResponse({"detail": "Invalid file or chat request."}, 422)

    @app.get(PREFIX + "/model/status")
    async def model_status():
        model = app.state.agent.chat
        status = await model.status()
        if status == "running":
            name = await run_in_threadpool(mlx_model_name, model.client.base_url.port)
            if name:
                return {"status": status, "model": name}
        # Only expose the verified chat ID, never a local path or an arbitrary catalog entry.
        if status == "connected" and model.model != "default_model":
            if re.fullmatch(r"[\w][\w.+:-]{0,127}", model.model):
                return {"status": status, "model": model.model}
        return {"status": status}

    @app.get("/health")
    @app.get(PREFIX + "/health")
    async def health():
        return {"status": "ready"}

    @app.post(PREFIX + "/session", status_code=201)
    def new_session():
        return {"sessionId": app.state.index.files.create()}

    @app.get(PREFIX + "/documents")
    def documents(request: Request):
        return {"documents": app.state.index.list(workspace(request))}

    @app.post(PREFIX + "/documents", status_code=201)
    async def upload(request: Request, file: UploadFile):
        tenant = workspace(request)
        try:
            data = await file.read(MAX_BYTES + 1)
            result = await run_in_threadpool(
                app.state.index.add, tenant, file.filename or "", data
            )
        except UploadError as exc:
            raise HTTPException(422, str(exc)) from None
        logger.info("Document embedded (chunks=%d)", result["chunks"])
        return {"document": result}

    @app.delete(PREFIX + "/documents/{doc_id}", status_code=204)
    def remove(request: Request, doc_id: str):
        if not app.state.index.delete(workspace(request), doc_id):
            raise HTTPException(404, "Document not found.")
        logger.info("Document deleted")
        return Response(status_code=204)

    @app.post(PREFIX + "/chat")
    def stream(request: Request, payload: Question):
        tenant = workspace(request)
        try:
            events = app.state.agent.stream(tenant, payload.question, payload.history)
        except UnsafePrompt as exc:
            raise HTTPException(422, str(exc)) from None
        return StreamingResponse(
            with_keepalive(events),
            media_type="text/event-stream",
            headers={"X-Accel-Buffering": "no"},
        )

    return app


app = create_app()
