"""Stream model replies and run document retrieval when the model requests it."""

import asyncio
import json
import logging
from contextlib import aclosing
from time import perf_counter
from uuid import uuid4

from agent_configs import MODEL_TIMEOUT_SECONDS

from .agent_wrapper import (
    INVENTORY,
    SHELL,
    TOOL_NAME,
    TOOL_STATUS,
    RetrievalContext,
    allow_tool,
    create_router,
    wrapper,
)
from .chat import NO_EVIDENCE, Chat, event
from .guards import validate_prompt
from .index import Index
from .trace import shell_result, tool_start

logger = logging.getLogger("custom_llm.rag")


class RagAgent:
    def __init__(self, index: Index, chat: Chat, top_k: int, top_n: int):
        if not 1 <= top_n <= top_k <= 100 or top_n > 8:
            raise ValueError("Require 1 <= top_n <= top_k <= 100 and top_n <= 8.")
        self.index = index
        self.chat = chat
        self.top_k = top_k
        self.top_n = top_n

    def stream(self, workspace: str, question: str, history: list[str]):
        # Validate before returning HTTP headers. Let the model interpret every turn.
        question = validate_prompt(question)
        history = [validate_prompt(q)[-600:] for q in history]
        context = RetrievalContext(
            self.index, workspace, question, self.top_k, self.top_n
        )
        return self._events(context, history)

    async def _events(self, context, history):
        start = perf_counter()
        stage = "routing"
        pending = {}
        calls = 0
        try:
            yield event(status="Checking your question…")
            message = json.dumps(
                {"history": history, "question": context.question}, ensure_ascii=False
            )
            has_text = False
            async with (
                asyncio.timeout(MODEL_TIMEOUT_SECONDS),
                wrapper.stream_agent(
                    create_router(self.chat, context),
                    message,
                    uuid4().hex,
                    parameters={"_rag_client": self.chat.client},
                    ask_permission=allow_tool,
                ) as run,
            ):
                async for item in run.stream_events():
                    if item.type == "raw_response_event" and not pending:
                        # Only public assistant text, never reasoning or tool arguments.
                        if item.data.type == "response.output_text.delta":
                            token = item.data.delta
                            has_text |= bool(token.strip())
                            yield event(token=token)
                    elif (
                        item.type == "run_item_stream_event"
                        and item.name == "tool_called"
                        and item.item.raw_item.name in TOOL_STATUS
                    ):
                        raw = item.item.raw_item
                        stage = raw.name
                        calls += 1
                        started = tool_start(context, raw, calls, round((perf_counter() - start) * 1000))
                        pending[getattr(raw, "call_id", None)] = started
                        has_text = False
                        yield event(status=TOOL_STATUS[stage])
                        yield event(tool=started)
                    elif (
                        item.type == "run_item_stream_event"
                        and item.item.type == "tool_call_output_item"
                        and item.item.call_id in pending
                    ):
                        started = pending[item.item.call_id]
                        name = started["name"]
                        if name == TOOL_NAME:
                            # Search completes when the SDK stops at rag_retrieval.
                            continue
                        if name == SHELL:
                            result = shell_result(item.item.output)
                            if "document" in result:
                                logger.info("Shell embedded document (chunks=%d)", result["document"]["chunks"])
                        else:
                            result = context.tool_details("completed", name)
                        yield event(tool={**started, **result})
                        del pending[item.item.call_id]
                        if not pending:
                            stage = "routing"
                            yield event(status="Writing the answer…")
            if context.called:
                for started in pending.values():
                    if started["name"] == TOOL_NAME:
                        yield event(tool={**started, **context.tool_details("completed")})
                pending.clear()
                stage = "generation"
                if context.catalog is not None:
                    count = context.catalog["count"]
                    summary = f"You uploaded {count} document{'s' if count != 1 else ''} in this session."
                    if context.inventory_operation in {"list", "details"}:
                        summary += "".join(
                            "\n- " + doc["name"] for doc in context.catalog["documents"]
                        )
                    yield event(token=summary + "\n\n")
            if not context.called:
                if has_text:
                    yield event(sources=[])
                else:
                    yield event(
                        error="The model returned an empty answer. Please retry."
                    )
            elif not context.passages:
                yield event(token=NO_EVIDENCE)
                yield event(sources=[])
            else:
                stage = "generation"
                yield event(status="Writing the answer…")
                async with asyncio.timeout(MODEL_TIMEOUT_SECONDS):
                    # The file inventory was already answered above. Ground just
                    # the remaining content question in the matching passages.
                    question = (
                        context.queries[0]
                        if context.catalog is not None and context.queries
                        else context.question
                    )
                    answer = self.chat.answer(question, history, context.passages)
                    async with aclosing(answer) as stream:
                        async for frame in stream:
                            yield frame
        except Exception as exc:  # noqa: BLE001 - never relay private provider errors.
            logger.warning("RAG %s failed (%s)", stage, type(exc).__name__)
            messages = {
                INVENTORY: "Could not check the uploaded files. Please retry.",
                TOOL_NAME: "Search failed. Check the embedding and reranking models and retry.",
                SHELL: "The project action failed. Check the service and retry.",
            }
            for started in pending.values():
                name = started["name"]
                details = {} if name == SHELL else context.tool_details("failed", name)
                yield event(tool={**started, **details, "state": "failed", "error": messages[name]})
            yield event(error=messages.get(
                stage, "The chat model is unavailable or the connection was interrupted. Check the model server and retry."
            ))
        finally:
            logger.info(
                "Chat stream closed (elapsed_ms=%.1f)", (perf_counter() - start) * 1000
            )
        yield "data: [DONE]\n\n"
