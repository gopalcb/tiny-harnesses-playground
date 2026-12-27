"""Model-selected clip directions, custom joint plans and browser verification."""

import asyncio
import json

import httpx2 as httpx
import pytest

from backend.agent import respond
from backend.agent_wrapper import CanvasRun
from backend.canvas import (
    ACTIONS,
    Motion,
    clip_selection,
    parse_model_reply,
    pose_score,
)
from backend.chat import Chat
from backend.feedback import BrowserChecks
from backend.memory import SemanticCache
from backend.preview import Source, Viewport

SCORE = "left 1800 2;0 0 0 0 0 0 0 0 0;12 5 20 5 20 90 15 70 5"


def test_activities_loop_until_stopped_unless_counted():
    assert clip_selection("run left") == (["run"], Motion(facing="left", loop=True))
    assert clip_selection("walk x1") == (["walk"], Motion(reps=1, loop=False))
    assert clip_selection("pushup")[1].loop
    assert clip_selection("pushup x20") == (["pushup"], Motion(reps=20, loop=False))
    assert clip_selection("jump x3")[1] == Motion(reps=3, loop=False)
    assert clip_selection("wave")[1] is None
    assert clip_selection("wave loop")[1].loop
    assert clip_selection("jump,clap loop")[1].loop
    assert pose_score("left 2000 loop;stand;arms=up;stand").loop
    assert pose_score("left 2000;stand;arms=up;stand").loop
    assert not pose_score("left 2000 1;stand;arms=up;stand").loop


def test_live_browser_probes_are_serialized_and_measure_updated_source(
    tmp_path, monkeypatch
):
    calls = []

    async def offline(*args):
        pytest.fail("Unexpected headless check")

    async def inspect(document, actions, motion=None):
        assert "Updated" in document
        assert "motions/still.webp" in document
        calls.append(("start", actions))
        await asyncio.sleep(0)
        calls.append(("end", actions))
        return {"errors": [], "samples": 5}

    async def exercise():
        run = CanvasRun(tmp_path, Viewport(), None, browser=inspect)
        await asyncio.gather(
            run.render('<b>Updated</b><img id="robot">'),
            run.motion(["walk"]),
        )
        assert calls == [
            ("start", []),
            ("end", []),
            ("start", ["walk"]),
            ("end", ["walk"]),
        ]
        assert run.motion_plan == {"facing": "right", "reps": 1, "loop": True}

    monkeypatch.setattr("backend.agent_wrapper.measure", offline)
    asyncio.run(exercise())


def test_clip_names_are_normalized_only_on_model_output(monkeypatch):
    monkeypatch.setitem(ACTIONS, "pushup", 1800)
    for name in ["PUSH-UP", "push up", "Push_ups", "pushups"]:
        assert clip_selection(name + " left x3") == (
            ["pushup"],
            Motion(facing="left", reps=3),
        )
    assert clip_selection("walk, run") == (["walk", "run"], Motion())
    assert parse_model_reply("MOVES: run left x2\nReady.") == (
        "Ready.",
        ["run"],
        Motion(facing="left", reps=2),
    )
    for invalid in [
        "walk x0",
        "run x21",
        "../walk",
        "pushup,other",
        "walk,run,walk,run,walk",
    ]:
        with pytest.raises(ValueError):
            clip_selection(invalid)


@pytest.mark.parametrize(
    "score",
    [
        "left 1000 1;0 0 0 0 0 0 0 0 0",
        "right 1000 1;0 0 0 0 0 0 0 0 0;0 0 0 0 0 0 0 0 0",
        SCORE.replace("left", "diagonal"),
        SCORE.replace("1800", "9000"),
        SCORE.replace("12 5", "nan 5"),
        SCORE.replace("12 5", "91 5"),
        SCORE.replace("12 5", "12 151"),
        SCORE.replace("90 15", "181 15"),
        SCORE.replace("90 15", "90 -1"),
        SCORE.replace("90 15", "90 15 10"),
        SCORE.replace("90 15", "90<script> 15"),
        SCORE + ";0 0 0 0 0 0 0 0 0" * 7,
    ],
)
def test_reject_invalid_poses(score):
    with pytest.raises(ValueError):
        pose_score(score)


