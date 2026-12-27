"""Exercise the ASGI API without requiring a running model."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from uuid import uuid4

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from backend import app
from backend.canvas import ACTIONS, parse_reply
from backend.chat import Chat
from backend.memory import SemanticCache
from backend.trace import TurnTrace


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CANVAS_EMBED_OFF", "1")
    monkeypatch.setattr(app, "memory", SemanticCache(tmp_path / "test.sqlite"))
    monkeypatch.setattr(app, "chat", None)
    with TestClient(app.app, base_url="http://localhost:2030") as client:
        yield client


@pytest.mark.parametrize(
    "message", ["Hi!", "Jump twice", "🙂", "reset canvas", "What is this?", "again"]
)
def test_every_request_uses_model_on_miss(client, monkeypatch, message):
    async def generate(self, request, **kwargs):
        payload = json.loads(request.content)
        prompt = json.loads(payload["messages"][-1]["content"])
        assert prompt["request"] == message
        assert prompt["current"]["robot"]
        assert prompt["state"]["action"] == "idle"
        assert "jump" in prompt["clips_ms"]
        assert "#robot" in prompt["base_css"]
        return completion(request, "MOVES: bow, bow\nA model-selected answer.")

    monkeypatch.setattr(app, "chat", Chat())
    monkeypatch.setattr(httpx.AsyncClient, "send", generate)
    assert client.post("/api/chat", json={"message": message}).json() == {
        "actions": ["bow", "bow"],
        "reply": "A model-selected answer.",
    }


def test_no_canned_reply_without_provider(client):
    data = client.post("/api/chat", json={"message": "hello"}).json()
    assert data["error"] and not data["actions"] and "canvas" not in data


def test_every_action_has_a_served_clip(client):
    for action in ACTIONS:
        clip = client.head(f"/motions/{action}.webp")
        assert clip.status_code == 200, action
        assert clip.headers["content-type"] == "image/webp"
        assert int(clip.headers["content-length"]) > 0
        assert client.head(f"/motions/posters/{action}.webp").status_code == 200


def test_validation_and_origin(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/backend/chat.py").status_code == 404
    for payload in [
        {"message": "   "},
        {"message": "x" * 4001},
        {"message": "hi", "history": [{"role": "system", "content": "x"}]},
        {"message": "hi", "history": [{"role": "user", "content": "x"}] * 9},
    ]:
        assert client.post("/api/chat", json=payload).status_code == 422
    other = client.post(
        "/api/chat", json={"message": "hi"}, headers={"Origin": "https://example.org"}
    )
    assert other.status_code == 403


def completion(request, content=None, design=None, *, call=None):
    message = {"role": "assistant", "content": content}
    if design:
        call = ("render_canvas", {"design": design})
    if call:
        name, arguments = call
        message["tool_calls"] = [
            {
                "id": "call_" + str(len(json.loads(request.content)["messages"])),
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": json.dumps(arguments),
                },
            }
        ]
    return httpx.Response(
        200,
        request=request,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 1,
            "model": "test",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "tool_calls" if call else "stop",
                    "message": message,
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
        },
    )


def test_model_dance_retrieval_and_reply_only_after_validation(client, monkeypatch):
    passes = []

    async def generate(self, request, **kwargs):
        last = json.loads(request.content)["messages"][-1]["content"]
        passes.append(last)
        if len(passes) == 1:
            return completion(request, call=("preview_motion", {"moves": "dance"}))
        if len(passes) == 2:
            assert json.loads(last)["chart"]["title"] == "Afterglow"
            return completion(
                request,
                call=(
                    "remix_dance",
                    {
                        "score": "128 BPLWLWLB funk",
                        "reply": "Unverified.",
                    },
                ),
            )
        assert "Motion failed" in last
        return completion(
            request,
            call=(
                "remix_dance",
                {
                    "score": "128 BPLWLWLB 02123 house",
                    "reply": "Here's my house mix.",
                },
            ),
        )

    monkeypatch.setattr(app, "chat", Chat())
    monkeypatch.setattr(httpx.AsyncClient, "send", generate)
    result = client.post("/api/chat", json={"message": "dance"}).json()
    assert len(passes) == 3
    assert result["reply"] == "Here's my house mix."
    assert result["motion"]["dance"]["melody"] == "02123"
    assert result["motion"]["loop"] and "canvas" not in result


@pytest.mark.parametrize("caption", [{}, {"reply": "  "}, {"reply": None}])
def test_dance_score_without_caption_finishes_after_verification(client, monkeypatch, caption):
    calls = iter([
        ("preview_motion", {"moves": "dance"}),
        ("remix_dance", {"score": "120 PWBLPPPW 10122 chime", **caption}),
    ])

    async def generate(self, request, **kwargs):
        return completion(request, call=next(calls))

    monkeypatch.setattr(app, "chat", Chat())
    monkeypatch.setattr(httpx.AsyncClient, "send", generate)
    result = client.post("/api/chat", json={"message": "dance"}).json()
    assert result["tools"] == ["preview_motion", "remix_dance"]
    assert result["motion"]["dance"]["bpm"] == 120
    assert result["reply"] == "Here’s Afterglow at 120 BPM."


def test_open_question_reaches_local_model(client, monkeypatch):
    history = [{"role": "user", "content": "I'm learning Python."}]
    message = "How do I run a script?"

    async def generate(self, request, **kwargs):
        assert str(request.url) == "http://localhost:4321/v1/chat/completions"
        payload = json.loads(request.content)
        assert payload["messages"][1] == history[0]
        assert json.loads(payload["messages"][-1]["content"])["request"] == message
        assert "chat_template_kwargs" not in payload
        content = "<think>internal</think>\nMOVES: point, ../../file, smile\nTry python main.py."
        return completion(request, content)

    monkeypatch.setenv("CANVAS_LLM_URL", "http://localhost:4321")
    monkeypatch.setattr(app, "chat", Chat())
    monkeypatch.setattr(httpx.AsyncClient, "send", generate)
    data = client.post(
        "/api/chat", json={"message": message, "history": history}
    ).json()
    assert data == {"reply": "Try python main.py.", "actions": ["point", "smile"]}


def test_model_failure_does_not_leak_provider_details(client, monkeypatch):
    async def fail(*args, **kwargs):
        raise httpx.ConnectError("private details")

    monkeypatch.setattr(app, "chat", Chat())
    monkeypatch.setattr(httpx.AsyncClient, "send", fail)
    data = client.post(
        "/api/chat", json={"message": "How tall is the Eiffel Tower?"}
    ).json()
    assert "private" not in data["reply"]
    assert data["error"] and data["actions"] == []
    response = client.post(
        "/api/chat",
        json={"message": "Try again"},
        headers={"Accept": "application/x-ndjson"},
    )
    assert "private" not in response.text
    assert '"kind": "error"' in response.text


def test_trace_cleans_draft_and_diagnostic_strings():
    events = []
    trace = TurnTrace(events.append)
    trace(
        "browser",
        "Measured",
        {"text": "<think>hidden</think>Hi", "logs": ["Authorization: Bearer hidden"]},
    )
    assert "hidden" not in json.dumps(events)
    assert "Hi" in events[0]["data"]["text"]


def test_model_response_validation():
    assert parse_reply("Just text") == ("Just text", [])
    assert parse_reply("MOVES: jump") is None
    assert parse_reply("<think>not finished") is None
    assert parse_reply("MOVES: smile, wink, up, talk, dance, walk\nHi!") == (
        "Hi!",
        ["smile", "wink", "talk", "dance"],
    )


def test_preview_revision_and_stream(client, monkeypatch):
    current = {"html": "<p>Notes</p>", "css": "body{color:red}", "robot": False}
    payload = {
        "message": "Give it more room",
        "canvas": current,
        "viewport": {"width": 600, "height": 350},
    }
    requests = []

    async def generate(self, request, **kwargs):
        data = json.loads(request.content)
        requests.append(data)
        last = data["messages"][-1]
        if len(requests) == 1:
            assert json.loads(last["content"])["current"] == current
            assert "shell" in {tool["function"]["name"] for tool in data["tools"]}
            return completion(
                request, design="<style>p{width:900px}</style><p>Notes</p>"
            )
        assert last["role"] == "tool"
        if len(requests) == 2:
            assert "overflow" in last["content"]
            return completion(request, design="<style>p{width:90%}</style><p>Notes</p>")
        assert "Passed" in last["content"]
        return completion(request, "MOVES: nod\nYour notes fit the screen.")

    async def measure(document, viewport, directory):
        assert viewport.width == 600
        assert (directory / "index.html").read_text() == "<p>Notes</p>"
        errors = ["horizontal overflow"] if "900px" in document else []
        return [{**viewport.model_dump(), "errors": errors}]

    monkeypatch.setattr(app, "chat", Chat())
    monkeypatch.setattr(httpx.AsyncClient, "send", generate)
    monkeypatch.setattr("backend.agent_wrapper.measure", measure)
    response = client.post(
        "/api/chat", json=payload, headers={"Accept": "application/x-ndjson"}
    )
    events = [json.loads(line) for line in response.iter_lines()]
    result = events.pop()
    assert any("Revising" in event.get("status", "") for event in events)
    assert result["actions"] == ["nod"]
    assert result["canvas"]["attempts"] == 2
    assert result["canvas"]["source"] == {**current, "css": "p{width:90%}"}
    assert "900px" not in result["canvas"]["document"]
    assert result["tools"] == ["render_canvas", "render_canvas"]


def test_renderer_failure_preserves_previous_canvas(client, monkeypatch):
    async def generate(self, request, **kwargs):
        return completion(request, "<style>body{background:blue}</style><img id=robot>")

    async def unavailable(*args):
        raise RuntimeError("Internal details")

    monkeypatch.setattr(app, "chat", Chat())
    monkeypatch.setattr(httpx.AsyncClient, "send", generate)
    monkeypatch.setattr("backend.agent_wrapper.measure", unavailable)
    result = client.post("/api/chat", json={"message": "Turn it blue"}).json()
    assert "canvas" not in result
    assert "unchanged" in result["reply"]


def test_browser_only_failure_repaired_and_rechecked_before_replay(client, monkeypatch):
    probes = Queue()
    original = app.checks.check
    calls = []
    scope = str(uuid4())
    payload = {
        "message": "Make the sphere spin",
        "browser_feedback": True,
        "state": {"character": "robot"},
        "memory_id": scope,
    }

    async def observe(emit, document, actions):
        def forward(item):
            probes.put(item["probe"])
            emit(item)

        return await original(forward, document, actions)

    async def measure(*args):
        pytest.fail("A turn with browser feedback must never start offline Chromium")

    async def generate(self, request, **kwargs):
        last = json.loads(request.content)["messages"][-1]
        calls.append(last)
        if len(calls) == 1:
            assert json.loads(last["content"])["state"]["character"] == "robot"
            return completion(request, design="<style>b{color:red}</style><b>First</b>")
        if len(calls) == 2:
            assert last["role"] == "tool" and "browser-only fault" in last["content"]
            return completion(
                request, design="<style>b{color:blue}</style><b>Second</b>"
            )
        assert "Measured 6 frames" in last["content"] and "Passed" in last["content"]
        assert "headless" not in last["content"]
        return completion(
            request,
            "<think>private text</think>MOVES: none\nHere is the spinning sphere.",
        )

    monkeypatch.setattr(app.checks, "check", observe)
    monkeypatch.setattr(app, "chat", Chat())
    monkeypatch.setattr(httpx.AsyncClient, "send", generate)
    monkeypatch.setattr("backend.agent_wrapper.measure", measure)

    def send():
        response = client.post(
            "/api/chat", json=payload, headers={"Accept": "application/x-ndjson"}
        )
        assert "private text" not in response.text
        events = [json.loads(line) for line in response.iter_lines()]
        result = events.pop()
        trace = [event["trace"] for event in events if "trace" in event]
        return result, trace

    def report(failed=False):
        probe = probes.get(timeout=4)
        assert ("First" if failed else "Second") in probe["document"]
        feedback = {
            "id": probe["id"],
            "report": {
                "width": 800,
                "height": 600,
                "visible": 1,
                "contentHeight": 600,
                "errors": ["browser-only fault"] if failed else [],
                "logs": ["Measured 6 frames"],
                "samples": 6,
                "reducedMotion": False,
            },
        }
        assert (
            client.post(
                "/api/feedback", json=feedback, headers={"Origin": "https://other.org"}
            ).status_code
            == 403
        )
        assert client.post("/api/feedback", json=feedback).status_code == 204
        assert client.post("/api/feedback", json=feedback).status_code == 410

    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(send)
        report(True)
        report()
        result, trace = first.result(timeout=4)
        times = [step["elapsed_ms"] for step in trace]
        assert times == sorted(times)
        assert trace[0]["kind"] == "context" and trace[-1]["kind"] == "complete"
        assert trace[0]["data"]["renderer"] == "live canvas"
        assert trace[0]["data"]["state"]["character"] == "robot"
        assert {
            "cache",
            "model",
            "tool",
            "validation",
            "browser",
            "reflection",
            "result",
            "error",
        } <= {step["kind"] for step in trace}
        inputs = [step["data"] for step in trace if step["kind"] == "tool"]
        outputs = [step["data"] for step in trace if step["kind"] == "result"]
        assert [step["name"] for step in inputs] == ["render_canvas"] * 2
        assert "First" in inputs[0]["arguments"]["design"]
        assert "browser-only fault" in outputs[0]["output"]
        assert "Passed" in outputs[1]["output"]
        assert outputs[1]["duration_ms"] >= 0
        assert any(
            step.get("data", {}).get("input_tokens") == 10
            for step in trace
            if step["kind"] == "model"
        )
        assert result["canvas"]["attempts"] == 2
        assert result["canvas"]["checks"] == [result["runtime"]]
        assert "First" not in result["canvas"]["document"]
        second = executor.submit(send)
        report()
        result, trace = second.result(timeout=4)
        assert result["memory"] == "exact"
        assert "browser" in {step["kind"] for step in trace}
        assert not any(step["kind"] in {"model", "tool"} for step in trace)
        assert len(calls) == 3 and not app.checks.pending
    assert (
        client.delete("/api/memory", headers={"X-Canvas-Memory": scope}).status_code
        == 204
    )
    assert (
        asyncio.run(
            app.memory.lookup(
                payload["message"], [], None, scope=scope, character="robot"
            )
        )
        is None
    )


def test_related_hit_is_only_a_model_example(client, monkeypatch):
    calls = []

    async def generate(self, request, **kwargs):
        prompt = json.loads(json.loads(request.content)["messages"][-1]["content"])
        calls.append(prompt)
        if len(calls) == 1:
            return completion(request, "MOVES: wave\nOne.")
        assert prompt["previous_example"]["reply"] == "One."
        return completion(request, "MOVES: nod\nTwo.")

    monkeypatch.setattr(app, "chat", Chat())
    monkeypatch.setattr(httpx.AsyncClient, "send", generate)
    client.post("/api/chat", json={"message": "Show sunny sky"})
    result = client.post("/api/chat", json={"message": "Show sunny sky again"}).json()
    assert result["memory"] == "related" and result["reply"] == "Two."


def test_cancelled_probe_disposes_token():
    async def exercise():
        checks = app.BrowserChecks()
        task = asyncio.create_task(checks.check(lambda _: None, "", []))
        await asyncio.sleep(0)
        assert checks.pending
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not checks.pending

    asyncio.run(exercise())


@pytest.mark.parametrize("action", [True, False])
def test_empty_stage_result_gets_one_intent_check(monkeypatch, action):
    from backend.agent import respond
    from backend.preview import Viewport

    calls = []

    async def generate(self, request, **kwargs):
        last = json.loads(request.content)["messages"][-1]
        calls.append(last)
        if len(calls) == 1:
            return completion(request, "MOVES: none\nOK.")
        assert "Nothing changed" in last["content"]
        return completion(
            request, "MOVES: run left\nRunning." if action else "MOVES: none\nFour."
        )

    async def inspect(document, actions, motion):
        assert action and actions == ["run"] and motion["facing"] == "left"
        return {"errors": [], "samples": 1}

    monkeypatch.setattr(httpx.AsyncClient, "send", generate)
    result = asyncio.run(
        respond(
            "Run left" if action else "2+2?",
            [],
            Chat(),
            Viewport(),
            None,
            browser=inspect,
        )
    )
    assert len(calls) == 2
    assert result["actions"] == (["run"] if action else [])


def test_model_status_uses_running_name_without_inference(client, monkeypatch):
    assert client.get("/api/model/status").json()["status"] == "disabled"
    monkeypatch.setenv("CANVAS_LLM_URL", "http://localhost:4321/v1")
    monkeypatch.setenv("CANVAS_LLM_MODEL", "default_model")
    monkeypatch.setattr(app, "chat", Chat())
    monkeypatch.setattr("backend.chat.mlx_model_name", lambda port: f"Local-{port}")

    async def health(self, request, **kwargs):
        assert request.method == "GET" and request.url.path == "/health"
        return httpx.Response(200, request=request, json={"status": "ok"})

    monkeypatch.setattr(httpx.AsyncClient, "send", health)
    response = client.get("/api/model/status")
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"status": "running", "model": "Local-4321"}


def test_status_configured_model_and_offline(client, monkeypatch):
    monkeypatch.setenv("CANVAS_LLM_URL", "http://localhost:4321/custom")
    monkeypatch.setenv("CANVAS_LLM_MODEL", "team/Example")
    monkeypatch.setattr(app, "chat", Chat())

    async def catalog(self, request, **kwargs):
        assert request.method == "GET" and request.url.path == "/custom/models"
        return httpx.Response(
            200, request=request, json={"data": [{"id": "team/Example"}]}
        )

    async def offline(*args, **kwargs):
        raise httpx.ConnectError("internal error")

    monkeypatch.setattr(httpx.AsyncClient, "send", catalog)
    assert client.get("/api/model/status").json() == {
        "status": "connected",
        "model": "Example",
    }
    monkeypatch.setattr(httpx.AsyncClient, "send", offline)
    assert client.get("/api/model/status").json() == {
        "status": "offline",
        "model": "Example",
    }


def test_pages_stream_uses_sse(client, monkeypatch):
    async def answer(*args, progress, **kwargs):
        progress("Working")
        return {"reply": "Hello", "actions": []}

    monkeypatch.setattr(app, "respond", answer)
    response = client.post(
        "/api/chat", json={"message": "hi"}, headers={"Accept": "text/event-stream"}
    )
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text.endswith("\n\n")
    events = [json.loads(frame.removeprefix("data: ")) for frame in response.text.strip().split("\n\n")]
    assert events[0] == {"status": "Working"}
    assert events[-1]["reply"] == "Hello"


def test_quiet_canvas_model_still_streams_keepalives(client, monkeypatch):
    async def slow_answer(*args, **kwargs):
        await asyncio.sleep(0.04)
        return {"reply": "Ready", "actions": []}

    monkeypatch.setattr(app, "SSE_KEEPALIVE_SECONDS", 0.005)
    monkeypatch.setattr(app, "respond", slow_answer)
    response = client.post(
        "/api/chat", json={"message": "hi"}, headers={"Accept": "text/event-stream"}
    )
    assert response.text.startswith("\n\n")
    assert response.text.endswith('data: {"reply": "Ready", "actions": []}\n\n')
