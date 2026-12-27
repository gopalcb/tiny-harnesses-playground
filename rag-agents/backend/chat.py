"""OpenAI-compatible model calls, grounded answer streaming and SSE formatting."""

import asyncio
import json
import os
import re
import shlex
import subprocess
import unicodedata
from pathlib import Path

from openai import APIConnectionError, AsyncOpenAI, NotFoundError, OpenAIError

# Keep the routing agent and the answer model on separate instruction sets.
_policy = Path(__file__).with_name("system_instructions.md").read_text(encoding="utf-8")
ROUTING, _, GROUND = _policy.partition("# Document assistant")
GROUND, _, INCLUSION = GROUND.partition("# Inclusion questions")
ROUTING, GROUND, INCLUSION = ROUTING.strip(), GROUND.strip(), INCLUSION.strip()
if not all((ROUTING, GROUND, INCLUSION)):
    raise ValueError(
        "system_instructions.md needs tool selection, document assistant and inclusion sections."
    )

# Only the tool-using router needs the repository guide. Read the trusted copy,
# never a session draft that happens to have the same name.
PROJECT_MAP = Path(__file__).resolve().parents[2] / "PROJECT_MAP.md"
ROUTING += "\n\n" + PROJECT_MAP.read_text(encoding="utf-8").strip()

NO_EVIDENCE = (
    "I couldn't find evidence for that in your uploaded documents. "
    "Try asking about a specific section or upload a document that covers the topic."
)


_TYPOGRAPHY = str.maketrans("‘’“”–—", "''\"\"--")
_INCLUSION_QUESTION = re.compile(
    r"\b(?:why|reason|purpose)\b.*\b(?:includ(?:e[ds]?|ing)|inclusion|list(?:s|ed|ing)?|"
    r"mention(?:s|ed|ing)?|add(?:s|ed|ing)?|put|present)\b",
    re.IGNORECASE | re.DOTALL,
)


def _quote_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).translate(_TYPOGRAPHY).split())


def supporting_source(line: str, sources: dict) -> str | None:
    """Check the private first line before relaying any answer text."""
    label, _, quote = _quote_text(line).partition("|")
    label = label.strip()
    quote = quote.strip()
    if quote.startswith('"') and quote.endswith('"'):
        quote = quote[1:-1].strip()
    if (
        label not in sources
        or not 1 <= len(quote) <= 200
        or not re.search(r"\w", quote)
    ):
        return None
    passage = _quote_text(sources[label]["text"])
    # The model often ends a copied fragment with a period in place of a PDF
    # line break or a continuing sentence. Keep every word and number intact.
    if quote.endswith((".", ",", ";", ":")):
        quote = quote[:-1]
    # Don't allow a truncated word or a number such as 9 in place of 9.5.
    left = r"(?<!\w)" if quote[0].isalnum() else ""
    right = r"(?!\w)" if quote[-1].isalnum() else ""
    if quote[-1].isdigit():
        right += r"(?![.,]\d)"
    return label if re.search(left + re.escape(quote) + right, passage) else None


