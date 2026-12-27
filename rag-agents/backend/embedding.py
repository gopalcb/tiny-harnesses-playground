"""One encoder for semantic boundaries, document leaves and search queries."""

import re
from collections import Counter
from functools import cached_property
from hashlib import blake2s
from math import log1p

import numpy as np

from .ingestion import split
from .semantic import leaves as semantic_leaves


def terms(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def _hashed_vectors(texts: list[str]) -> np.ndarray:
    """Offline term vectors, with a stable hash across process restarts."""
    result = np.zeros((len(texts), 1024), dtype=np.float32)
    for row, text in zip(result, texts):
        for term, count in Counter(terms(text) or [text]).items():
            digest = blake2s(term.encode(), digest_size=4).digest()
            row[int.from_bytes(digest) % len(row)] += log1p(count)
    return result


class EmbeddingService:
    def __init__(self, *, lightweight: bool = False, chunking: str | None = None):
        self.lightweight = lightweight
        self.chunking = chunking or ("fixed" if lightweight else "semantic")
        if self.chunking not in {"semantic", "fixed"}:
            raise ValueError("RAG_CHUNKING must be semantic or fixed.")
        if lightweight and self.chunking == "semantic":
            raise ValueError("Semantic chunking needs MiniLM. Unset RAG_LIGHTWEIGHT or use fixed.")

    @property
    def chunker(self) -> str:
        return f"{self.chunking}-v1"

    @cached_property
    def _encoder(self):
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

    def encode(self, texts):
        if self.lightweight:
            return _hashed_vectors(texts)
        return self._encoder.encode(texts, normalize_embeddings=True, show_progress_bar=False)

    def _semantic_leaves(self, parent):
        return semantic_leaves(parent, self._encoder.tokenizer, self.encode)

    def chunks(self, name: str, data: bytes) -> list[tuple[str, str]]:
        splitter = self._semantic_leaves if self.chunking == "semantic" else None
        return split(name, data, semantic_splitter=splitter)
