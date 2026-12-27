"""Extract text from the current local preview only, without fetching remote URLs."""

from pathlib import Path

from agents import RunContextWrapper, function_tool
from bs4 import BeautifulSoup


@function_tool
def crawl_markdown(ctx: RunContextWrapper[Path]) -> str:
    """Read headings and text from the current canvas in document order."""
    source = (ctx.context / "index.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(source, "html.parser")
    for heading in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        heading.replace_with(
            "#" * int(heading.name[1]) + " " + heading.get_text(" ", strip=True)
        )
    return soup.get_text("\n", strip=True)[:4000]