def test_pose_cache_isolated_by_motion_library(tmp_path, monkeypatch):
    async def exercise():
        cache = SemanticCache(tmp_path / "cache.sqlite")
        pose = pose_score(SCORE).for_actions([])
        answer = {"reply": "Ready", "actions": [], "motion": pose}
        assert not await cache.save("reach", [], None, {**answer, "actions": ["wave"]})
        assert await cache.save("reach", [], None, answer)
        assert (await cache.lookup("reach", [], None))["motion"] == pose
        assert await cache.lookup("reach", [], None, character="robot") is None
        monkeypatch.setitem(ACTIONS, "new_clip", 1200)
        assert await cache.lookup("reach", [], None) is None

    asyncio.run(exercise())


def test_browser_receives_the_actual_pose_and_cleans_up_tokens():
    async def exercise():
        checks = BrowserChecks()
        pose = pose_score(SCORE).for_actions([])
        events = []
        task = asyncio.create_task(
            checks.check(events.append, "<img id=robot>", [], pose)
        )
        await asyncio.sleep(0)
        assert events[0]["probe"]["motion"] == pose
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not checks.pending

    asyncio.run(exercise())


def test_model_repairs_rejected_poses_and_replays_verified_frames(
    tmp_path, monkeypatch
):
    calls = []
    browser_plans = []
    corrected = SCORE.replace("90 15", "65 10")

    async def generate(self, request, **kwargs):
        data = json.loads(request.content)
        calls.append(data)
        message = {"role": "assistant", "content": None}
        if len(calls) == 1:
            assert "pose_motion" in {t["function"]["name"] for t in data["tools"]}
        elif len(calls) == 2:
            assert "outside the frame" in data["messages"][-1]["content"]
        if len(calls) <= 2:
            arguments = {"score": SCORE if len(calls) == 1 else corrected}
            message["tool_calls"] = [
                {
                    "id": f"pose{len(calls)}",
                    "type": "function",
                    "function": {
                        "name": "pose_motion",
                        "arguments": json.dumps(arguments),
                    },
                }
            ]
        else:
            assert "Motion verified" in data["messages"][-1]["content"]
            message["content"] = "MOVES: nod\nHere is the adjusted reach."
        return httpx.Response(
            200,
            request=request,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 1,
                "model": "test",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls"
                        if "tool_calls" in message
                        else "stop",
                        "message": message,
                    }
                ],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            },
        )

    async def inspect(document, actions, motion):
        assert '<img id="robot"' in document
        assert "img-src 'self' blob:" in document
        assert not actions
        browser_plans.append(motion)
        errors = ["outside the frame"] if len(browser_plans) == 1 else []
        return {"errors": errors, "samples": 5}

    async def exercise():
        opts = {"browser": inspect, "memory": SemanticCache(tmp_path / "cache.sqlite")}
        source = Source(html="<p>A chart</p>", css="", robot=False)
        args = ("Reach", [], Chat(), Viewport(), source)
        result = await respond(*args, **opts)
        assert result["motion"] == pose_score(corrected).for_actions([])
        assert result["actions"] == []
        assert result["tools"] == ["pose_motion", "pose_motion"]
        second = await respond(*args, **opts)
        assert second["memory"] == "exact"
        assert (
            second["motion"] == result["motion"] == browser_plans[1] == browser_plans[2]
        )
        assert len(calls) == 3

    monkeypatch.setattr(httpx.AsyncClient, "send", generate)
    asyncio.run(exercise())


def test_named_poses_are_independent_and_preserve_side_and_joint_pairs():
    plan = pose_score(
        "left 3200 2;stand;farLift=75 arms=90 nearElbow=25;lean=-5 nearArm=-40;stand"
    )
    assert plan.frames == [
        [0] * 9,
        [0, 0, 0, 75, 75, 90, 25, 90, 0],
        [-5, 0, 0, 0, 0, -40, 0, 0, 0],
        [0] * 9,
    ]
    assert plan.facing == "left" and plan.reps == 2
    for invalid in ("arms=181", "foot=20", "elbows=nan", "nearLift=270", "lean=0"):
        with pytest.raises(ValueError):
            pose_score(f"right 2000 1;stand;{invalid}")


def test_qualitative_limb_targets_compose_without_changing_other_joints():
    motion = pose_score(
        "right 4000 1;stand;farKnee=up arms=forward;lean=back nearArm=up;stand"
    )
    assert motion.frames[1] == [0, 0, 0, 90, 90, 90, 0, 90, 0]
    assert motion.frames[2] == [-30, 0, 0, 0, 0, 180, 0, 0, 0]


