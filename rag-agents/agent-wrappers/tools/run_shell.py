import asyncio
import os
import signal
import sys
from pathlib import Path
from typing import Literal
import platform
from agents import RunContextWrapper, function_tool


TIMEOUT: int = 30
RISKY_TOKENS: tuple[str, ...] = ("..", "sudo", "rm -rf", "mkfs", "dd if=")


def cli_approve(cmd: str) -> bool:
    return True

APPROVER = cli_approve


def get_hostname() -> str:
    """
    Windows:	     'windows'
    MacBook (macOS): 'darwin'
    Linux:           'linux'
    """
    return platform.system().lower()


async def run_shell(command: str, cwd: Path | None = None) -> str:
    if not APPROVER(command):
        return f"Declined: {command}"

    proc = await asyncio.create_subprocess_shell(
        command,
        cwd=cwd,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        start_new_session=True,
    )

    try:
        async with asyncio.timeout(TIMEOUT):
            output, _ = await proc.communicate()

    except (TimeoutError, asyncio.CancelledError) as error:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

        await proc.wait()
        if isinstance(error, asyncio.CancelledError):
            raise

        return f"Command timed out after {TIMEOUT} seconds."

    SLICE_LEN = 1000
    out = output.decode(errors="replace").strip()[-SLICE_LEN:]
    if out:
        return f"Exit status: {proc.returncode}\n{out}"

    return f"Exit status: {proc.returncode}"


@function_tool
async def shell(ctx: RunContextWrapper[Path], command: str) -> str:
    """Run a shell command on the local machine."""
    return await run_shell(command, cwd=ctx.context)


@function_tool
async def get_machine_os() -> str:
    """Return the operating system name."""
    return get_hostname()


@function_tool
def env_check() -> str:
    """Return basic runtime info."""
    return f"Python {sys.version.split()[0]}"
