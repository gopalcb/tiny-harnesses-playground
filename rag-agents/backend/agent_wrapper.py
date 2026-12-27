"""Bind each wrapped agent run to one session and its project and document tools."""

import json
import re
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from time import perf_counter
from typing import Literal

from agents import Agent, function_tool
from starlette.concurrency import run_in_threadpool

from .chat import ROUTING, Chat
from .index import Index
from .ingestion import UploadError
from .project import Project, ProjectError
from .retrieval_cli import inventory, retrieve

wrapper = import_module("agent-wrappers.openai-agent-wrapper.openai_wrapper")
CONFIG = Path(__file__).resolve().parents[1] / "agent-wrappers/rag.yaml"
TOOL_NAME = "rag_retrieval"
INVENTORY = "document_inventory"
SHELL = "shell"
TOOL_STATUS = {
    TOOL_NAME: "Searching and reranking passages…",
    INVENTORY: "Checking uploaded files…",
    SHELL: "Running a project command…",
}


@dataclass
class RetrievalContext:
    index: Index
    workspace: str
    question: str
    top_k: int
    top_n: int
    called: bool = False
    passages: list[dict] | None = None
    queries: list[str] | None = None
    duration_ms: int | None = None

    catalog: dict | None = None
    inventory_ms: int | None = None
    inventory_operation: str | None = None

    def tool_details(self, state: str, name: str = TOOL_NAME) -> dict:
        """Only expose validated inputs and result references to the chat UI."""
        if name == INVENTORY:
            info = {"name": name, "state": state}
            if state != "running":
                info["durationMs"] = self.inventory_ms
            if state == "completed":
                info["count"] = self.catalog["count"]
                info["files"] = [doc["name"] for doc in self.catalog["documents"]]
            return info
        details = {
            "name": TOOL_NAME,
            "state": state,
            "topK": self.top_k,
            "topN": self.top_n,
            "queries": self.queries or [],
        }
        if state != "running":
            details["durationMs"] = self.duration_ms
        if state == "completed":
            details["results"] = [
                {"id": f"C{i}", "name": p["name"], "chunk": p["chunk"]}
                for i, p in enumerate(self.passages or [], 1)
            ]
        return details


async def allow_tool(name: str, arguments: str) -> bool:
    return name in TOOL_STATUS


def retrieval_tool(request: RetrievalContext):
    # stream_agent reserves the SDK context for its own workspace Path.
    # A fresh closure keeps simultaneous browser requests completely separate.
    @function_tool(name_override=TOOL_NAME, failure_error_function=None)
    async def rag_retrieval(query: str) -> str:
        """Search all uploads for facts, summaries and answers directly using a standalone query."""
        if request.called:
            return "Retrieval already requested."
        request.called = True
        started = perf_counter()
        try:
            request.passages = await retrieve(request, query)
        finally:
            request.duration_ms = round((perf_counter() - started) * 1000)
        return f"Retrieved {len(request.passages)} passages."

    return rag_retrieval


def inventory_tool(request: RetrievalContext):
    @function_tool(
        name_override=INVENTORY,
        failure_error_function=None,
        is_enabled=lambda ctx, agent: request.inventory_operation is None,
    )
    async def document_inventory(operation: Literal["count", "list", "details"]) -> str:
        """Use only for explicit requests for file counts, filenames, sizes or chunk counts."""
        if request.inventory_operation is not None:
            return "Inventory already requested."
        request.inventory_operation = operation
        started = perf_counter()
        try:
            request.catalog = await inventory(request)
        finally:
            request.inventory_ms = round((perf_counter() - started) * 1000)
        data = {"count": request.catalog["count"]}
        if operation == "list":
            data["filenames"] = [doc["name"] for doc in request.catalog["documents"]]
        elif operation == "details":
            data["documents"] = request.catalog["documents"]
        return json.dumps(
            {
                **data,
                "scope": "File metadata only. For any content question still pending, call rag_retrieval now.",
            },
            ensure_ascii=False,
        )

    return document_inventory


def shell_tool(request: RetrievalContext):
    @function_tool(name_override=SHELL, failure_error_function=None)
    async def shell(command: str) -> str:
        """Run a project shell command at gopalcb.github.io-local. To create and
        upload a sample, use echo 'Sample text' > sample.md && rag embed sample.md.
        To embed an existing file, use rag embed PATH. See PROJECT_MAP.md.
        """
        started = perf_counter()

        def run():
            return Project(request.index, request.workspace).shell(command)

        try:
            result = await run_in_threadpool(run)
        except (UploadError, ProjectError) as exc:
            result = {"error": str(exc)}
        if "document" in result:
            # An earlier inventory snapshot is no longer authoritative.
            request.catalog = request.inventory_operation = None
        return json.dumps(
            {"name": SHELL, "durationMs": round((perf_counter() - started) * 1000), **result},
            ensure_ascii=False,
        )

    return shell


def wants_shell(question: str) -> bool:
    """Require a first shell call for explicit document actions, leaving questions automatic."""
    text = question.casefold()
    if re.search(r"\b(no|not|never|without|don['’]t|how|why|explain)\b", text):
        return False
    return bool(
        re.match(
            r"^(?:(?:can|could|would|will) you )?(?:please )?"
            r"(?:generate|create|write|make|upload|embed|index|use (?:the )?shell)\b",
            text,
        )
        and re.search(r"\b(upload|embed|index|shell)\b", text)
    )


def create_router(chat: Chat, request: RetrievalContext) -> Agent:
    agent = wrapper.create_agent(
        CONFIG, tools=[retrieval_tool(request), inventory_tool(request), shell_tool(request)]
    )
    # A callable keeps the desktop working-directory hint out of model inputs.
    agent.instructions = lambda ctx, agent: ROUTING
    # The SDK resets tool choice after the first call so the model can finish.
    if wants_shell(request.question):
        agent.model_settings.tool_choice = SHELL
    agent.model = chat.model
    agent.model_settings.extra_body = chat.options.get("extra_body")
    agent.tool_use_behavior = {"stop_at_tool_names": [TOOL_NAME]}
    return agent
