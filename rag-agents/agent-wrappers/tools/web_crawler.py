import argparse
import asyncio
import re
import os
import shlex
import sys
from importlib import import_module
from pathlib import Path
from urllib.parse import urlparse

from agents import MaxTurnsExceeded, RunContextWrapper, function_tool
from lxml import html as lxml_html
from openai import APIConnectionError, APIStatusError
from trafilatura import extract, extract_metadata, fetch_url

library = Path(__file__).resolve().parents[2]
if str(library) not in sys.path:
    sys.path.insert(0, str(library))

shell = import_module("agent-wrappers.tools.run_shell").shell
wrapper = import_module("agent-wrappers.openai-agent-wrapper.openai_wrapper")

TOC_XPATHS = [
    "//nav",
    "//*[contains(translate(@id, 'TOC', 'toc'), 'toc') or contains(translate(@class, 'TOC', 'toc'), 'toc')]",
    "//*[contains(translate(@class, 'INDEX', 'index'), 'index') and (self::div or self::nav or self::aside or self::ul)]",
]
MAX_PREVIEW_CHARS = 10000


def extract_clean_markdown(raw_html: str, url: str) -> str | None:
    tree = lxml_html.fromstring(raw_html)
    for xpath in TOC_XPATHS:
        for node in tree.xpath(xpath):
            parent = node.getparent()
            if parent is not None:
                parent.remove(node)

    return extract(
        tree,
        url=url,
        output_format="markdown",
        favor_precision=True,
        include_comments=False,
        include_tables=True,
        include_formatting=True,
        include_links=False,
        include_images=False,
    )


def _slug_from_url(url: str) -> str:
    parsed = urlparse(url)
    raw = f"{parsed.netloc}{parsed.path}" or "page"
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw).strip("_")
    return (slug or "page")[:48]


def save_markdown(url: str, filename: str | None = None, directory: Path | None = None) -> Path:
    html = fetch_url(url)
    if not html:
        raise RuntimeError(f"Failed to fetch URL: {url}")

    md = extract_clean_markdown(html, url=url)
    if not md:
        raise ValueError(f"No Markdown content extracted from: {url}")

    meta = extract_metadata(html, default_url=url)
    out_name = filename or f"{_slug_from_url(url)}.md"
    if not out_name.endswith(".md"):
        out_name = f"{out_name}.md"

    out_path = (directory or Path.cwd()) / out_name
    header = f"# {meta.title}\n\nSource: {url}\n\n" if meta and meta.title else f"Source: {url}\n\n"
    out_path.write_text(header + md + "\n", encoding="utf-8")
    return out_path


@function_tool
def crawl_markdown(ctx: RunContextWrapper[Path], url: str, filename: str | None = None) -> str:
    """Fetch a web page, save clean Markdown in the current directory, and return a preview."""
    try:
        saved = save_markdown(url=url, filename=filename, directory=ctx.context)

    except Exception as exc:
        return f"Crawl error: {exc}"

    content = saved.read_text(encoding="utf-8")
    preview = content[:MAX_PREVIEW_CHARS] + ("\n... [truncated]" if len(content) > MAX_PREVIEW_CHARS else "")
    return f"Saved: {saved.resolve()}\nBytes: {saved.stat().st_size}\n\n{preview}"


DEFAULT_URL = "https://docs.python.org/3/library/sqlite3.html"


async def main() -> int:
    parser = argparse.ArgumentParser(description="Crawl a web page and summarize long pages.")
    parser.add_argument("url", nargs="?", default=DEFAULT_URL)
    args = parser.parse_args()

    try:
        configs = Path(os.environ.get("TOOL_SYSTEM_AGENTS_DIR") or library.parent / "AGENTS")
        agent = wrapper.create_agent(
            configs / "main-agent" / "agents.yaml",
            member="web-crawler-summarizer",
            name="long_doc_summarizer",
            tools=[shell],
        )
        from agent_configs import prepare_workspace

        saved = save_markdown(args.url, directory=prepare_workspace(agent._desktop_workspace))
        summary_path = saved.with_name(f"{saved.stem}_summary.md")
        print(f"Saved {saved}. Checking whether a summary is needed…", flush=True)

        printed_text = False

        def print_delta(text):
            nonlocal printed_text
            print(text, end="", flush=True)
            printed_text = printed_text or bool(text.strip())

        run = await wrapper.run_agent(
            agent,
            f"Source file: {shlex.quote(str(saved))}\n"
            f"Summary file: {shlex.quote(str(summary_path))}",
            on_text=print_delta,
        )
        print("" if printed_text else run.final_output)

    except APIConnectionError:
        print("Could not reach the configured chat model.", file=sys.stderr)
        return 1

    except APIStatusError as error:
        print(f"The chat model returned HTTP {error.status_code}.", file=sys.stderr)
        return 1

    except MaxTurnsExceeded:
        print("The agent reached its turn limit while reviewing the Markdown.", file=sys.stderr)
        return 1

    except (OSError, RuntimeError, ValueError) as error:
        print(f"Web crawler failed: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
