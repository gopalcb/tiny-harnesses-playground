"""Bounded local memory of accepted answers. Related hits are examples, never commands."""

import asyncio
import json
import logging
import math
import os
import re
import sqlite3
import time
from collections import Counter
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path

from .canvas import ACTIONS, Motion, valid_moves
from .dance import Dance
from .preview import Source

ROOT = Path(__file__).resolve().parents[1]
RAG_PYTHON = ROOT.parent / "rag-agents/.venv/bin/python"
MAX_ENTRIES = 256
MAX_AGE = 30 * 86400
logger = logging.getLogger("custom_llm.canvas")

# Use the same offline encoder as rag-agents without importing its large ML stack
# into the serving process. Query text is data on stdin, never a command argument.
_ENCODER = """
import json, sys
from sentence_transformers import SentenceTransformer
model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2",
                            device="cpu", local_files_only=True)
vectors = model.encode(json.load(sys.stdin), normalize_embeddings=True, show_progress_bar=False)
print(json.dumps((vectors[1:] @ vectors[0]).tolist()))
"""
_EMBED_SLOT = asyncio.Semaphore(1)


async def _similarities(query, candidates):
    if os.getenv("CANVAS_EMBED_OFF") == "1" or not RAG_PYTHON.is_file():
        return None
    env = {
        k: os.environ[k]
        for k in ("HOME", "PATH", "TMPDIR", "HF_HOME", "HF_HUB_CACHE")
        if k in os.environ
    }
    env.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TOKENIZERS_PARALLELISM="false",
        OMP_NUM_THREADS="1",
    )
    try:
        async with asyncio.timeout(12), _EMBED_SLOT:
            child = await asyncio.create_subprocess_exec(
                str(RAG_PYTHON),
                "-I",
                "-c",
                _ENCODER,
                env=env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                output, _ = await child.communicate(
                    json.dumps([query, *candidates]).encode()
                )
            finally:
                if child.returncode is None:
                    child.kill()
                    await child.wait()
            if child.returncode == 0:
                scores = json.loads(output)
                if len(scores) == len(candidates) and all(
                    math.isfinite(score) for score in scores
                ):
                    return scores
    except (OSError, ValueError, TypeError, TimeoutError):
        pass
    return None


def _terms(text):
    return Counter(re.findall(r"\w+", text.casefold()))


def _overlap(left, right):
    scale = math.hypot(*left.values()) * math.hypot(*right.values())
    return sum(n * right[t] for t, n in left.items()) / scale if scale else 0.0


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _design_key(source, character):
    # A different rig or clip library must not reuse stale motion choices, even
    # as examples. Keep the same browser scope so Clear memory removes old versions.
    return _digest(
        ["continuous-v1", character, ACTIONS, source.model_dump() if source else None]
    )


class SemanticCache:
    def __init__(self, path=None):
        self.path = Path(
            path or os.getenv("CANVAS_CACHE_PATH") or ROOT / ".data/memory.sqlite3"
        ).expanduser()
        self.enabled = os.getenv("CANVAS_CACHE_OFF") != "1"

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("""
                CREATE TABLE IF NOT EXISTS accepted (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scope TEXT, design TEXT, history TEXT, query TEXT, answer TEXT,
                    saved REAL, used REAL, uses INTEGER DEFAULT 0,
                    UNIQUE (scope, design, history, query)
                )
            """)
            db.execute("DELETE FROM accepted WHERE saved < ?", (time.time() - MAX_AGE,))
            yield db

    def _candidates(self, scope, design):
        with self._db() as db:
            return db.execute(
                """
                SELECT id, history, query FROM accepted
                WHERE scope=? AND design=? ORDER BY used DESC
            """,
                (scope, design),
            ).fetchall()

    async def latest_dance(self, scope):
        """Compare to the last performance even when the next prompt is reworded."""

        def read():
            with self._db() as db:
                row = db.execute(
                    """SELECT json_extract(answer, '$.motion.dance') AS mix FROM accepted
                       WHERE scope=? AND json_type(answer, '$.motion.dance')='object'
                       ORDER BY saved DESC LIMIT 1""",
                    (_digest(scope),),
                ).fetchone()
                if row:
                    return Dance.model_validate_json(row["mix"]).model_dump()

        if self.enabled and self.path.is_file():
            try:
                return await asyncio.to_thread(read)
            except (sqlite3.Error, OSError, ValueError):
                logger.warning("Previous dance unavailable")
        return None

    def _record_use(self, row_id):
        with self._db() as db:
            return db.execute(
                """
                UPDATE accepted SET uses=uses+1, used=? WHERE id=?
                RETURNING query, answer, uses
            """,
                (time.time(), row_id),
            ).fetchone()

    async def lookup(self, message, history, source, *, scope="", character="figure"):
        """Only identical query, history, starting canvas and scope give an exact hit."""
        if not self.enabled or not self.path.is_file():
            return None
        try:
            history_key = _digest(history)
            rows = await asyncio.to_thread(
                self._candidates,
                _digest(scope),
                _design_key(source, character),
            )
            if not rows:
                return None
            same = [row for row in rows if row["query"] == message]
            if same:
                chosen = next((r for r in same if r["history"] == history_key), same[0])
                exact, score = chosen["history"] == history_key, 1.0
            else:
                exact = False
                candidates = [row["query"] for row in rows]
                scores = await _similarities(message, candidates)
                if scores is None:
                    terms = _terms(message)
                    scores = [_overlap(terms, _terms(text)) for text in candidates]
                index = max(range(len(scores)), key=scores.__getitem__)
                chosen, score = rows[index], min(scores[index], 1.0)
                if score < 0.72:
                    return None
            hit = await asyncio.to_thread(self._record_use, chosen["id"])
            if hit:
                answer = json.loads(hit["answer"])
                if valid_moves(answer["actions"]) != answer["actions"]:
                    return None
                if "motion" in answer:
                    answer["motion"] = Motion.model_validate(
                        answer["motion"]
                    ).for_actions(answer["actions"])
                return {
                    **answer,
                    "query": hit["query"],
                    "uses": hit["uses"],
                    "exact": exact,
                    "score": round(score, 4),
                }
        except (sqlite3.Error, OSError, ValueError, TypeError, KeyError):
            logger.warning("Canvas memory lookup unavailable")
        return None

    def _save(self, scope, design, history, query, answer):
        now = time.time()
        with self._db() as db:
            db.execute(
                """
                INSERT INTO accepted (scope, design, history, query, answer, saved, used)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(scope, design, history, query) DO UPDATE SET
                    answer=excluded.answer, saved=excluded.saved, used=excluded.used
            """,
                (scope, design, history, query, json.dumps(answer), now, now),
            )
            db.execute(
                """
                DELETE FROM accepted WHERE id IN
                (SELECT id FROM accepted ORDER BY used DESC, id DESC LIMIT -1 OFFSET ?)
            """,
                (MAX_ENTRIES,),
            )

    async def save(
        self,
        message,
        history,
        source,
        result,
        *,
        scope="",
        character="figure",
        revisions=0,
        verification="",
    ):
        """Call after acceptance. Store the final editable source, never a runnable document or logs."""
        if (
            not self.enabled
            or not result
            or result.get("error")
            or not result.get("reply")
            or (result.get("runtime") or {}).get("errors")
        ):
            return False
        try:
            actions = result.get("actions", [])
            if valid_moves(actions) != actions:
                return False
            answer = {
                "reply": result["reply"][:4000],
                "actions": actions,
                "revisions": max(0, int(revisions)),
                "verification": verification[:300],
            }
            if "motion" in result:
                answer["motion"] = Motion.model_validate(result["motion"]).for_actions(
                    actions
                )
            if "canvas" in result:
                preview = result["canvas"]
                if preview is None:
                    answer["canvas"] = None
                else:
                    if any(check.get("errors") for check in preview.get("checks", [])):
                        return False
                    answer["canvas"] = Source.model_validate(
                        preview["source"]
                    ).model_dump()
            await asyncio.to_thread(
                self._save,
                _digest(scope),
                _design_key(source, character),
                _digest(history),
                message,
                answer,
            )
            return True
        except (sqlite3.Error, OSError, ValueError, TypeError, KeyError):
            logger.warning("Canvas memory save unavailable")
            return False

    def _clear(self, scope):
        with self._db() as db:
            db.execute("DELETE FROM accepted WHERE scope=?", (_digest(scope),))

    async def clear(self, *, scope=""):
        if self.path.is_file():
            await asyncio.to_thread(self._clear, scope)
