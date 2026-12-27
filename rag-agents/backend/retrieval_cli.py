"""Give one CLI process access to one read-only search on the warm Chroma index."""

import asyncio
import json
import shlex
import sys
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

from starlette.concurrency import run_in_threadpool

from .guards import validate_prompt

runner = import_module("agent-wrappers.tools.run_shell")
SCRIPT = Path(__file__).resolve().parents[1] / "agent-wrappers/tools/rag_retrieval.py"
COMMAND = shlex.join([sys.executable, "-I", str(SCRIPT), "--socket", "index.sock"])


async def retrieve(request, query: str) -> list[dict]:
    # No question, path supplied by the model, cookie, or document goes into a
    # shell command. The CLI can only ask the parent for this workspace's search.
    worker = None

    async def serve(reader, writer):
        try:
            inputs = {"question": request.question, "query": query}
            writer.write(json.dumps(inputs).encode() + b"\n")
            await writer.drain()
            command = json.loads(await reader.readline())
            queries = command["queries"]
            if (
                command["method"] != "rag_retrieval"
                or not isinstance(queries, list)
                or not 1 <= len(queries) <= 2
                or queries[-1] != request.question
            ):
                raise ValueError("Invalid search command.")
            request.queries = [validate_prompt(q) for q in queries]
            passages = await run_in_threadpool(
                request.index.search,
                request.workspace,
                request.queries,
                request.top_k,
                request.top_n,
            )
            writer.write(json.dumps({"count": len(passages)}).encode() + b"\n")
            await writer.drain()
            return passages
        finally:
            writer.close()

    def accept(reader, writer):
        nonlocal worker
        if worker is not None:
            writer.close()
            return
        worker = asyncio.create_task(serve(reader, writer))

    # macOS has a short Unix socket path limit. Only the owner can enter this
    # directory. No HTTP route or second Chroma process is needed.
    with TemporaryDirectory(prefix="rag-", dir="/tmp") as directory:
        cwd = Path(directory)
        async with await asyncio.start_unix_server(accept, cwd / "index.sock"):
            try:
                receipt = await runner.run_shell(COMMAND, cwd=cwd)
                if worker is None or not receipt.startswith("Exit status: 0\n"):
                    raise RuntimeError("Retrieval CLI failed.")
                passages = await worker
                if receipt != f"Exit status: 0\nRetrieved {len(passages)} passages.":
                    raise RuntimeError("Invalid retrieval receipt.")
                return passages
            finally:
                if worker is not None:
                    worker.cancel()
                    await asyncio.gather(worker, return_exceptions=True)


INVENTORY_COMMAND = (
    shlex.join(
        [
            sys.executable,
            "-I",
            str(SCRIPT.with_name("document_inventory.py")),
        ]
    )
    + " > inventory.json"
)


async def inventory(request) -> dict:
    """Use the fixed shell command, keeping names out of argv and truncated stdout."""
    database = await run_in_threadpool(request.index.inventory, request.workspace)
    with TemporaryDirectory(dir=database.parent) as directory:
        cwd = Path(directory)
        receipt = await runner.run_shell(INVENTORY_COMMAND, cwd=cwd)
        if receipt != "Exit status: 0":
            raise RuntimeError("Inventory CLI failed.")
        return json.loads((cwd / "inventory.json").read_text(encoding="utf-8"))
