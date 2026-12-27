"""Public event stream for a turn. Never serialize requests, model text or SDK contexts."""

import json
import re
from time import perf_counter

from agents import RunHooks


def _public(value):
    # Apply the same filter to tool arguments, drafts and browser diagnostics.
    if isinstance(value, dict):
        return {key: _public(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_public(item) for item in value]
    if not isinstance(value, str):
        return value
    value = re.sub(r"(?is)<think>.*?(?:</think>|$)", "[omitted]", value)
    return re.sub(
        r"(?i)(\b(?:bearer|api[_-]?key|password|token)\b[\s:=]+)\S+",
        r"\1[redacted]",
        value[:30000],
    )


def _milliseconds(start):
    return round((perf_counter() - start) * 1000)


class TurnTrace(RunHooks):
    """One clock across cache lookup, SDK passes, tools and browser checks."""

    def __init__(self, emit=None):
        self.emit = emit
        self.start = perf_counter()
        self.pass_number = 0
        self.tools = {}

    def __call__(self, kind, title, data=None):
        if not self.emit:
            return
        event = {"kind": kind, "title": title, "elapsed_ms": _milliseconds(self.start)}
        if data is not None:
            event["data"] = _public(data)
        self.emit(event)

    async def on_llm_start(self, context, agent, system_prompt, input_items):
        self.model_start = perf_counter()
        self.pass_number += 1
        review = self.pass_number > 1
        self(
            "reflection" if review else "model",
            "Reviewing results" if review else "Planning the response",
            {"pass": self.pass_number, "model": agent.model.model},
        )

    async def on_llm_end(self, context, agent, response):
        usage = response.usage
        self(
            "model",
            f"Model pass {self.pass_number} finished",
            {
                "duration_ms": _milliseconds(self.model_start),
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
            },
        )

    async def on_tool_start(self, context, agent, tool):
        self.tools[context.tool_call_id] = perf_counter()
        try:
            raw = json.loads(context.tool_arguments)
            # Expose only declared string inputs. Omit extras and SDK metadata.
            arguments = {
                key: value
                for key, value in raw.items()
                if key in tool.params_json_schema["properties"]
                and isinstance(value, str)
            }
        except (ValueError, TypeError, AttributeError):
            arguments = "Invalid tool arguments"
        self(
            "tool", f"Calling {tool.name}", {"name": tool.name, "arguments": arguments}
        )

    async def on_tool_end(self, context, agent, tool, result):
        start = self.tools.pop(context.tool_call_id, self.start)
        self(
            "result",
            f"{tool.name} returned",
            {
                "name": tool.name,
                "output": str(result),
                "duration_ms": _milliseconds(start),
            },
        )