def messages(instructions, data):
    return [
        {"role": "system", "content": instructions},
        {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
    ]


def event(**data):
    return (
        "data: " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n\n"
    )


def mlx_model_name(port: int | None) -> str | None:
    """Read only the MLX listener's model name. /v1/models lists the entire cache."""
    if not port or not hasattr(os, "getuid"):
        return None
    try:
        pid = subprocess.check_output(
            [
                "lsof",
                "-nP",
                "-a",
                "-t",
                "-u",
                str(os.getuid()),
                f"-iTCP:{port}",
                "-sTCP:LISTEN",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=0.6,
        ).strip()
        if not pid.isdecimal():
            return None
        command = subprocess.check_output(
            ["ps", "-ww", "-p", pid, "-o", "command="],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=0.6,
        )
        args = iter(shlex.split(command))
        if not any(Path(arg).name == "mlx_lm.server" for arg in args):
            return None
        for arg in args:
            flag, equal, value = arg.partition("=")
            if flag == "--model":
                path = Path(value if equal else next(args, ""))
                # A local Hugging Face snapshot ends in a revision hash.
                name = next(
                    (
                        part.split("--", 2)[-1]
                        for part in path.parts
                        if part.startswith("models--")
                    ),
                    path.name,
                )
                return name if re.fullmatch(r"[\w][\w.+-]{0,127}", name) else None
    except (OSError, subprocess.SubprocessError, ValueError):
        pass  # The status remains usable when process discovery is unavailable.
    return None


class Chat:
    def __init__(self, client: AsyncOpenAI, model: str):
        self.client = client
        self.model = model
        # Match the local MLX manager's non-reasoning chat setting. Other
        # OpenAI-compatible services may reject these optional template fields.
        self.options = (
            {}
            if os.getenv("RAG_LLM_URL")
            else {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}}
        )
        if os.getenv("OLLAMA_NO_THINK") == "1":
            self.options = {"extra_body": {"reasoning_effort": "none"}}

    async def status(self) -> str:
        """Probe the chat provider without sending prompts or generating tokens."""
        base = self.client.base_url
        try:
            async with asyncio.timeout(3):
                # MLX reports generator health here. Its model list includes
                # cached weights and may omit the default_model alias.
                if (
                    base.host in {"127.0.0.1", "localhost", "::1"}
                    and base.path == "/v1/"
                ):
                    try:
                        health = await self.client.get(
                            str(base.join("/health")), cast_to=object
                        )
                    except NotFoundError:
                        health = None
                    if isinstance(health, dict) and "status" in health:
                        if health["status"] in ("unavailable", "error"):
                            return "unavailable"
                        if health["status"] == "ok" and self.model == "default_model":
                            return "running"

                # Other compatible providers can confirm connectivity and
                # availability in their catalog, but not generation readiness.
                page = await self.client.models.list()
                ids = {
                    item.id
                    for item in page.data
                    if isinstance(item.id, str) and item.id
                }
                if self.model in ids or (self.model == "default_model" and ids):
                    return "connected"
                return "unavailable"
        except (APIConnectionError, TimeoutError):
            return "offline"
        except (OpenAIError, ValueError, AttributeError, TypeError):
            return "unavailable"

    async def answer(self, question, history, passages):
        sources = {f"C{i}": p for i, p in enumerate(passages, 1)}
        data = {
            "evidence": {key: p["text"] for key, p in sources.items()},
            "history": history,
            "question": question,
        }
        if _INCLUSION_QUESTION.search(question):
            data["response_format"] = INCLUSION
        stream = await self.client.chat.completions.create(
            model=self.model,
            messages=messages(GROUND, data),
            max_tokens=1024,
            temperature=0,
            stream=True,
            **self.options,
        )
        cited = {}
        support = None
        pending, finish, has_text = "", None, False

        def citation(label):
            if label not in sources:
                return ""
            p = sources[label]
            cited[label] = {
                "id": label,
                "name": p["name"],
                "chunk": p["chunk"],
                "excerpt": p["text"],
            }
            return f"[{label}]"

        # Carry a partial citation over token boundaries. Only relay answer text,
        # never reasoning, tool calls, raw provider errors or unverified source IDs.
        async with stream:
            async for packet in stream:
                if not packet.choices:
                    continue
                choice = packet.choices[0]
                finish = choice.finish_reason or finish
                pending += choice.delta.content or ""
                if support is None:
                    # Buffer just the evidence line, which may span several deltas.
                    pending = pending.lstrip()
                    line, newline, rest = pending.partition("\n")
                    if not newline and len(line) <= 220 and finish is None:
                        continue
                    support = supporting_source(line, sources) if newline else None
                    if support is None:
                        if finish not in (None, "stop"):
                            break
                        yield event(token=NO_EVIDENCE)
                        yield event(sources=[])
                        return
                    pending = rest
                partial = re.search(r"\[(?:C\d{0,8})?\Z", pending)
                end = partial.start() if partial else len(pending)
                token = re.sub(r"\[(C\d+)\]", lambda m: citation(m[1]), pending[:end])
                pending = pending[end:]
                if token:
                    has_text |= bool(token.strip())
                    yield event(token=token)
        if finish != "stop" or not has_text:
            yield event(
                error="The model did not finish its answer. Try a narrower question."
            )
            return
        if pending:
            yield event(token=pending)
        if not cited:
            yield event(token="\n\n" + citation(support))
        yield event(sources=list(cited.values()))
