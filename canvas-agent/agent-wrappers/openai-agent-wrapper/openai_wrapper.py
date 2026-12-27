"""Create SDK agents from YAML and run them through the desktop chat gateway."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from collections import deque
from collections.abc import Callable
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
from time import perf_counter
from uuid import UUID, uuid4

import httpx2 as httpx
from agents import (
    Agent,
    FunctionTool,
    ModelSettings,
    OpenAIChatCompletionsModel,
    RunConfig,
    Runner,
    RunResultStreaming,
    Tool,
)
from flask import current_app, has_app_context
from openai import AsyncOpenAI
from openai.types.responses import ResponseTextDeltaEvent

WRAPPERS = Path(__file__).resolve().parents[1]
LIBRARY = WRAPPERS.parent
DEFAULT_MAX_TURNS = 50
logger = logging.getLogger("custom_llm.openai_wrapper")


def create_agent(
    config_path: str | Path = WRAPPERS / "agent_config.yaml",
    *,
    member: str | None = None,
    name: str | None = None,
    instructions: str | None = None,
    tools: list[Tool] | None = None,
) -> Agent:
    """Override YAML defaults as needed. Configured tools are module:attribute references."""
    path = Path(config_path)
    if str(LIBRARY) not in sys.path:
        sys.path.insert(0, str(LIBRARY))

    from agent_configs import json_setting, read_agents, workspace_directory

    entries = read_agents(path.read_text(encoding="utf-8"))
    if member is None and len(entries) == 1:
        member = next(iter(entries))

    if member not in entries:
        raise ValueError("Select an agent using member= and its YAML key.")

    config = entries[member]
    settings = ModelSettings(**{"include_usage": True, **(config.get("model_settings") or {})})
    output = json_setting(config.get("output_format"), path.parent)

    if output is not None:
        settings.extra_body = {**(settings.extra_body or {}), "response_format": output}

    if tools is None:
        tools = []
        references = json_setting(config.get("tools"), path.parent)

        references = references or []

        for reference in references:
            if not isinstance(reference, str) or ":" not in reference:
                raise ValueError("Configured tools must use module:attribute references.")

            module, attribute = reference.split(":", 1)
            if module.startswith("agent-tools."):
                installed = LIBRARY / "llm-agent-workspace"
                workspace = (
                    Path(
                        os.environ.get("TOOL_AGENT_WORKSPACE")
                        or (
                            installed
                            if installed.is_dir()
                            else LIBRARY.parent / "llm-agent-workspace"
                        )
                    )
                    .expanduser()
                    .resolve()
                )
                if str(workspace.parent) not in sys.path:
                    sys.path.insert(0, str(workspace.parent))

                module = f"{workspace.name}.{module}"

            tools.append(getattr(import_module(module), attribute))

    agent = Agent(
        name=name if name is not None else config["name"],
        instructions=(
            instructions
            if instructions is not None
            else config.get(
                "instructions",
                config.get("metadata", {}).get("system_instructions", "")
            )
        ),
        model=config.get("model_key"),
        model_settings=settings,
        tools=tools,
    )

    catalog = current_app.config.get("SYSTEM_AGENT_DIR") if has_app_context() else None
    agent._desktop_full_permission = config.get("permission") == "full"
    agent._desktop_workspace = workspace_directory(config, path, catalog)
    agent._desktop_config_path = path.resolve()
    agent._desktop_member = member
    agent._desktop_max_turns = config.get("max_turns", DEFAULT_MAX_TURNS)
    agent._desktop_reasoning = config.get("reasoning")

    return agent


@contextmanager
def _desktop_context():
    for directory in (LIBRARY, LIBRARY / "app-server" / "flask"):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))

    if has_app_context():
        yield
        return

    from application import create_app
    from run_config import read_run_config

    volume = os.environ.get("STORAGE_DIR")
    if not volume:
        if LIBRARY.name == "lib.custom-llm-services":
            _, base = read_run_config(LIBRARY.parent / "run-config.yaml")
            base = base or Path(sys.prefix) / "custom-llm-services"
        else:
            base = LIBRARY

        volume = base / "volume"

    app = create_app(volume_dir=volume)
    try:
        with app.app_context():
            yield
    finally:
        app.extensions["close_manager"]()


class _ChatTransport(httpx.AsyncHTTPTransport):
    """Route each SDK turn, preserving its tool definitions, calls, and results."""

    def __init__(self, model, thread_id, reasoning=None, parameters=None, on_retry=None, usage=None):
        super().__init__()
        self.usage = usage
        self.model = model
        self.thread_id = thread_id
        self.reasoning = reasoning
        self.parameters = parameters or {}
        self.on_retry = on_retry

    async def handle_async_request(self, request):
        service = import_module("llm-chats-and-agents.chat_service")
        body = json.loads(await request.aread())
        messages = body.pop("messages")
        instruction = ""
        if (
            messages
            and messages[0].get("role") == "system"
            and isinstance(messages[0].get("content"), str)
        ):
            instruction = messages.pop(0)["content"]

        stream = body.pop("stream", False)
        body.pop("model", None)
        target = service.completion_target(
            service.CompletionRequest(
                self.model,
                messages,
                "agents",
                self.thread_id,
                instruction,
                {**body, **self.parameters},
                reasoning=self.reasoning,
            ),
            sdk_messages=True,
        )

        headers = {"Authorization": f"Bearer {target.api_key}"} if target.api_key else {}
        payload = {**target.payload, "stream": stream}
        for attempt in range(4):
            outgoing = httpx.Request(
                "POST", target.url, json=payload, headers=headers, extensions=request.extensions,
            )
            started = perf_counter()
            response = await super().handle_async_request(outgoing)

            logger.info(
                "Agent completion messages=%d status=%d attempt=%d elapsed_ms=%.1f",
                len(messages), response.status_code, attempt + 1, (perf_counter() - started) * 1000,
            )

            if response.is_success and self.usage is not None:
                self.usage.pending_limits.append(target.context_limit)
            if response.status_code != 429 or attempt == 3:
                return response

            delay = service.retry_after_seconds(response.headers.get("retry-after"))
            if delay is None:
                try:
                    await response.aread()
                    detail = response.json().get("error", {}).get("metadata", {})
                    delay = service.retry_after_seconds(str(detail.get("retry_after_seconds", "")))
                except (AttributeError, ValueError):
                    pass

            delay = delay or 2 ** (attempt + 1)
            await response.aclose()
            notice = f"Model request rate-limited (HTTP 429). Retrying in {delay}s ({attempt + 1}/3)."
            if self.on_retry:
                self.on_retry(notice)

            await asyncio.sleep(delay)
            # Retry only this model turn. Preserve the SDK's tool calls and their outputs.
            history = list(target.payload["messages"])
            context = f"The previous model request returned HTTP 429. The runtime waited {delay}s and resumed this turn."

            if history and history[0]["role"] in ("system", "developer"):
                history[0] = {**history[0], "content": history[0]["content"] + "\n\n" + context}
            else:
                history.insert(0, {"role": "system", "content": context})

            payload["messages"] = history


class RunTokenUsage:
    """Accumulate each completed model response once, including turns spent calling tools."""

    def __init__(self):
        self.pending_limits = deque()
        self.context_used = self.context_limit = None
        self.requests = 0
        self.reported = 0
        self.input = self.output = self.total = 0

    def record(self, usage):
        self.context_limit = self.pending_limits.popleft() if self.pending_limits else None
        self.context_used = usage.total_tokens if usage is not None else None
        self.requests += 1
        if usage is not None:
            self.reported += 1
            self.input += usage.input_tokens
            self.output += usage.output_tokens
            self.total += usage.total_tokens

    def snapshot(self):
        return {
            "requests": self.requests,
            "reported": self.reported,
            "input": self.input,
            "output": self.output,
            "contextUsed": self.context_used,
            "contextLimit": self.context_limit,
            "total": self.total
        }


def tool_output_text(item):
    output = item.to_input_item().get("output", "")
    return output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)


def estimated_output_tokens(text):
    return (len(text.encode("utf-8")) + 3) // 4


def _save_message(storage, thread_id, role, text, parent=None, *, failed=False, custom=None):
    identifier = str(uuid4())
    message = {
        "id": identifier,
        "role": role,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "content": [{"type": "text", "text": text}],
        "metadata": {"custom": custom or {}},
    }

    if role == "assistant":
        message["status"] = (
            {"type": "incomplete", "reason": "error"}
            if failed
            else {"type": "complete", "reason": "stop"}
        )
        message["metadata"].update(
            steps=[], unstable_annotations=[], unstable_data=[], unstable_state=None
        )
    else:
        message["attachments"] = []

    storage.save_message(thread_id, {"parentId": parent, "message": message})
    return identifier


def permission_checked_tool(tool, ask_permission):
    if not isinstance(tool, FunctionTool):
        raise ValueError("This tool type does not support per-call approval.")

    async def invoke(context, arguments):
        if ask_permission is None:
            return "Permission required. Open this agent in the Agents UI to approve tool requests."

        if not await ask_permission(tool.name, arguments):
            return "The user denied this tool call. It was not executed."

        return await tool.on_invoke_tool(context, arguments)

    return replace(tool, on_invoke_tool=invoke)


@asynccontextmanager
async def stream_agent(agent, messages, thread_id, *, max_turns=None, parameters=None, on_retry=None, ask_permission=None, usage=None):
    """Execute SDK tools in an existing conversation; the caller owns its history."""
    from agent_configs import MODEL_TIMEOUT_SECONDS

    transport = _ChatTransport(
        agent.model, thread_id, getattr(agent, "_desktop_reasoning", None), parameters, on_retry, usage
    )
    async with AsyncOpenAI(
        base_url="http://desktop.invalid/v1",
        api_key="local",
        max_retries=0,
        http_client=httpx.AsyncClient(transport=transport, timeout=MODEL_TIMEOUT_SECONDS),
    ) as client:
        model = OpenAIChatCompletionsModel(agent.model or "default_model", client)
        from agent_configs import prepare_workspace, workspace_directory

        directory = getattr(agent, "_desktop_workspace", None)
        if directory is None:
            directory = workspace_directory({"name": agent.name}, LIBRARY / "agent-wrappers/agent_config.yaml")

        prepare_workspace(directory)
        instructions = agent.instructions

        if isinstance(instructions, str) or instructions is None:
            instructions = (instructions or "") + f"\nAgent working directory: {directory}"

        tools = agent.tools
        if not getattr(agent, "_desktop_full_permission", False):
            tools = [permission_checked_tool(tool, ask_permission) for tool in tools]

        run = Runner.run_streamed(
            agent.clone(model=model, instructions=instructions, tools=tools),
            messages,
            context=directory,
            max_turns=getattr(agent, "_desktop_max_turns", DEFAULT_MAX_TURNS) if max_turns is None else max_turns,
            run_config=RunConfig(tracing_disabled=True),
        )
        try:
            yield run
        finally:
            if not run.is_complete:
                run.cancel()


async def run_agent(
    agent: Agent,
    prompt: str,
    *,
    max_turns: int | None = None,
    on_text: Callable[[str], None] | None = None,
) -> RunResultStreaming:
    """Run one conversation, save it in Agents, and return the SDK run result."""
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Supply a nonempty agent prompt.")

    with _desktop_context():
        from storage_apis import llm_storage

        local_id = str(uuid4())
        config_path = getattr(agent, "_desktop_config_path", None)
        if (
            config_path
            and config_path.name in {"agent.yaml", "agents.yaml"}
            and current_app.config.get("SYSTEM_AGENT_DIR")
        ):
            catalog = import_module("llm-chats-and-agents.agent_service").catalog
            for entry in catalog():
                if entry.path.resolve() == config_path and entry.member == agent._desktop_member:
                    local_id = f"system:{entry.key}:{local_id}"
                    break

        thread = UUID(llm_storage.create_thread(local_id, "agents", False, agent.model))
        llm_storage.update_thread(thread, title=agent.name[:100], automatic=True)
        user_id = _save_message(llm_storage, thread, "user", prompt)
        usage = RunTokenUsage()
        tool_counts = {}

        try:
            async with stream_agent(agent, prompt, str(thread), max_turns=max_turns, usage=usage) as run:
                async for event in run.stream_events():
                    if event.type == "raw_response_event" and event.data.type == "response.completed":
                        usage.record(event.data.response.usage)
                    elif event.type == "run_item_stream_event" and event.item.type == "tool_call_output_item":
                        tool_counts[event.item.call_id] = estimated_output_tokens(tool_output_text(event.item))

                    if (
                        on_text
                        and event.type == "raw_response_event"
                        and isinstance(event.data, ResponseTextDeltaEvent)
                    ):
                        on_text(event.data.delta)

        except (Exception, asyncio.CancelledError):
            _save_message(
                llm_storage, thread, "assistant", "Agent run failed.", user_id, failed=True,
                custom={"tokenUsage": usage.snapshot(), "toolOutputTokenEstimates": tool_counts}
            )
            raise

        _save_message(
            llm_storage, thread, "assistant", str(run.final_output), user_id,
            custom={"tokenUsage": usage.snapshot(), "toolOutputTokenEstimates": tool_counts}
        )
        return run
