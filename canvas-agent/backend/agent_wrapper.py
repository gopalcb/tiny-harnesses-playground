"""Model tools and the revision loop for a single canvas turn."""

import asyncio
import json
import re
from importlib import import_module
from pathlib import Path

from agents import RunConfig, Runner, ToolsToFinalOutputResult, function_tool
from pydantic import ValidationError

from .canvas import (
    ACTIONS,
    MAX_ACTIONS,
    Motion,
    clip_selection,
    default_motion,
    parse_model_reply,
    pose_score,
    valid_moves,
)
from .dance import BASE as DANCE_CHART
from .dance import BEATS, Dance, retrieve
from .feedback import SceneState
from .preview import BASE, Source, Viewport, cli, measure, parse_design, safe_document
from .trace import TurnTrace

wrapper = import_module("agent-wrappers.openai-agent-wrapper.openai_wrapper")
sqlite = import_module("agent-wrappers.tools.sqlite_tool")
crawler = import_module("agent-wrappers.tools.web_crawler")
CONFIG = Path(__file__).resolve().parents[1] / "agent-wrappers/canvas.yaml"
MAX_DRAFTS = 3


class CanvasRun:
    """Only validated drafts that pass the active renderer can replace the scene."""

    def __init__(
        self,
        directory: Path,
        viewport: Viewport,
        source: Source | None,
        progress=None,
        *,
        browser=None,
        trace=None,
        state=None,
        reduced_motion=False,
    ):
        self.directory = directory
        self.viewport = viewport
        self.source = source
        self.initial = Source(html="", css="", robot=True)
        self.draft = source or self.initial
        self.state = state or SceneState()
        self.reduced_motion = reduced_motion
        self.progress = progress or (lambda _: None)
        self.browser = browser
        self.trace = trace or TurnTrace()
        self.preview = None
        self.reset = False
        self.actions = []
        self.motion_plan = None
        self.dance_request = None
        self.previous_dance = None
        self.latest_dance = None
        self.motion_attempts = 0
        self.motion_failure = None
        self.attempts = 0
        self.calls = []
        self.issues = []
        self.design_failure = None
        self.last_report = ""
        self.browser_report = None
        self.unavailable = False
        self.lock = asyncio.Lock()
        self._write(self.draft)

    @property
    def failure(self):
        return self.design_failure or self.motion_failure

    def _write(self, draft):
        (self.directory / "index.html").write_text(draft.html, encoding="utf-8")
        (self.directory / "style.css").write_text(draft.css, encoding="utf-8")

    def _restyle(self, css):
        css = re.sub(r"(?is)^\s*```(?:css|html)?\s*|\s*```\s*$", "", css)
        if re.match(r"(?i)\s*<style\b", css):
            css = parse_design(css).css
        if not css.strip():
            raise ValueError("Supply the changed CSS rules.")
        return Source(
            html=self.draft.html,
            css=self.draft.css + "\n" + css,
            robot=self.draft.robot,
        )

    def _stop(self):
        self.trace("error", "Preview unavailable")
        self.unavailable = True
        self.design_failure = (
            "The preview could not be checked. The canvas is unchanged."
        )
        return "Renderer unavailable. Stop calling tools."

    async def render(self, design: str | Source, *, restyle=False, reset=False) -> str:
        async with self.lock:
            if self.attempts >= MAX_DRAFTS or self.unavailable:
                return "Stop. The revision budget is exhausted."
            self.attempts += 1
            self.preview = None
            self.reset = False
            self.browser_report = None
            self.progress("Validating the design…")
            try:
                if isinstance(design, Source):
                    draft = design
                else:
                    draft = self._restyle(design) if restyle else parse_design(design)
                document = safe_document(draft)
                self.draft = draft
                self._write(draft)
                self.trace(
                    "validation", f"Draft {self.attempts} validated", draft.model_dump()
                )
            except (ValueError, RecursionError) as exc:
                self.progress("Correcting the HTML and CSS…")
                self.design_failure = "The proposed HTML or CSS could not be validated."
                detail = (
                    str(exc)
                    if not isinstance(exc, (ValidationError, RecursionError))
                    else "Simplify the design."
                )
                self.issues.append(detail)
                self.trace("error", f"Draft {self.attempts} rejected", detail)
                self.last_report = f"Validation error. {detail} Use render_canvas to resubmit a complete design."
                return self.last_report
            except (RuntimeError, TimeoutError, OSError):
                return self._stop()

            try:
                if self.browser:
                    self.progress("Testing the design on your canvas…")
                    self.browser_report = await self.browser(document, [])
                    checks = [self.browser_report]
                    diagnostics = {"browser": self.browser_report}
                else:
                    self.progress("Checking the layout in Chromium…")
                    checks = await measure(document, self.viewport, self.directory)
                    diagnostics = {"headless": checks}
            except (RuntimeError, TimeoutError, OSError, ValueError):
                return self._stop()
            self.trace("browser", f"Draft {self.attempts} measured", diagnostics)
            report = json.dumps(diagnostics, ensure_ascii=False, separators=(",", ":"))
            if any(check["errors"] for check in checks):
                self.issues.extend(
                    note for item in checks for note in item.get("errors", [])
                )
                self.trace("error", "Design needs revision", self.issues)
                self.progress("Revising the design from the runtime report…")
                self.design_failure = (
                    "The preview still has runtime issues. The canvas is unchanged."
                )
                self.last_report = (
                    "Layout or animation error. Fix and resubmit. " + report
                )
                return self.last_report
            self.reset = reset
            if not reset:
                self.preview = {
                    "source": draft.model_dump(),
                    "document": document,
                    "checks": checks,
                    "attempts": self.attempts,
                    "browser": self.browser_report,
                }
            self.design_failure = None
            self.progress("Reviewing the rendered result…")
            self.last_report = (
                "Passed. Review the measured result against the request. " + report
            )
            return self.last_report

    def reject_motion(self, detail):
        self.motion_failure = "The requested motion could not be verified."
        self.issues.append(detail)
        self.trace("error", "Motion needs revision", detail)
        self.last_report = "Motion failed. Correct it and retry the tool. " + detail
        return self.last_report

    async def motion(self, actions, plan: Motion | None = None):
        # Even if the provider batches tool calls, only one draft or motion
        # may occupy the live preview and wait for its measurements at a time.
        async with self.lock:
            return await self._check_motion(actions, plan)

    async def _check_motion(self, actions, plan):
        if self.motion_attempts >= MAX_DRAFTS or self.unavailable:
            return "Stop. The motion revision budget is exhausted."
        if valid_moves(actions) != actions or (not actions and not plan):
            self.motion_attempts += 1
            return self.reject_motion("Select one to four available motion names.")
        plan = plan or default_motion(actions)
        if (
            "dance" in actions
            and self.state.character == "figure"
            and not (plan and plan.dance)
        ):
            if not self.dance_request:
                self.progress("Retrieving Afterglow choreography and music…")
                if self.latest_dance:
                    self.previous_dance = (
                        await self.latest_dance() or self.previous_dance
                    )
                chart = retrieve(self.previous_dance)
                if self.previous_dance:
                    chart["avoid_repeating"] = {
                        key: self.previous_dance[key] for key in ("steps", "melody")
                    }
                    chart["instruction"] += (
                        " Change BOTH fields listed in avoid_repeating."
                    )
                self.trace("result", "Loaded Afterglow choreography and music", chart)
                self.dance_request = (actions, plan or Motion(), chart)
            self.motion_failure = "The dance still needs a verified arrangement."
            self.last_report = json.dumps(self.dance_request[2])
            return self.last_report
        self.motion_attempts += 1
        motion = plan.for_actions(actions) if plan else None
        report = {
            "actions": actions,
            "durations_ms": [ACTIONS[name] for name in actions],
        }
        if plan:
            report.update(facing=plan.facing, reps=plan.reps, loop=plan.loop)
            if plan.dance:
                report["durations_ms"] = [
                    plan.dance.milliseconds if name == "dance" else ACTIONS[name]
                    for name in actions
                ]
                report["dance"] = plan.dance.model_dump()
            if plan.frames:
                report.update(keyframes=len(plan.frames), durations_ms=[plan.duration])
        self.trace(
            "validation",
            f"Motion {self.motion_attempts} validated",
            {**report, "motion": motion},
        )
        if self.browser:
            self.progress("Testing the motion on your canvas…")
            source = self.draft if self.draft.robot else self.initial
            document = safe_document(source)
            try:
                result = await self.browser(document, actions, motion)
            except (TimeoutError, OSError):
                return self._stop()
            report["browser"] = result
            self.trace("browser", f"Motion {self.motion_attempts} measured", result)
            if result["errors"]:
                return self.reject_motion(json.dumps(report))
            self.browser_report = result
            self.progress("Reviewing the motion report…")
        self.actions = actions
        self.motion_plan = motion
        self.motion_failure = None
        self.last_report = "Motion verified. " + json.dumps(report)
        return self.last_report

    async def remix(self, score):
        if not self.dance_request:
            return await self.motion(["dance"])
        actions, plan, chart = self.dance_request
        try:
            dance = Dance.from_score(score, chart["accents"])
        except ValueError as exc:
            self.motion_attempts += 1
            if isinstance(exc, ValidationError):
                detail = ", ".join(
                    f"{e['loc'][0]}: {e['msg']}"
                    for e in exc.errors(include_input=False)
                )
            else:
                detail = "Use an integer tempo and include all four fields, including the five melody digits."
            return self.reject_motion(detail + " " + chart["instruction"])
        if self.previous_dance and (
            dance.steps == self.previous_dance["steps"]
            or dance.melody == self.previous_dance["melody"]
        ):
            self.motion_attempts += 1
            return self.reject_motion(
                "That repeats a previous part. Change both the steps and melody. "
                + chart["instruction"]
            )
        dance = dance.arrange(chart, self.previous_dance)
        self.trace(
            "result",
            f"{dance.bpm} BPM · {dance.groove}",
            {"phrases": chart["chart"]["phrases"], "mix": dance.model_dump()},
        )
        self.progress("Arranging the dance and backing track…")
        return await self.motion(actions, plan.model_copy(update={"dance": dance}))

    def agent(self, model, extra_body):
        @function_tool
        async def render_canvas(design: str) -> str:
            """Run a complete design: one <style> element followed by HTML. Returns live browser diagnostics."""
            return await self.render(design)

        @function_tool
        async def restyle_canvas(css: str) -> str:
            """Run a CSS-only change on the latest draft. Accepts CSS rules including @keyframes, no tags."""
            return await self.render(css, restyle=True)

        @function_tool
        async def reset_canvas() -> str:
            """Restore the selected character and clear the current design."""
            return await self.render(self.initial, reset=True)

        @function_tool
        async def preview_motion(moves: str) -> str:
            """Play exact named actions or greet with wave. Format: clip[,clip] [left|right] [xN|loop]. Use pose_motion for custom limb targets."""
            try:
                actions, plan = clip_selection(moves)
            except ValueError:
                return self.reject_motion(
                    "Use names from clips_ms, optional left/right and loop or x1 to x20."
                )
            return await self.motion(actions, plan)

        dance_reply = None

        @function_tool
        async def remix_dance(score: str, reply: str | None = None) -> str:
            """After preview_motion retrieves the chart, write BPM STEPS MELODY TONE and a short reply for verified playback."""
            nonlocal dance_reply
            report = await self.remix(score)
            dance = (self.motion_plan or {}).get("dance")
            if not self.failure and dance:
                # Local models sometimes supply the score without a caption.
                dance_reply = (reply or "").strip() or f"Here’s Afterglow at {dance['bpm']} BPM."
            return report

        @function_tool
        async def pose_motion(score: str) -> str:
            """Compose a motion with named directions. Format: right 3000 loop;stand;joint=direction joint=direction;stand. Use an explicit count instead of loop only if requested."""
            try:
                plan = pose_score(score)
            except ValidationError as exc:
                return self.reject_motion(exc.errors(include_input=False)[0]["msg"])
            except ValueError:
                return self.reject_motion(
                    "Use right 3000 loop;stand; followed by joint=direction pairs separated by spaces, then ;stand. "
                    "Arms: up, forward, down, back. Knees: down, low, up, high. Elbows: straight, bent, folded."
                )
            return await self.motion([], plan)

        tools = [
            render_canvas,
            restyle_canvas,
            reset_canvas,
            preview_motion,
            remix_dance,
            pose_motion,
            cli.shell,
            cli.env_check,
            cli.get_machine_os,
            sqlite.sqlite_query,
            crawler.crawl_markdown,
        ]
        allowed = {tool.name for tool in tools}

        async def approve(name, arguments):
            if name not in allowed or len(self.calls) >= 8 or self.unavailable:
                self.trace("error", "Tool unavailable or call limit reached", name)
                return False
            self.calls.append(name)
            if name == "restyle_canvas":
                self.progress("Updating the CSS…")
            elif name == "pose_motion":
                self.progress("Checking the joint sequence…")
            elif name not in {"render_canvas", "preview_motion"}:
                self.progress(f"Running {name}…")
            return True

        agent = wrapper.create_agent(
            CONFIG,
            tools=[wrapper.permission_checked_tool(tool, approve) for tool in tools],
        )

        # A clean measurement releases the model's accompanying reply immediately.
        # Failed checks go back to the same model with their diagnostics.
        def review_tools(context, results):
            if (
                dance_reply
                and not self.failure
                and (self.motion_plan or {}).get("dance")
            ):
                return ToolsToFinalOutputResult(True, dance_reply)
            return ToolsToFinalOutputResult(False)

        agent.tool_use_behavior = review_tools
        agent.model = model
        agent.model_settings.extra_body = extra_body
        return agent

    async def execute(self, model, extra_body, message, history, example=None):
        agent = self.agent(model, extra_body)
        prompt = {
            "viewport": self.viewport.model_dump(),
            "current": self.source.model_dump()
            if self.source
            else self.initial.model_dump(),
            "base_css": BASE,
            "state": self.state.model_dump(),
            "reduced_motion": self.reduced_motion,
            "clips_ms": {
                **ACTIONS,
                "dance": round(BEATS * 60_000 / DANCE_CHART["bpm"])
                if self.state.character == "figure"
                else ACTIONS["dance"],
            },
            "max_clips": MAX_ACTIONS,
        }
        if example:
            self.previous_dance = example.get("motion", {}).get("dance")
            prompt["previous_example"] = example
        # The current request follows any retrieved example and state so the
        # model can distinguish the actual instruction from the prior activity.
        prompt["request"] = message
        messages = [
            *history,
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
        ]
        remaining = agent._desktop_max_turns
        checked_text_only = False
        while remaining > 0 and not self.unavailable:
            result = await Runner.run(
                agent,
                messages,
                context=self.directory,
                hooks=self.trace,
                max_turns=remaining,
                run_config=RunConfig(tracing_disabled=True),
            )
            remaining -= max(1, len(result.raw_responses))
            answer = str(result.final_output or "").rsplit("</think>", 1)[-1].strip()
            # Some local templates put the tool payload in the answer. It must
            # pass the same checks and return to the model for review.
            design = re.search(r"(?is)<style\b.*?(?=\n\s*MOVES:|```|$)", answer)
            if design and not self.preview:
                await self.render(design.group())
            elif self.failure:
                if (self.design_failure and self.attempts >= MAX_DRAFTS) or (
                    self.motion_failure and self.motion_attempts >= MAX_DRAFTS
                ):
                    break
            elif not design and (parsed := parse_model_reply(answer)):
                reply, actions, plan = parsed
                # Keep the verified tool plan, including custom poses and repeats,
                # even if the model adds a generic conversational gesture at the end.
                if self.actions or self.motion_plan:
                    return reply, self.actions
                if actions and (plan or not (self.preview or self.reset)):
                    await self.motion(actions, plan)
                if not self.failure:
                    # A conversational reply can promise motion without submitting
                    # anything. Ask for a single intent check before accepting it.
                    if (
                        self.browser
                        and not checked_text_only
                        and not (self.calls or self.preview or actions)
                        and remaining
                    ):
                        checked_text_only = True
                        self.progress("Checking whether the stage should change…")
                        self.trace(
                            "reflection", "No stage update submitted. Checking intent"
                        )
                        # Retry from the actual stage state, excluding the
                        # unexecuted promise from the conversation.
                        review = {
                            **prompt,
                            "history": history,
                            "runtime_report": "Nothing changed. There is no submitted motion or design.",
                            "instruction": (
                                "Execute the request with a tool before responding. "
                                "For specific joint movements call pose_motion now. "
                                "Include the starting stance, simultaneous targets, then "
                                "the ending stance. Use preview_motion for named actions. "
                                "Use a design tool for scene changes. For conversation only, "
                                "return a text answer without tools."
                            ),
                        }
                        messages = [
                            {
                                "role": "user",
                                "content": json.dumps(review, ensure_ascii=False),
                            },
                        ]
                        continue
                    return reply, actions or self.actions
            if self.unavailable:
                break
            messages = result.to_input_list() + [
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "runtime_report": self.last_report,
                            "instruction": (
                                "Call remix_dance now with a valid new score for the retrieved chart."
                                if self.motion_failure and self.dance_request
                                else "Correct the failed draft with a tool."
                                if self.failure
                                else "Review the report. Give your final brief natural-language reply, no code."
                            ),
                        }
                    ),
                }
            ]
        return None
