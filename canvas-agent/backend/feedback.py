"""One-use browser measurements tied to a single pending tool invocation."""

import asyncio
import secrets
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Note = Annotated[str, StringConstraints(max_length=512)]
Number = Annotated[float, Field(allow_inf_nan=False)]


class RobotBox(BaseModel):
    x: Number
    y: Number
    width: Number
    height: Number


class SceneState(BaseModel):
    character: Literal["figure", "robot"] = "figure"
    action: str = Field(default="idle", max_length=48)
    loop: bool = False
    facing: Literal["left", "right"] = "right"
    robot: RobotBox | None = None
    color: str = Field(default="", max_length=128)
    background: str = Field(default="", max_length=128)


class Animation(BaseModel):
    name: Note
    target: Note
    duration: Number | None
    iterations: Number | None
    changed: bool


class Report(BaseModel):
    width: int = Field(ge=0, le=65536)
    height: int = Field(ge=0, le=65536)
    visible: int = Field(ge=0, le=1000)
    contentHeight: int = Field(ge=0)
    text: Note = ""
    robot: RobotBox | None = None
    animations: list[Animation] = Field(default_factory=list, max_length=12)
    actions: list[Note] = Field(default_factory=list, max_length=4)
    samples: int = Field(ge=0, le=100)
    reducedMotion: bool
    errors: list[Note] = Field(max_length=12)
    warnings: list[Note] = Field(default_factory=list, max_length=12)
    logs: list[Note] = Field(default_factory=list, max_length=12)


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=24, max_length=64)
    report: Report


class BrowserChecks:
    def __init__(self):
        self.pending: dict[str, asyncio.Future] = {}

    def receive(self, feedback: Feedback) -> bool:
        future = self.pending.get(feedback.id)
        if future is None or future.done():
            return False
        future.set_result(feedback.report.model_dump(exclude_none=True))
        return True

    async def check(self, emit, document: str, actions: list[str], motion=None):
        token = secrets.token_urlsafe(24)
        future = asyncio.get_running_loop().create_future()
        self.pending[token] = future
        try:
            probe = {"id": token, "document": document, "actions": actions}
            if motion:
                probe["motion"] = motion
            emit({"probe": probe})
            report = await asyncio.wait_for(future, timeout=15)
            if not report["samples"] or not report["width"] or not report["height"]:
                report["errors"].append("The browser could not measure this preview.")
            if actions and any(name not in report["actions"] for name in actions):
                report["errors"].append(
                    "The browser could not load the selected clips."
                )
            return report
        finally:
            self.pending.pop(token, None)
