"""Expose installed animation assets to the model and validate its selections."""

import json
import re
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .dance import Dance

MAX_ACTIONS = 4
MOTIONS = Path(__file__).resolve().parents[1] / "ui/motions"
manifest = (MOTIONS / "durations.js").read_text(encoding="utf-8")
ACTIONS = {
    name: milliseconds
    for name, milliseconds in json.loads(
        manifest.partition("=")[2].strip().rstrip(";")
    ).items()
    if name.isidentifier()
    and (MOTIONS / f"{name}.webp").is_file()
    and (MOTIONS / "posters" / f"{name}.webp").is_file()
}
SIDE_CLIPS = {
    "walk",
    "run",
    "pushup",
    "squat",
    "lunge",
    "kick",
    "plank",
    "kneel",
    "profile",
    "situp",
}
ACTIVITIES = (SIDE_CLIPS - {"profile"}) | {
    "march",
    "jog",
    "jump",
    "dance",
    "clap",
    "stretch",
    "sleep",
}

Angle = Annotated[float, Field(allow_inf_nan=False)]
Pose = Annotated[list[Angle], Field(min_length=9, max_length=9)]


class Motion(BaseModel):
    """Only bounded numeric data crosses the boundary into the profile rig."""

    model_config = ConfigDict(extra="forbid", strict=True)
    facing: Literal["left", "right"] = "right"
    reps: int = Field(default=1, ge=1, le=20)
    loop: bool = False
    duration: int | None = Field(default=None, ge=800, le=8000)
    frames: list[Pose] | None = Field(default=None, min_length=2, max_length=8)
    dance: Dance | None = None

    @model_validator(mode="after")
    def validate_angles(self) -> Self:
        if (self.duration is None) != (self.frames is None):
            raise ValueError("Custom movement needs both duration and frames.")
        for row in self.frames or []:
            if abs(row[0]) > 90:
                raise ValueError("Torso tilt must be between -90 and 90.")
            if any(abs(row[i]) > 150 for i in (1, 3)):
                raise ValueError("Thigh angle must be between -150 and 150.")
            if any(abs(row[i]) > 180 for i in (5, 7)):
                raise ValueError("Upper arm angle must be between -180 and 180.")
            if any(not 0 <= row[i] <= 150 for i in (2, 4, 6, 8)):
                raise ValueError("Knee and elbow bends must be between 0 and 150.")
        if self.frames and all(row == self.frames[0] for row in self.frames):
            raise ValueError("Change at least one joint between poses.")
        return self

    def for_actions(self, actions: list[str]) -> dict:
        if self.dance and "dance" not in actions:
            raise ValueError("An arrangement requires the dance clip.")
        if bool(actions) == bool(self.frames):
            raise ValueError("Use either installed clips or custom poses.")
        return self.model_dump(exclude_none=True)


JOINTS = (
    "lean",
    "nearThigh",
    "nearKneeBend",
    "farThigh",
    "farKneeBend",
    "nearArm",
    "nearElbow",
    "farArm",
    "farElbow",
)

# Local joint targets compose within one pose. The model selects targets and
# timing. These are rig coordinates, never patterns applied to the user text.
DIRECTIONS = {
    "arms": {"down": 0, "back": -45, "forward": 90, "up": 180, "diagonal": 135},
    "elbows": {"straight": 0, "bent": 90, "folded": 135},
    "knees": {"down": 0, "low": 45, "up": 90, "forward": 90, "high": 115},
    "thighs": {"back": -35, "down": 0, "forward": 90},
    "lean": {"back": -30, "forward": 40, "upright": 0, "horizontal": 90},
}


