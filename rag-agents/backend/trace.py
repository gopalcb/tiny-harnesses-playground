"""Public details for the RAG workflow. Never forward provider events wholesale."""

import json
import re

from .agent_wrapper import INVENTORY, SHELL


def public_text(value: str) -> str:
    value = re.sub(r"(?is)<think>.*?(?:</think>|$)", "[omitted]", value)
    value = re.sub(r"(?i)\b[a-f0-9]{64}\b", "[redacted]", value)
    value = re.sub(
        r"""(?i)(\b(?:bearer|api[_-]?key|password|token|x-rag-session)\b["']?[\s:=]+)["']?[^\s"']+""",
        r"\1[redacted]",
        value,
    )
    return value


def tool_start(context, raw, number: int, elapsed: int) -> dict:
    info = {"name": raw.name, "state": "running", "call": number, "elapsedMs": elapsed}
    if raw.name != SHELL:
        info.update(context.tool_details("running", raw.name))
    # Only the accepted retrieval queries may be displayed, after validation.
    if raw.name in {SHELL, INVENTORY}:
        try:
            args = json.loads(raw.arguments)
        except (ValueError, TypeError, AttributeError):
            return info
        if isinstance(args, dict):
            if raw.name == SHELL and isinstance(args.get("command"), str):
                command = public_text(args["command"])
                # Preserve both the start and the final redirection / rag embed step.
                if len(command) > 6000:
                    info["commandTruncated"] = True
                    command = command[:5000] + "\n…\n" + command[-1000:]
                info["command"] = command
            if raw.name == INVENTORY and args.get("operation") in ("count", "list", "details"):
                info["operation"] = args["operation"]
    return info


def shell_result(output: str) -> dict:
    result = json.loads(output)
    info = {"state": "failed" if "error" in result else "completed"}
    for key in ("output", "written", "removed", "error"):
        if isinstance(result.get(key), str):
            info[key] = public_text(result[key])
    for key in ("durationMs", "truncated", "document"):
        if key in result:
            info[key] = result[key]
    return info
