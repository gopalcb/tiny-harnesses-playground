"""Canvas chat, browser feedback and local answer memory."""

import asyncio
import json
import os
import sqlite3
from contextlib import suppress
from functools import partial
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

import httpx2 as httpx
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .agent import respond
from .chat import Chat
from .feedback import BrowserChecks, Feedback, SceneState
from .memory import SemanticCache
from .preview import Source, Viewport
from .trace import TurnTrace

SSE_KEEPALIVE_SECONDS = 15

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: Text


class Prompt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Text
    history: list[Turn] = Field(default_factory=list, max_length=8)
    viewport: Viewport = Field(default_factory=Viewport)
    canvas: Source | None = None
    browser_feedback: bool = False
    reduced_motion: bool = False
    state: SceneState = Field(default_factory=SceneState)
    memory_id: UUID | None = None


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
pages_origin = os.getenv("AGENT_PAGES_ORIGIN")
if pages_origin:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[pages_origin],
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-Canvas-Memory"],
    )
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=os.getenv("CANVAS_HOSTS", "localhost,127.0.0.1").split(","),
)
chat = None if os.getenv("CANVAS_LLM_OFF") == "1" else Chat()
memory = SemanticCache()
checks = BrowserChecks()


def check_origin(request):
    origin = request.headers.get("origin")
    if origin and origin not in (pages_origin, str(request.base_url).rstrip("/")):
        raise HTTPException(403, "Origin not allowed.")


@app.get("/health")
@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.post("/api/visits")
async def record_visit(request: Request):
    # Only the write endpoint is public. Never proxy arbitrary paths or visitor headers.
    if not pages_origin or request.headers.get("origin") != pages_origin:
        raise HTTPException(403, "Origin not allowed.")
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise HTTPException(415, "Expected JSON.")
    if request.headers.get("sec-gpc") == "1" or request.headers.get("dnt") == "1":
        return Response(status_code=204)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 2048:
            raise HTTPException(413, "Visit payload too large.")
        body.extend(chunk)
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=3) as client:
            result = await client.post(
                "http://127.0.0.1:8000/api/visits",
                content=bytes(body),
                headers={
                    "Content-Type": "application/json",
                    "Origin": pages_origin,
                    "CF-IPCountry": request.headers.get("cf-ipcountry", "")[:2],
                },
            )
    except httpx.HTTPError:
        raise HTTPException(503, "Visit collector unavailable.") from None
    return Response(status_code=result.status_code, headers={"Cache-Control": "no-store"})


@app.get("/api/model/status")
async def model_status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    if chat is None:
        return {"status": "disabled", "model": None}
    return await chat.status()


@app.post("/api/feedback")
async def feedback(request: Request, payload: Feedback):
    check_origin(request)
    if not checks.receive(payload):
        raise HTTPException(410, "This preview is no longer pending.")
    return Response(status_code=204)


@app.delete("/api/memory")
async def forget(
    request: Request, x_canvas_memory: Annotated[UUID | None, Header()] = None
):
    check_origin(request)
    try:
        await memory.clear(scope=str(x_canvas_memory or "api"))
    except (OSError, sqlite3.Error) as exc:
        raise HTTPException(503, "Unable to clear memory.") from exc
    return Response(status_code=204)


@app.post("/api/chat")
async def reply(request: Request, prompt: Prompt):
    check_origin(request)
    answer = partial(
        respond,
        prompt.message,
        [turn.model_dump() for turn in prompt.history],
        chat,
        prompt.viewport,
        prompt.canvas,
        state=prompt.state,
        reduced_motion=prompt.reduced_motion,
        memory=memory,
        scope=str(prompt.memory_id or "api"),
    )
    accept = request.headers.get("accept", "")
    sse = "text/event-stream" in accept
    if not sse and "application/x-ndjson" not in accept:
        if prompt.browser_feedback:
            raise HTTPException(422, "Browser feedback requires a streaming request.")
        return await answer()

    def frame(event):
        data = json.dumps(event)
        return f"data: {data}\n\n" if sse else data + "\n"

    async def events():
        queue = asyncio.Queue()
        trace = TurnTrace(lambda event: queue.put_nowait({"trace": event}))
        inspect = (
            partial(checks.check, queue.put_nowait) if prompt.browser_feedback else None
        )

        async def stream_turn():
            result = await answer(
                progress=lambda status: queue.put_nowait({"status": status}),
                browser=inspect,
                trace=trace,
            )
            if result.get("error"):
                trace("error", "Turn stopped", result["reply"])
            else:
                trace(
                    "complete",
                    "Response ready",
                    {
                        "actions": result["actions"],
                        "motion": result.get("motion"),
                        "tools": result.get("tools", []),
                        "canvas_changed": "canvas" in result,
                    },
                )
            return result

        task = asyncio.create_task(stream_turn())
        task.add_done_callback(lambda _: queue.put_nowait(None))
        try:
            while True:
                try:
                    event = await asyncio.wait_for(
                        queue.get(), timeout=SSE_KEEPALIVE_SECONDS if sse else None
                    )
                except TimeoutError:
                    # Older Pages clients parse every nonempty line as JSON.
                    yield "\n\n"
                    continue
                if event is None:
                    break
                yield frame(event)
            yield frame(await task)
        finally:
            if not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    return StreamingResponse(
        events(),
        media_type="text/event-stream" if sse else "application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


ui = Path(__file__).resolve().parents[1] / "ui"
# The standalone page shares asset paths with the Angular route.
if not pages_origin:
    app.mount("/canvas-agent", StaticFiles(directory=ui))
    app.mount("/", StaticFiles(directory=ui, html=True))
