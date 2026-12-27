"""Structure-aware parents and semantic leaves using the index's MiniLM encoder."""

import re
from bisect import bisect_left

import numpy as np

MIN_TOKENS = 50
MAX_TOKENS = 220
BREAK_PERCENTILE = 95

# Blank lines survive extraction. Keep single line wraps inside sentences.
_BOUNDARY = re.compile(r"""(?<![.!?。！？])[.!?。！？]+["'”’)]*(?=\s|$)|\n{2,}""")
_ABBREVIATION = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|e\.g|i\.e|vs|Fig)\.$", re.IGNORECASE)
_HEADING = re.compile(r"(?m)(?=^ {0,3}#{1,6}[ \t]+)")


def _boundaries(text):
    for match in _BOUNDARY.finditer(text):
        if match.group().endswith(".") and _ABBREVIATION.search(
            text, max(0, match.start() - 8), match.end()
        ):
            continue
        yield match.end()


def parents(text):
    """Keep sections separate and prefer paragraph/sentence ends below the parent cap."""
    for section in re.split(_HEADING, text):
        section = section.strip()
        if not section:
            continue
        ends = list(_boundaries(section))
        paragraphs = [m.end() for m in re.finditer(r"\n{2,}", section)]
        words = [m.start() for m in re.finditer(r"\S{1,64}", section)]
        start = 0
        while start < len(section):
            limit = min(start + 6000, len(section))
            word = bisect_left(words, start) + 400
            if word < len(words):
                limit = min(limit, words[word])
            end = limit
            if limit < len(section):
                for breaks in (paragraphs, ends, words):
                    i = bisect_left(breaks, limit + 1)
                    # Avoid leaving a heading or short introduction on its own.
                    if i and breaks[i - 1] >= start + (limit - start) // 2:
                        end = breaks[i - 1]
                        break
            if passage := section[start:end].strip():
                yield passage
            start = end


def _semantic_breaks(text, offsets, edges, encode):
    """Compare adjacent sentences buffered with one neighbor on each side."""
    count = len(edges) - 1
    if count < 2 or len(offsets) < 2 * MIN_TOKENS:
        return set()
    windows = []
    for i in range(count):
        left, right = edges[i], edges[i + 1]
        # With only two sentences, buffering would make both windows identical.
        if count > 2:
            budget = max(0, MAX_TOKENS - (right - left))
            before = min(left - edges[max(0, i - 1)], budget // 2)
            right = min(edges[min(count, i + 2)], right + budget - before)
            left -= before
        right = min(right, left + MAX_TOKENS)
        windows.append(text[offsets[left][0] : offsets[right - 1][1]])
    # Index._encode returns L2-normalized vectors. Compare only neighbors, never
    # materialize an all-pairs similarity matrix.
    vectors = encode(windows)
    distances = 1 - np.einsum("ij,ij->i", vectors[:-1], vectors[1:])
    # A single distance has no distribution. Avoid splitting nearly identical
    # sentences on a rounding difference when there are just two.
    threshold = 0.35 if count == 2 else np.percentile(distances, BREAK_PERCENTILE)
    return {
        edge for edge, distance in zip(edges[1:-1], distances) if distance > max(1e-6, threshold)
    }


def leaves(parent, tokenizer, encode):
    """Slice the original text by WordPiece offsets so casing and punctuation survive."""
    offsets = tokenizer(
        parent,
        add_special_tokens=False,
        return_offsets_mapping=True,
        truncation=False,
        verbose=False,
    )["offset_mapping"]
    if not offsets:
        return
    starts = [a for a, _ in offsets]
    total = len(starts)
    paragraphs = {bisect_left(starts, m.end()) for m in re.finditer(r"\n{2,}", parent)}
    edges = sorted({0, total, *(bisect_left(starts, pos) for pos in _boundaries(parent))})
    topics = _semantic_breaks(parent, offsets, edges, encode)
    # Use whitespace for hard cuts wherever possible. Split inside a single
    # oversized word only when there is no suitable word or sentence boundary.
    words = [i for i in range(1, total) if starts[i] > offsets[i - 1][1]]
    starts[0] = 0
    starts.append(len(parent))
    first = 0
    while first < total:
        limit = min(first + MAX_TOKENS, total - MIN_TOKENS)
        eligible = [i for i in edges if first + MIN_TOKENS <= i <= limit]
        end = next((i for i in eligible if i in topics or i in paragraphs), None)
        if end is None:
            if total - first <= MAX_TOKENS:
                end = total
            elif eligible:
                end = eligible[-1]
            else:
                i = bisect_left(words, limit + 1)
                end = words[i - 1] if i and words[i - 1] >= first + MIN_TOKENS else limit
        yield parent[starts[first] : starts[end]].strip()
        first = end