def _pose_row(row: str) -> list[float]:
    """Resolve named joint targets into the compact numeric transport format."""
    if row.casefold() in {"stand", "standing"}:
        return [0.0] * len(JOINTS)
    if re.match(r"^[+\-.\d]", row):
        return [float(v) for v in row.replace(",", " ").split()]
    targets = {name.lower(): (i,) for i, name in enumerate(JOINTS)}
    targets.update(
        arms=(5, 7),
        elbows=(6, 8),
        thighs=(1, 3),
        knees=(1, 2, 3, 4),
        nearknee=(1, 2),
        farknee=(3, 4),
        nearlift=(1, 2),
        farlift=(3, 4),
    )
    angles = [0.0] * len(JOINTS)
    for token in re.sub(r"\s*[:=]\s*", "=", row).replace(",", " ").split():
        # Some tool templates preserve the literal field label before a pair.
        name, value = token.removeprefix("joint=").split("=")
        key = name.lower()
        if key not in targets:
            raise ValueError("Unknown joint")
        group = re.sub(r"^(?:near|far)", "", key)
        if group in {"knee", "arm", "elbow", "thigh"}:
            group += "s"
        angle = DIRECTIONS.get(group, {}).get(value.lower())
        for i in targets[key]:
            angles[i] = float(value) if angle is None else angle
    return angles


def pose_score(score: str) -> Motion:
    """Compact single-argument format for local models using XML tool calls."""
    parts = [part.strip() for part in re.split(r"[;\n]", score) if part.strip()]
    if not 3 <= len(parts) <= 9:
        raise ValueError("Supply a header followed by 2 to 8 pose rows.")
    facing, duration, *count = parts[0].lower().split()
    if len(count) > 1:
        raise ValueError("Use loop or a single count.")
    loop = not count or count[0] == "loop"
    rows = [_pose_row(row) for row in parts[1:]]
    return Motion(
        facing=facing,
        duration=int(duration),
        reps=1 if loop else int(count[0].removeprefix("x")),
        loop=loop,
        frames=rows,
    )


def default_motion(actions: list[str]) -> Motion | None:
    if len(actions) == 1 and actions[0] in ACTIVITIES:
        return Motion(loop=True)
    if SIDE_CLIPS.intersection(actions):
        return Motion()
    return None


def clip_selection(moves: str) -> tuple[list[str], Motion | None]:
    """Parse model-selected clip names and optional global playback modifiers."""
    parts = moves.strip().casefold().split()
    modifier = None
    facing = "right"
    if parts and re.fullmatch(r"x\d+|loop", parts[-1]):
        modifier = parts.pop()
    if parts and parts[-1] in {"left", "right"}:
        facing = parts.pop()
    actions = [_clip_name(item) for item in " ".join(parts).split(",")]
    if valid_moves(actions) != actions:
        raise ValueError("Select one to four clip names from clips_ms.")
    if modifier == "loop":
        return actions, Motion(facing=facing, loop=True)
    if modifier:
        return actions, Motion(facing=facing, reps=int(modifier[1:]))
    plan = default_motion(actions)
    if facing == "left":
        plan = (plan or Motion()).model_copy(update={"facing": facing})
    return actions, plan


def _clip_name(name: str) -> str:
    # Normalize spelling in tool output only. User requests always reach the model.
    normalized = re.sub(r"[-_\s]+", "", name.strip().casefold())
    if normalized.endswith("s") and normalized[:-1] in ACTIONS:
        return normalized[:-1]
    return normalized


def valid_moves(names: list[str]) -> list[str]:
    return [name for name in names if name in ACTIONS][:MAX_ACTIONS]


def parse_model_reply(content: str) -> tuple[str, list[str], Motion | None] | None:
    content = content.rsplit("</think>", 1)[-1].split("<think>", 1)[0].strip()
    header, _, body = content.partition("\n")
    actions = []
    plan = None
    if header.casefold().startswith("moves:"):
        try:
            actions, plan = clip_selection(header[6:])
        except ValueError:
            # In a free-form response salvage known names, ignoring unknown
            # tokens. A tool call is stricter and asks the model to correct them.
            actions = valid_moves([_clip_name(m) for m in header[6:].split(",")])
        content = body.strip()
    return (content[:4000], actions, plan) if content else None


def parse_reply(content: str) -> tuple[str, list[str]] | None:
    parsed = parse_model_reply(content)
    return parsed[:2] if parsed else None
