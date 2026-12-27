"""Optional acceptance test. Uses the configured language model and real neural weights."""

import json
import os

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app


@pytest.mark.skipif(
    os.getenv("RAG_LIVE_TEST") != "1", reason="needs a live LLM and MiniLM weights"
)
def test_neural_search_and_grounded_chat(tmp_path, monkeypatch):
    monkeypatch.delenv("RAG_DB_PATH", raising=False)
    monkeypatch.setenv("RAG_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("RAG_LIGHTWEIGHT", raising=False)
    monkeypatch.setenv("RAG_HOSTS", "localhost")
    with TestClient(create_app(), base_url="http://localhost") as client:
        client.headers["X-RAG-Session"] = client.post("/api/rag/session").json()[
            "sessionId"
        ]
        url = "/api/rag/documents"
        assert client.get(url).json() == {"documents": []}
        greeting = client.post("/api/rag/chat", json={"question": "hi"})
        assert greeting.status_code == 200
        greeting_frames = [
            json.loads(line[6:])
            for line in greeting.text.splitlines()
            if line.startswith("data: {")
        ]
        assert any(frame.get("token", "").strip() for frame in greeting_frames), (
            greeting_frames
        )
        assert not any("tool" in frame or "error" in frame for frame in greeting_frames)
        assert greeting_frames[-1] == {"sources": []}
        for name, text in [
            ("guide.md", b"Project Lark's pickup location is Bay 714."),
            ("schedule.txt", b"The office opens at noon on Saturdays."),
        ]:
            uploaded = client.post(url, files={"file": (name, text)})
            assert uploaded.status_code == 201, uploaded.text
        inventory = client.post(
            "/api/rag/chat", json={"question": "can you check how manu docs i uploaded"}
        )
        check = [
            json.loads(line[6:])
            for line in inventory.text.splitlines()
            if line.startswith("data: {")
        ]
        assert [f["tool"]["name"] for f in check if "tool" in f] == [
            "document_inventory"
        ] * 2, check
        assert any(f.get("tool", {}).get("count") == 2 for f in check)
        answer = "".join(f.get("token", "") for f in check).lower()
        assert "2" in answer or "two" in answer, check

        response = client.post(
            "/api/rag/chat", json={"question": "Where is Project Lark picked up?"}
        )
        frames = response.text.strip().split("\n\n")
        assert frames.pop() == "data: [DONE]"
        events = [json.loads(frame.removeprefix("data: ")) for frame in frames]
        assert not any("error" in e for e in events), events
        assert any("reranking" in e.get("status", "") for e in events)
        calls = [e["tool"] for e in events if "tool" in e]
        assert [call["state"] for call in calls] == ["running", "completed"]
        assert calls[-1]["name"] == "rag_retrieval"
        assert any(match["name"] == "guide.md" for match in calls[-1]["results"])
        answer = "".join(e.get("token", "") for e in events)
        assert "714" in answer and "noon" not in answer.lower()
        assert any(s["name"] == "guide.md" for s in events[-1]["sources"])

        unrelated = client.post(
            "/api/rag/chat",
            json={
                "question": "What is the capital of France?",
                "history": ["Where is pickup?"],
            },
        )
        assert unrelated.text.endswith("data: [DONE]\n\n")
        frames = [
            json.loads(line[6:])
            for line in unrelated.text.splitlines()
            if line.startswith("data: {")
        ]
        assert "Paris" in "".join(frame.get("token", "") for frame in frames), frames
        assert not any("tool" in frame or "error" in frame for frame in frames)
        assert frames[-1] == {"sources": []}

        generated = client.post(
            "/api/rag/chat",
            json={"question": "Generate a sample Markdown travel policy named travel.md and upload it yourself."},
        )
        actions = [
            json.loads(line[6:]) for line in generated.text.splitlines()
            if line.startswith("data: {")
        ]
        assert not any("error" in frame for frame in actions), actions
        assert any(
            frame.get("tool", {}).get("name") == "shell"
            and frame["tool"].get("document", {}).get("name") == "travel.md"
            for frame in actions
        ), actions
        assert "travel.md" in {doc["name"] for doc in client.get(url).json()["documents"]}
