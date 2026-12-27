"""Hybrid retrieval, cross-encoder reranking and parent context expansion."""

import itertools
from collections import Counter
from functools import cached_property
from math import log1p

from .chromadb import ChromaStore
from .embedding import EmbeddingService, terms
from .guards import screen_context


def _bm25(query: str, documents: dict) -> list[str]:
    query_terms = set(terms(query))
    frequencies = Counter()
    for counts in documents.values():
        frequencies.update(query_terms.intersection(counts))
    n = len(documents)
    avg = max(1, sum(c.total() for c in documents.values()) / n)
    scores = {}
    for key, counts in documents.items():
        norm = 1.5 * (0.25 + 0.75 * counts.total() / avg)
        score = sum(
            log1p((n - frequencies[t] + 0.5) / (frequencies[t] + 0.5))
            * 2.5
            * counts[t]
            / (counts[t] + norm)
            for t in query_terms.intersection(counts)
        )
        if score:
            scores[key] = score
    return sorted(scores, key=scores.get, reverse=True)


def _phrase_score(query: str, leaf: str) -> int:
    q, d = terms(query), terms(leaf)
    shared_pairs = set(itertools.pairwise(q)).intersection(itertools.pairwise(d))
    return len(set(q).intersection(d)) + 2 * len(shared_pairs)


class Retriever:
    def __init__(self, store: ChromaStore, embeddings: EmbeddingService):
        self.store = store
        self.embeddings = embeddings

    @cached_property
    def _reranker(self):
        from sentence_transformers import CrossEncoder

        return CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")

    def search(self, workspace: str, queries: list[str], top_k: int, top_n: int) -> list[dict]:
        if not queries or not 1 <= top_n <= top_k:
            raise ValueError("Provide a search query and valid retrieval limits.")
        reader = self.store.active(workspace)
        if reader is None:
            return []
        docs = reader.documents()
        if not docs:
            return []
        counts = {key: Counter(terms(text)) for key, text in docs.items()}
        dense = reader.neighbors(self.embeddings.encode(queries), min(top_k, len(docs)))
        # Reciprocal rank fusion across both retrieval methods and query variants.
        scores = Counter()
        for query, neighbors in zip(queries, dense):
            for ranking in (neighbors, _bm25(query, counts)[:top_k]):
                for rank, key in enumerate(ranking, 1):
                    scores[key] += 1 / (60 + rank)
        keys = [key for key, _ in scores.most_common(top_k)]
        pairs = [(queries[0], docs[key]) for key in keys]
        ranks = (
            [_phrase_score(*p) for p in pairs]
            if self.embeddings.lightweight
            else self._reranker.predict(pairs, show_progress_bar=False)
        )
        ordered = sorted(zip(keys, ranks), key=lambda pair: pair[1], reverse=True)
        metadata = reader.metadata(keys)

        # Expand to distinct persistent parent passages and keep the matching leaf's provenance.
        seen, results = set(), []
        for key, _ in ordered:
            meta = metadata[key]
            if meta["parent"] in seen:
                continue
            seen.add(meta["parent"])
            text = screen_context(meta["parent"])
            if text and screen_context(meta["name"]):
                results.append({"name": meta["name"], "text": text, "chunk": meta["chunk"]})
            if len(results) == top_n:
                break
        return results
