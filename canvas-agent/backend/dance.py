"""Afterglow's shared phrase and music chart, and the model's bounded edits."""

import json
import secrets
from itertools import permutations
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CHART = Path(__file__).resolve().parents[1] / "ui/afterglow-score.js"
BASE = json.loads(
    CHART.read_text(encoding="utf-8").partition("=")[2].strip().rstrip(";")
)
BEATS = len(BASE["phrases"]) * BASE["beatsPerPhrase"]
GROOVES = ("breakbeat", "four-on-the-floor", "half-time", "shuffle")
# Keep the linked glide, kicks and cartwheel together. Change their place in
# the set, and reserve the last eight beats for the spin and landing.
ORDERS = tuple(
    "".join(parts) + "7"
    for parts in permutations(("0", "1", "2", "345", "6", "8", "9"), 5)
    if "345" in parts and ("8" in parts or "9" in parts)
)
RNG = secrets.SystemRandom()


def distance(a, b):
    return sum(x != y for x, y in zip(a, b, strict=True))


def vary(value, alphabet, previous, minimum):
    """Preserve model edits, filling in only the contrast missing from a near copy."""
    result = list(value)
    if previous:
        same = [i for i, c in enumerate(result) if c == previous[i]]
        for i in RNG.sample(same, max(0, minimum - distance(value, previous))):
            result[i] = RNG.choice(alphabet.replace(result[i], ""))
    for i in range(len(result)):
        if len(set(result)) >= 3:
            break
        if result.count(result[i]) > 1:
            choices = [
                c
                for c in alphabet
                if c not in result and (not previous or previous[i] != c)
            ]
            if choices:
                result[i] = RNG.choice(choices)
    return "".join(result)


class Dance(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    bpm: int = Field(ge=96, le=156)
    steps: str = Field(pattern=r"^[BPLW]{8}$")
    melody: str = Field(pattern=r"^[0-3]{5}$")
    tone: Literal["funk", "house", "chime", "silent"]
    accents: str = Field(pattern=r"^[0-7]{8}$")

    order: str = Field(default="01234567", pattern=r"^[0-9]{8}$")
    groove: Literal["breakbeat", "four-on-the-floor", "half-time", "shuffle"] = (
        "four-on-the-floor"
    )
    transpose: int = Field(default=0, ge=-5, le=5)

    def arrange(self, chart, previous):
        previous = previous or {}
        return self.model_copy(
            update={
                "order": chart["order"],
                "groove": chart["groove"],
                "transpose": chart["transpose"],
                "steps": vary(self.steps, "BPLW", previous.get("steps"), 5),
                "melody": vary(self.melody, "0123", previous.get("melody"), 3),
            }
        )

    @property
    def milliseconds(self):
        return round(BEATS * 60_000 / self.bpm)

    @classmethod
    def from_score(cls, score, accents):
        parts = score.split()
        if len(parts) != 4:
            raise ValueError("Supply all four fields including the five melody digits.")
        bpm, steps, melody, tone = parts
        return cls(
            bpm=int(bpm),
            steps=steps.upper(),
            melody=melody,
            tone=tone.lower(),
            accents=accents,
        )


def retrieve(previous=None):
    # Each phrase gets a new backing accent. The model writes the lead hook,
    # chooses the movement on each accent, and directs the tempo and timbre.
    previous = previous or {}
    old_order = previous.get("order", "01234567")
    order = RNG.choice(
        [o for o in ORDERS if o[0] != old_order[0] and distance(o, old_order) >= 5]
    )
    phrases = BASE["phrases"] + BASE["alternates"]
    accents = "".join(RNG.choice("01234567") for _ in order)
    pattern = vary(
        "".join(RNG.choice("BPLW") for _ in order), "BPLW", previous.get("steps"), 5
    )
    hook = vary(
        "".join(RNG.choice("0123") for _ in BASE["hookBeats"]),
        "0123",
        previous.get("melody"),
        3,
    )
    tone = RNG.choice(
        [t for t in ("funk", "house", "chime") if t != previous.get("tone")]
    )
    bpm = RNG.choice([n for n in (112, 120, 128, 136, 144) if n != previous.get("bpm")])
    return {
        "chart": {**BASE, "phrases": [phrases[int(index)] for index in order]},
        "order": order,
        "groove": RNG.choice([g for g in GROOVES if g != previous.get("groove")]),
        "transpose": RNG.choice(
            [n for n in range(-5, 6) if abs(n - previous.get("transpose", 0)) >= 3]
        ),
        "accents": accents,
        "instruction": (
            "Now call remix_dance with ONE space-separated score: BPM STEPS MELODY TONE. "
            f"Suggested fresh mix: {bpm} {pattern} {hook} {tone}. Follow requested tempo or genre. "
            "Use at least three different letters and three different digits. Compose new steps and a new hook to fit these fresh backing accents and the request. "
            "BPM is 96-156 (128 gives 30 seconds). STEPS is exactly 8 letters, one per phrase: "
            "B bounce, P punch, L lean, W wrist wave. MELODY is exactly 5 digits from 0 to 3, "
            "indexes into each four-note chord on hookBeats. TONE is funk, house or chime "
            "(silent only if asked). Do not include the accents in your score. "
            "Keep the stage unchanged. Include a short sentence for the user in reply. "
            "It will only appear after the remix passes verification."
        ),
    }
