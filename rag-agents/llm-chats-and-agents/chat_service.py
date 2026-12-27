"""Adapt the copied desktop wrapper's transport to the RAG model endpoint."""

from dataclasses import dataclass, field
from math import isfinite


@dataclass
class CompletionRequest:
    model: str
    messages: list[dict]
    mode: str
    thread_id: str
    instruction: str
    parameters: dict = field(repr=False)
    reasoning: bool | None = None


@dataclass
class CompletionTarget:
    url: str
    api_key: str = field(repr=False)
    payload: dict = field(repr=False)
    context_limit: int | None = None


def completion_target(
    request: CompletionRequest, *, sdk_messages: bool
) -> CompletionTarget:
    """Reuse the configured provider without desktop storage or a second history."""
    if not sdk_messages or request.mode != "agents":
        raise ValueError("Expected a wrapper agent request.")
    parameters = request.parameters.copy()
    client = parameters.pop("_rag_client")
    messages = list(request.messages)
    if request.instruction:
        messages.insert(0, {"role": "system", "content": request.instruction})
    return CompletionTarget(
        str(client.base_url.join("chat/completions")),
        client.api_key,
        {**parameters, "model": request.model, "messages": messages},
    )


def retry_after_seconds(value: str | None) -> float | None:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return min(seconds, 30) if isfinite(seconds) and seconds > 0 else None
