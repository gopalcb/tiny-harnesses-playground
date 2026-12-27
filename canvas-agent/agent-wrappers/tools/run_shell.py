"""Canvas adaptation of agent-wrappers/tools/run_shell.py.

Only fixed diagnostic commands and the renderer can run. Untrusted code is stdin data.
"""

import asyncio
import os
import platform
import signal
import sys
from pathlib import Path

from agents import RunContextWrapper, function_tool

ROOT = Path(__file__).resolve().parents[2]
COMMANDS = {
    "ls": ("/bin/ls", "-1"),
    "wc": ("/usr/bin/wc", "-c", "index.html", "style.css"),
    "cat index.html": ("/bin/cat", "index.html"),
    "cat style.css": ("/bin/cat", "style.css"),
}


async def run_shell(command: str, cwd: Path, *, payload: bytes = b"") -> str:
    if command == "canvas check":
        argv = (sys.executable, "-I", str(ROOT / "backend" / "preview_cli.py"))
    elif command in COMMANDS:
        argv = COMMANDS[command]
    else:
        raise ValueError("Unknown canvas command")
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        start_new_session=True,
        env={
            k: os.environ[k]
            for k in ("HOME", "PATH", "TMPDIR", "PLAYWRIGHT_BROWSERS_PATH")
            if k in os.environ
        },
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(18):
            output, _ = await proc.communicate(payload)
    except (TimeoutError, asyncio.CancelledError):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await proc.wait()
        raise
    if proc.returncode:
        raise RuntimeError("Canvas command failed")
    return output.decode(errors="replace")[:8192]


@function_tool
async def shell(ctx: RunContextWrapper[Path], command: str) -> str:
    """Inspect the current canvas files. Only ls, wc, cat index.html or cat style.css."""
    if command not in COMMANDS:
        return "Allowed commands: " + ", ".join(COMMANDS)
    return await run_shell(command, ctx.context)


@function_tool
def get_machine_os() -> str:
    """Return the operating system name."""
    return platform.system().lower()


@function_tool
def env_check() -> str:
    """Return the Python runtime version."""
    return f"Python {sys.version.split()[0]}"