def test_labeled_joint_targets_are_still_validated():
    plan = pose_score(
        "left 4000 loop;stand;joint=nearKnee=forward joint=arms=forward;stand"
    )
    assert plan.frames[1] == [0, 90, 90, 0, 0, 90, 0, 90, 0]
    with pytest.raises(ValueError):
        pose_score("left 4000 loop;stand;joint=nearKnee=500;stand")


def test_afterglow_is_retrieved_remixed_and_verified_even_on_exact_hits(tmp_path):
    class Director:
        model = "test"
        turn = 0

        async def answer(self, run, message, history, example):
            self.turn += 1
            if self.turn == 2:
                assert not example["exact"]
                assert example["motion"]["dance"]["melody"] == "31021"
            chart = json.loads(await run.motion(["dance"], Motion(reps=2)))
            assert len(chart["chart"]["phrases"]) == 8
            assert chart["chart"]["hooks"]
            assert run.motion_plan is None
            assert "Motion failed" in await run.remix("128 BPLWLWLB house")
            score = (
                "128 BPLWLWLB 31021 house"
                if self.turn == 1
                else "144 WWWLPLBB 10232 funk"
            )
            report = await run.remix(score)
            assert "Motion verified" in report
            assert run.motion_plan["dance"]["accents"] == chart["accents"]
            return "Dancing twice.", run.actions

    async def check(document, actions, motion):
        assert "navy" in document
        assert actions == ["dance"]
        assert motion["reps"] == 2 and not motion["loop"]
        assert "dance" in motion
        return {"errors": [], "samples": 24}

    async def exercise():
        model = Director()
        memory = SemanticCache(tmp_path / "answers.sqlite")
        source = Source(html="", css="body{background:navy}", robot=True)
        for melody in ("31021", "10232"):
            result = await respond(
                "dance twice",
                [],
                model,
                Viewport(),
                source,
                browser=check,
                memory=memory,
            )
            assert result["motion"]["dance"]["melody"] == melody
            assert "canvas" not in result
        assert model.turn == 2

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "score",
    [
        "600 BPLWWPLB 30212 house",
        "128 <script> 30212 house",
        "128 BPLWWPLB 41312 house",
        "128 BPLWWPLB 31212 url",
    ],
)
def test_afterglow_rejects_unbounded_scores(score):
    from backend.dance import Dance

    with pytest.raises(ValueError):
        Dance.from_score(score, "76543210")


def test_dance_revisions_require_new_steps_and_melody(tmp_path):
    async def exercise():
        run = CanvasRun(tmp_path, Viewport(), None)
        run.previous_dance = {"steps": "BPLWWLPB", "melody": "01232"}
        chart = json.loads(await run.motion(["dance"]))
        assert chart["avoid_repeating"] == run.previous_dance
        for old_part in ("128 BPLWWLPB 11022 funk", "144 WLWWPPBW 01232 house"):
            assert "Motion failed" in await run.remix(old_part)
            assert not run.motion_plan
        assert "Motion verified" in await run.remix("132 PPLWBWWL 11230 chime")
        assert run.motion_plan["loop"]

    asyncio.run(exercise())


def test_dance_variation_between_reworded_requests(tmp_path):
    from backend.dance import Dance, distance, retrieve

    async def exercise():
        cache = SemanticCache(tmp_path / "mix.sqlite")
        previous = None
        for i in range(16):
            chart = retrieve(previous)
            # Even a low-variety suggestion must produce distinct movement and sound.
            mix = Dance.from_score("128 BBBBBBBB 22222 house", chart["accents"])
            mix = mix.arrange(chart, previous)
            assert len(set(mix.steps)) >= 3 and len(set(mix.melody)) >= 3
            assert len(set(mix.order)) == 8 and "345" in mix.order
            if previous:
                assert mix.order[0] != previous["order"][0]
                assert distance(mix.order, previous["order"]) >= 5
                assert distance(mix.steps, previous["steps"]) >= 5
                assert distance(mix.melody, previous["melody"]) >= 3
                assert mix.groove != previous["groove"]
                assert abs(mix.transpose - previous["transpose"]) >= 3
            result = {
                "reply": "Playing",
                "actions": ["dance"],
                "motion": Motion(dance=mix).for_actions(["dance"]),
            }
            assert await cache.save(f"dance {i}", [], None, result, scope="first")
            previous = await cache.latest_dance("first")
            assert previous == mix.model_dump()
            assert await cache.latest_dance("other") is None
        await cache.clear(scope="first")
        assert await cache.latest_dance("first") is None

    asyncio.run(exercise())
