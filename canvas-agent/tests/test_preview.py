"""Preview normalization, tool boundaries and opt-in headless integration."""

import asyncio
import json
import os

import pytest
from agents.tool_context import ToolContext

from backend.agent_wrapper import CanvasRun, crawler, sqlite
from backend.preview import Viewport, cli, parse_design, safe_document


@pytest.mark.parametrize(
    "design",
    [
        "<script>alert(1)</script>",
        '<img id="robot" src="/other">',
        "<iframe src='file:///etc/passwd'></iframe>",
        "<div onclick='alert(1)'>Click</div>",
        "<style>body{background:url(https://example.org)}</style>",
        "<style>body{background:u/**/rl(https://example.org)}</style>",
        "<style>@import 'https://example.org';</style>",
        "<style>body{bad rule}</style>",
        "<span>test</span>" * 401,
    ],
)
def test_reject_unsafe_or_broken_design(design):
    with pytest.raises(ValueError):
        safe_document(parse_design(design))


def test_normalize_html():
    source = parse_design(
        '<style>body{background:navy}</style><p style="color:white">Hello</p>'
        '<img id="robot" style="right:5%">'
    )
    assert source.robot and "#robot{right:5%}" in source.css
    assert "style=" not in source.html and "color:white" in source.css
    doc = safe_document(source)
    assert "default-src 'none'" in doc and doc.count("motions/still.webp") == 1


def test_inspection_tools(tmp_path):
    (tmp_path / "index.html").write_text("<h1>Tea</h1>")
    with pytest.raises(ValueError):
        asyncio.run(cli.run_shell("cat ../other", tmp_path))

    def call(tool, **args):
        ctx = ToolContext(
            context=tmp_path,
            tool_name=tool.name,
            tool_call_id="1",
            tool_arguments=json.dumps(args),
        )
        return asyncio.run(tool.on_invoke_tool(ctx, json.dumps(args)))

    assert call(cli.shell, command="cat index.html") == "<h1>Tea</h1>"
    assert "Allowed commands" in call(cli.shell, command="ls; whoami")
    assert call(crawler.crawl_markdown) == "# Tea"
    assert call(sqlite.sqlite_query, sql="select 6 * 7") == "[[42]]"
    for query in [
        "select * from sqlite_master",
        "select load_extension('x')",
        "select 1; select 2",
    ]:
        assert "Invalid" in call(sqlite.sqlite_query, sql=query)


@pytest.mark.skipif(os.getenv("CANVAS_TEST_CHROMIUM") != "1", reason="needs Chromium")
def test_real_overflow_repair(tmp_path):
    async def exercise():
        run = CanvasRun(tmp_path, Viewport(width=800, height=500), None)
        report = await run.render("<style>main{width:750px}</style><main>Test</main>")
        assert "overflow" in report and run.preview is None
        report = await run.render(
            "<style>main{max-width:750px}</style><main>Test</main>"
        )
        assert "Passed" in report and run.preview["attempts"] == 2
        assert [check["width"] for check in run.preview["checks"]] == [800, 340]

    asyncio.run(exercise())


@pytest.mark.skipif(os.getenv("CANVAS_TEST_CHROMIUM") != "1", reason="needs Chromium")
def test_overlapping_labels_repaired_by_css_only(tmp_path):
    async def exercise():
        run = CanvasRun(tmp_path, Viewport(), None)
        body = "<b>Water</b><b>50</b>"
        report = await run.render(
            "<style>b{position:absolute;top:0;left:0}</style>" + body
        )
        assert "overlapping text" in report and run.preview is None
        report = await run.render("b{position:static}", restyle=True)
        assert "Passed" in report
        assert run.preview["source"]["html"] == body
        assert run.preview["source"]["robot"] is False

    asyncio.run(exercise())


@pytest.mark.skipif(os.getenv("CANVAS_TEST_CHROMIUM") != "1", reason="needs Chromium")
def test_graphic_under_robot_requires_revision(tmp_path):
    async def exercise():
        run = CanvasRun(tmp_path, Viewport(), None)
        graphic = (
            "<style>i{background:blue;width:50%;height:20px;position:absolute;"
            "left:25%;top:50%}</style><div>Tea 30<i></i></div>"
        )
        report = await run.render(graphic + '<img id="robot">')
        assert "overlaps a graphic" in report and run.preview is None
        assert "Passed" in await run.render(graphic)

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "rules",
    [
        "```css\np{color:blue}\n```",
        "<style>p{color:blue}</style><p>Replacement</p>",
    ],
)
def test_css_only_edit_preserves_markup(tmp_path, monkeypatch, rules):
    async def measure(*args):
        return [{"errors": []}]

    monkeypatch.setattr("backend.agent_wrapper.measure", measure)
    run = CanvasRun(tmp_path, Viewport(), parse_design("<p>Original</p>"))
    assert "Passed" in asyncio.run(run.render(rules, restyle=True))
    assert run.preview["source"]["html"] == "<p>Original</p>"
    assert run.preview["source"]["css"].strip() == "p{color:blue}"


@pytest.mark.parametrize(
    "css",
    [
        "@keyframes hop{}",
        "@keyframes {50%{top:3px}}",
        "@keyframes hop{110%{top:3px}}",
        "@keyframes hop{0%,{top:3px}}",
        "@keyframes hop{start{top:3px}}",
        "@keyframes hop{50%{bad declaration}}",
        "@media(min-width:300px){@keyframes hop{50%{bad declaration}}}",
        "@media(min-width:300px){#robot{bad rule}}",
    ],
)
def test_reject_malformed_animation_and_responsive_css(css):
    with pytest.raises(ValueError):
        safe_document(parse_design(f'<style>{css}</style><img id="robot">'))


def test_animation_supports_multiple_keyframe_offsets():
    css = (
        "@media(min-width:300px){@keyframes hop{from,100%{transform:none}"
        "45.5%{transform:translateY(-10px)}}#robot{animation:hop 1s infinite}}"
    )
    document = safe_document(parse_design(f'<style>{css}</style><img id="robot">'))
    assert css in document and "prefers-reduced-motion:reduce" in document


@pytest.mark.skipif(os.getenv("CANVAS_TEST_CHROMIUM") != "1", reason="needs Chromium")
def test_report_missing_animation_and_motion_outside_viewport(tmp_path):
    async def exercise():
        run = CanvasRun(tmp_path, Viewport(), None)
        first = '<style>#robot{animation:hop 2s infinite}</style><img id="robot">'
        assert "Missing @keyframes" in await run.render(first)
        assert run.preview is None
        # Only the narrow stage clips the robot, only at the peak.
        second = "@keyframes hop {38%{transform:translateY(-125px)}}"
        assert "inside the viewport" in await run.render(second, restyle=True)
        assert run.preview is None
        fixed = second.replace("-125px", "-25px")
        assert "Passed" in await run.render(fixed, restyle=True)
        for check in run.preview["checks"]:
            assert check["samples"] > 1 and check["warnings"] == []
            assert check["animations"] == [
                {
                    "name": "hop",
                    "target": "#robot",
                    "duration": 2000,
                    "iterations": None,
                    "changed": True,
                }
            ]

    asyncio.run(exercise())
