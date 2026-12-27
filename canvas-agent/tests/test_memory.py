"""Synthetic examples only. All test memory lives in temporary databases."""

import asyncio
import os

import pytest

from backend import memory
from backend.memory import SemanticCache
from backend.preview import Source

ANSWER = {"reply": "Hello!", "actions": ["wave"]}
SCENE = Source(html="<p>Sample</p>", css="body{color:white}", robot=True)


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.delenv("CANVAS_CACHE_OFF", raising=False)
    monkeypatch.setenv("CANVAS_EMBED_OFF", "1")
    monkeypatch.setenv("CANVAS_CACHE_PATH", str(tmp_path / "test.sqlite3"))
    return SemanticCache()


def test_only_accepted_source_survives_restart_and_update(cache):
    async def exercise():
        prompt = ("Say hello", [], None)
        assert await cache.lookup(*prompt) is None
        assert not await cache.save(*prompt, {**ANSWER, "error": True})
        assert not await cache.save(*prompt, {**ANSWER, "actions": ["missing"]})
        assert not await cache.save(
            *prompt, {**ANSWER, "runtime": {"errors": ["missing image"]}}
        )
        preview = {"source": SCENE.model_dump(), "document": "doc-not-for-storage"}
        rejected = {**preview, "checks": [{"errors": ["clipping"]}]}
        assert not await cache.save(*prompt, {**ANSWER, "canvas": rejected})
        assert not cache.path.exists()
        assert await cache.save(
            *prompt,
            {**ANSWER, "canvas": preview},
            revisions=2,
            verification="UI and headless checks passed",
        )
        assert b"doc-not-for-storage" not in cache.path.read_bytes()
        hit = await SemanticCache().lookup(*prompt)
        assert hit == {
            **ANSWER,
            "query": prompt[0],
            "uses": 1,
            "score": 1.0,
            "exact": True,
            "canvas": SCENE.model_dump(),
            "revisions": 2,
            "verification": "UI and headless checks passed",
        }
        assert await cache.save(*prompt, {**ANSWER, "reply": "Hello again!"})
        updated = await cache.lookup(*prompt)
        assert updated["reply"] == "Hello again!" and updated["uses"] == 2
        assert "canvas" not in updated
        assert await cache.save(*prompt, {**ANSWER, "canvas": None})
        assert (await cache.lookup(*prompt))["canvas"] is None

    asyncio.run(exercise())


def test_scope_history_source_and_clear(cache):
    async def exercise():
        prompt = ("Wave", [{"role": "user", "content": "history-is-hashed"}], SCENE)
        for scope in ("browser-1", "browser-2"):
            assert await cache.save(*prompt, ANSWER, scope=scope)
        assert b"history-is-hashed" not in cache.path.read_bytes()
        assert await cache.lookup(*prompt) is None
        assert await cache.lookup("Wave", [], None, scope="browser-1") is None
        similar = await cache.lookup("Wave", [], SCENE, scope="browser-1")
        assert similar["query"] == "Wave" and not similar["exact"]
        assert (await cache.lookup(*prompt, scope="browser-1"))["exact"]
        await cache.clear(scope="browser-1")
        assert await cache.lookup(*prompt, scope="browser-1") is None
        assert (await cache.lookup(*prompt, scope="browser-2"))["exact"]

    asyncio.run(exercise())


def test_offline_overlap_is_only_a_suggestion(cache):
    async def exercise():
        await cache.save("Wave hello", [], None, ANSWER)
        hit = await cache.lookup("Please wave hello", [], None)
        assert not hit["exact"] and hit["score"] > 0.8
        assert await cache.lookup("Sum these totals", [], None) is None

    asyncio.run(exercise())


def test_dense_paraphrase_and_no_embedding_work_on_exact_hit(cache, monkeypatch):
    async def encode(message, candidates):
        assert message == "Greet me" and candidates == ["Say hello"]
        return [0.91]

    async def exercise():
        await cache.save("Say hello", [], None, ANSWER)
        assert (await cache.lookup("Say hello", [], None))["exact"]
        hit = await cache.lookup("Greet me", [], None)
        assert hit["query"] == "Say hello" and hit["score"] == 0.91
        assert not hit["exact"]

    monkeypatch.setattr(memory, "_similarities", encode)
    asyncio.run(exercise())


def test_retention_and_disabled_cache(cache, monkeypatch):
    async def exercise():
        for question in ["One", "Two", "Three"]:
            assert await cache.save(question, [], None, ANSWER)
        assert await cache.lookup("One", [], None) is None
        assert await cache.lookup("Two", [], None)
        monkeypatch.setenv("CANVAS_CACHE_OFF", "1")
        disabled = SemanticCache()
        assert not await disabled.save("Four", [], None, ANSWER)
        assert await disabled.lookup("Three", [], None) is None
        monkeypatch.setattr(memory, "MAX_AGE", 0)
        assert await cache.lookup("Three", [], None) is None

    monkeypatch.setattr(memory, "MAX_ENTRIES", 2)
    asyncio.run(exercise())


def test_unavailable_storage_fails_open(cache):
    cache.path.mkdir()
    assert not asyncio.run(cache.save("Question", [], None, ANSWER))
    assert asyncio.run(cache.lookup("Question", [], None)) is None


@pytest.mark.skipif(
    os.getenv("CANVAS_TEST_MINILM") != "1",
    reason="needs sibling RAG environment and cached MiniLM",
)
def test_real_offline_embeddings(cache, monkeypatch):
    async def exercise():
        assert await cache.save("Hello", [], None, ANSWER)
        hit = await cache.lookup("Hi", [], None)
        assert hit["query"] == "Hello" and not hit["exact"] and hit["score"] >= 0.72

    monkeypatch.delenv("CANVAS_EMBED_OFF")
    asyncio.run(exercise())
