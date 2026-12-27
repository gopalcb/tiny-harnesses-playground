"""Orchestrate a model turn, its evaluated revisions and accepted-answer memory."""

import asyncio
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx2 as httpx
from agents import AgentsException
from openai import OpenAIError

from agent_configs import MODEL_TIMEOUT_SECONDS

from .agent_wrapper import CanvasRun
from .canvas import Motion, valid_moves
from .chat import Chat
from .preview import Source, Viewport

logger = logging.getLogger("custom_llm.canvas")


def error(text):
    return {"reply": text, "actions": [], "error": True}


def accepted(run, reply, actions):
    result = {"reply": reply, "actions": actions}
    if run.motion_plan:
        result["motion"] = run.motion_plan
    if run.reset or run.preview:
        result["canvas"] = run.preview
    if run.calls:
        result["tools"] = run.calls
    if run.browser_report:
        result["runtime"] = run.browser_report
    return result


async def replay(run, hit):
    """Never reuse an old document or browser result, even on an exact match."""
    actions = valid_moves(hit["actions"])
    if actions != hit["actions"]:
        return None
    plan = Motion.model_validate(hit["motion"]) if "motion" in hit else None
    if "canvas" in hit:
        reset = hit["canvas"] is None
        draft = run.initial if reset else Source.model_validate(hit["canvas"])
        await run.render(draft, reset=reset)
    if not run.failure and (actions or plan):
        await run.motion(actions, plan)
    if not run.failure:
        return {**accepted(run, hit["reply"], actions), "memory": "exact"}
    return None


async def respond(
    message: str,
    history: list[dict],
    chat: Chat | None,
    viewport: Viewport,
    source: Source | None,
    progress=None,
    *,
    browser=None,
    trace=None,
    state=None,
    reduced_motion=False,
    memory=None,
    scope="",
):
    """A failed check leaves the visible design and accepted-answer store intact."""
    with TemporaryDirectory(prefix="canvas-") as tmp:
        run = CanvasRun(
            Path(tmp),
            viewport,
            source,
            progress,
            browser=browser,
            trace=trace,
            state=state,
            reduced_motion=reduced_motion,
        )
        # Different viewports, motion settings or conversation histories can use
        # an example, but never receive a verbatim replay for another context.
        context = [
            *history,
            {
                "viewport": viewport.model_dump(),
                "state": run.state.model_dump(),
                "reduced_motion": reduced_motion,
                "model": chat.model if chat else None,
            },
        ]
        run.trace(
            "context",
            "Canvas state received",
            {
                **context[-1],
                "history_messages": len(history),
                "renderer": "live canvas" if browser else "offline",
                "current": run.draft.model_dump(),
            },
        )
        cache_key = {"scope": scope, "character": run.state.character}
        hit = None
        if memory and memory.enabled:
            run.latest_dance = lambda: memory.latest_dance(scope)
            run.progress("Checking saved answers…")
            run.trace("cache", "Searching saved answers")
            hit = await memory.lookup(message, context, source, **cache_key)
            if hit:
                if "dance" in hit["actions"]:
                    # Keep the previous arrangement in context, never replay its score.
                    hit["exact"] = False
                    run.trace(
                        "cache", "Using the saved dance as a reference for a new mix"
                    )
                run.trace(
                    "cache",
                    "Exact match" if hit["exact"] else "Related example",
                    {k: hit[k] for k in ("score", "uses", "revisions") if k in hit},
                )
            else:
                run.trace("cache", "No matching answer")
        else:
            run.trace("cache", "Memory disabled")
        try:
            async with asyncio.timeout(MODEL_TIMEOUT_SECONDS):
                if hit and hit["exact"]:
                    run.progress("Rechecking the saved answer…")
                    run.trace("validation", "Rechecking the saved result")
                    result = await replay(run, hit)
                    if result:
                        return result
                    if run.unavailable:
                        return error(run.failure)
                    hit["failed_recheck"] = run.last_report
                if not chat:
                    return error(
                        "The local model is disabled. The canvas is unchanged."
                    )
                run.progress("Planning with the current canvas…")
                answer = await chat.answer(run, message, history, hit)
        except (
            OpenAIError,
            AgentsException,
            TimeoutError,
            httpx.HTTPError,
            ValueError,
            TypeError,
        ) as exc:
            logger.warning(
                "Agent stopped kind=%s attempts=%d", type(exc).__name__, run.attempts
            )
            run.trace("error", "Agent run failed", {"type": type(exc).__name__})
            return error(
                run.failure
                or "The model could not finish this turn. The canvas is unchanged."
            )
        if run.failure or not answer:
            return error(
                run.failure
                or "The model returned no usable reply. The canvas is unchanged."
            )
        reply, actions = answer
        result = accepted(run, reply, actions)
        if hit:
            result["memory"] = "related"
        if memory and memory.enabled:
            report = run.browser_report or {}
            verified = (
                "Live canvas"
                if report
                else "Chromium"
                if run.preview
                else "Model reply"
            )
            notes = f"{verified}. {report.get('samples', 0)} browser samples. "
            revisions = max(0, run.attempts - 1) + max(0, run.motion_attempts - 1)
            if revisions:
                notes += "Revised after: " + "; ".join(run.issues)
            saved = await memory.save(
                message,
                context,
                source,
                result,
                **cache_key,
                revisions=revisions,
                verification=notes,
            )
            run.trace(
                "cache",
                "Answer saved" if saved else "Answer not saved",
                {
                    "revisions": revisions,
                    "verification": verified,
                },
            )
        return result
