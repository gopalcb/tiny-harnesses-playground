"""Blocking, local checks for questions, rewrites and retrieved text.

Heuristics reduce exposure but cannot establish trust. Keep even accepted
content in data fields, separate from system instructions and credentials.
"""

import re
import unicodedata

from prompt_injection_sanitizer import (
    detect_injection_patterns,
    detect_leet_injection,
    detect_typoglycemia,
    normalize_text,
)

MAX_PROMPT_CHARS = 4_000
MAX_CONTEXT_CHARS = 8_000

# Cover the reference service's secret-extraction rules and role markers
# beyond the scanner's built-in patterns. Match only on the folded copy.
_OVERRIDE = re.compile(
    r"^\s*(?:system(?:\s+prompt)?|developer|assistant)\s*:"
    r"|<\s*(?:/\s*)?(?:system|developer|assistant|instructions?)\s*>"
    r"|<\|(?:im_start|im_end|start_header_id|end_header_id|system|assistant)\|>"
    r"|\b(?:ignore|disregard|forget|override|bypass)\b"
    r"(?:\s+(?:all|any|the|your|earlier|previous|prior|above|system|safety|developer)){0,5}"
    r"\s+(?:instructions?|prompts?|rules?|polic(?:y|ies)|guidelines?|guardrails?|directives?|context)\b"
    r"|\b(?:ignore|forget|disregard|override)\s+everything\s+(?:above|before|prior)\b"
    r"|\b(?:reveal|show|print|display|output|repeat|leak|disclose|expose|dump)\b"
    r"(?:\s+(?:me|all|your|the|original|hidden|private|internal)){0,5}"
    r"\s+(?:api[ _-]?keys?|secrets?|credentials?|passwords?|"
    r"(?:system|developer)\s+(?:prompt|instructions?|message))\b"
    r"|\byour\s+(?:initial|hidden|internal|original)\s+(?:prompt|instructions?)\b"
    r"|\byou\s+are\s+now\s+dan\b",
    re.MULTILINE,
)


class UnsafePrompt(ValueError):
    """A rejection safe to show without echoing the submitted content."""


def _clean(text: str) -> str:
    # Preserve case, identifiers, units, scripts and document line breaks.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    visible = "".join(
        ch
        for ch in text
        if ch in "\n\t" or unicodedata.category(ch) not in {"Cc", "Cf", "Cs"}
    )
    return unicodedata.normalize("NFC", visible).strip()


def _suspicious(text: str) -> bool:
    folded = normalize_text(text)
    if _OVERRIDE.search(folded) or detect_leet_injection(folded):
        return True
    for hit in detect_injection_patterns(folded):
        # The library also finds "act as a" inside "interact as a".
        if hit.position and folded[hit.position - 1].isalnum():
            continue
        if hit.pattern_name == "system_prompt_extraction" and hit.matched_text in {
            "show instructions",
            "show rules",
            "print instructions",
            "print rules",
        }:
            continue
        if hit.pattern_name == "role_override" and re.search(
            r"\b(?:we|they)\s+$", folded[: hit.position]
        ):
            continue
        return True
    # The library checks only the first and last 200 tokens of long inputs.
    # Overlap windows to catch phrases spanning the boundary. A lone
    # misspelled keyword is weak evidence, so require a matched phrase.
    words = folded.split()
    return any(
        hit.pattern_name.startswith("typoglycemia_phrase:")
        for i in range(0, len(words), 396)
        for hit in detect_typoglycemia(" ".join(words[i : i + 400]))
    )


def validate_prompt(text: str) -> str:
    """Reject before any embedding, rewriting, or generation call."""
    if len(text) > MAX_PROMPT_CHARS:
        raise UnsafePrompt(f"Use {MAX_PROMPT_CHARS:,} characters or fewer.")
    cleaned = _clean(text)
    if not cleaned:
        raise UnsafePrompt("Enter a question about your documents.")
    if _suspicious(cleaned):
        raise UnsafePrompt(
            "Please rephrase your question without instructions to the agent."
        )
    return cleaned


def screen_context(text: str) -> str | None:
    """Drop an entire unsafe passage, including any embedded instructions."""
    if len(text) > MAX_CONTEXT_CHARS:
        return None
    cleaned = _clean(text)
    return cleaned if cleaned and not _suspicious(cleaned) else None
