"""Validate model HTML/CSS and support offline checks for clients without a live UI."""

import asyncio
import json
import re
from importlib import import_module
from pathlib import Path

import nh3
import tinycss2
from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field

cli = import_module("agent-wrappers.tools.run_shell")
SLOTS = asyncio.Semaphore(2)
TAGS = {
    "div",
    "span",
    "p",
    "section",
    "header",
    "footer",
    "main",
    "aside",
    "article",
    "nav",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "ul",
    "ol",
    "li",
    "dl",
    "dt",
    "dd",
    "strong",
    "em",
    "b",
    "i",
    "u",
    "small",
    "mark",
    "sup",
    "sub",
    "pre",
    "code",
    "kbd",
    "br",
    "hr",
    "blockquote",
    "figure",
    "figcaption",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "th",
    "td",
    "caption",
    "colgroup",
    "col",
    "time",
    "details",
    "summary",
    "progress",
    "meter",
    "button",
    "label",
}
ATTRS = {
    "*": {
        "class",
        "id",
        "title",
        "role",
        "aria-label",
        "colspan",
        "rowspan",
        "value",
        "max",
        "min",
        "open",
        "disabled",
    }
}
# Only the host creates pose-image blobs. User markup cannot supply image sources.
CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' blob:; base-uri 'none'; form-action 'none'"
BASE = """*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%}
body{font:15px/1.45 system-ui,sans-serif;color:#e1e5ec}
:where(body:has(>#robot)){display:grid;overflow-x:clip}
:where(#robot){position:absolute;place-self:center;width:27.6%;height:27.6%;object-fit:contain}
"""
REDUCED = "@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}"


class Viewport(BaseModel):
    width: int = Field(default=800, ge=1, le=4096)
    height: int = Field(default=600, ge=1, le=4096)


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    html: str = Field(max_length=12000)
    css: str = Field(max_length=16000)
    robot: bool


def parse_design(document: str) -> Source:
    """Normalize a single model tool argument into editable source and a trusted image slot."""
    if len(document) > 30000:
        raise ValueError("Simplify the document.")
    document = re.sub(
        r"^\s*```(?:html)?\s*|\s*```\s*$", "", document, flags=re.IGNORECASE
    )
    tree = BeautifulSoup(document, "html.parser")
    if tree.find(["script", "iframe", "object", "base", "link", "form", "svg"]):
        raise ValueError("Use only local HTML and CSS.")
    robot = tree.find(id="robot")
    css = [tag.extract().get_text() for tag in tree.find_all("style")]
    for i, element in enumerate(tree.select("[style]")):
        name = f"inline-{i}"
        selector = element.name if element.name in ("html", "body") else "." + name
        if element is robot:
            selector = "#robot"
        else:
            element["class"] = [*element.get("class", []), name]
        css.append(f"{selector}{{{element.attrs.pop('style')}}}")
    if robot is not None:
        if robot.name != "img" or set(robot.attrs) - {"id", "alt"}:
            raise ValueError('Use <img id="robot"> without src. Style #robot in CSS.')
        robot.decompose()
    if tree.head:
        tree.head.decompose()
    body = tree.body or tree.html or tree
    return Source(
        html=body.decode_contents().strip(), css="\n".join(css), robot=robot is not None
    )


def _validate_rules(css, *, keyframes=False, depth=0):
    """Validate declarations inside media queries and animation stops, too."""
    if depth > 12:
        raise ValueError("Simplify deeply nested CSS.")
    rules = tinycss2.parse_rule_list(css, skip_comments=True, skip_whitespace=True)
    if keyframes and not rules:
        raise ValueError("Supply at least one @keyframes stop.")
    for rule in rules:
        if rule.type == "error" or rule.content is None:
            raise ValueError("Correct malformed CSS rules.")
        if rule.type == "at-rule":
            name = rule.lower_at_keyword
            if keyframes or name not in {"keyframes", "media", "supports", "container"}:
                raise ValueError("Use supported CSS rules only.")
            if name == "keyframes":
                tokens = [token for token in rule.prelude if token.type != "whitespace"]
                if len(tokens) != 1 or tokens[0].type not in {"ident", "string"}:
                    raise ValueError("Give the @keyframes animation a name.")
            _validate_rules(
                rule.content, keyframes=name == "keyframes", depth=depth + 1
            )
            continue
        if keyframes:
            stops = [token for token in rule.prelude if token.type != "whitespace"]
            if len(stops) % 2 != 1 or not all(
                token == ","
                if index % 2
                else (
                    (token.type == "ident" and token.lower_value in {"from", "to"})
                    or (token.type == "percentage" and 0 <= token.value <= 100)
                )
                for index, token in enumerate(stops)
            ):
                raise ValueError("Use from, to or 0% through 100% for animation stops.")
        declarations = tinycss2.parse_declaration_list(
            rule.content, skip_comments=True, skip_whitespace=True
        )
        if any(d.type != "declaration" for d in declarations):
            raise ValueError("Correct malformed CSS declarations.")


def safe_document(source: Source) -> str:
    html, css = source.html.strip(), source.css.strip()
    if not css and not html and not source.robot:
        raise ValueError("Supply a nonempty design.")
    if re.search(
        r"<\s*/?\s*(?:script|iframe|form|link|style|base|object|meta|svg|img)\b|\son\w+\s*=",
        html,
        re.IGNORECASE,
    ):
        raise ValueError(
            "Use a plain HTML fragment without assets, scripts or event attributes."
        )
    clean = nh3.clean(html, tags=TAGS, attributes=ATTRS)
    tree = BeautifulSoup(clean, "html.parser")
    if len(tree.find_all()) > 400 or tree.find(id="robot"):
        raise ValueError(
            "Use at most 400 elements and reserve #robot for the renderer."
        )
    if re.search(r"\sstyle\s*=", html, re.IGNORECASE):
        raise ValueError("Move inline styles to the CSS argument.")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    if re.search(
        r"</|\\|/\*|\b(?:url|image-set|image|src)\s*\(|@(?!media\b|keyframes\b|supports\b|container\b)",
        css,
        re.IGNORECASE,
    ):
        raise ValueError(
            "Use local CSS without URLs, imports, escapes or embedded HTML."
        )
    _validate_rules(css)
    robot = (
        '<img id="robot" src="/canvas-agent/motions/still.webp" alt="Tiny Harness">'
        if source.robot
        else ""
    )
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">'
        f"<style>{BASE}\n{css}\n{REDUCED}</style></head><body>{clean}{robot}</body></html>"
    )


async def measure(document: str, viewport: Viewport, directory: Path):
    payload = json.dumps({"document": document, **viewport.model_dump()}).encode()
    async with SLOTS:
        report = await cli.run_shell("canvas check", directory, payload=payload)
    return json.loads(report)
