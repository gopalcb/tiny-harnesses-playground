"""OpenAI Agents SDK transport to a loopback model."""

import asyncio
import os
import re
import shlex
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import httpx2 as httpx
from agents import OpenAIChatCompletionsModel
from openai import AsyncOpenAI

from agent_configs import MODEL_TIMEOUT_SECONDS


def mlx_model_name(port: int | None) -> str | None:
    """Read only the MLX listener's model name. /v1/models lists the entire cache."""
    if not port or not hasattr(os, "getuid"):
        return None
    try:
        pid = subprocess.check_output(
            [
                "lsof",
                "-nP",
                "-a",
                "-t",
                "-u",
                str(os.getuid()),
                f"-iTCP:{port}",
                "-sTCP:LISTEN",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=0.6,
        ).strip()
        if not pid.isdecimal():
            return None
        command = subprocess.check_output(
            ["ps", "-ww", "-p", pid, "-o", "command="],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=0.6,
        )
        args = iter(shlex.split(command))
        if not any(Path(arg).name == "mlx_lm.server" for arg in args):
            return None
        for arg in args:
            flag, equal, value = arg.partition("=")
            if flag == "--model":
                path = Path(value if equal else next(args, ""))
                # A local Hugging Face snapshot ends in a revision hash.
                name = next(
                    (
                        part.split("--", 2)[-1]
                        for part in path.parts
                        if part.startswith("models--")
                    ),
                    path.name,
                )
                return name if re.fullmatch(r"[\w][\w.+-]{0,127}", name) else None
    except (OSError, subprocess.SubprocessError, ValueError):
        pass  # The status remains usable when process discovery is unavailable.
    return None


class Chat:
    def __init__(self):
        port = int(os.getenv("LOCAL_LLM_MANAGER_CHAT_PORT", "7001"))
        custom = os.getenv("CANVAS_LLM_URL")
        url = urlsplit(custom or f"http://127.0.0.1:{port}/v1")
        if url.scheme not in {"http", "https"} or url.hostname not in {
            "localhost",
            "127.0.0.1",
            "::1",
        }:
            raise ValueError("CANVAS_LLM_URL must point to a local model.")
        self.endpoint = url._replace(path=url.path.rstrip("/") or "/v1").geturl()
        self.model = os.getenv("CANVAS_LLM_MODEL", "default_model")
        self.key = os.getenv("CANVAS_LLM_KEY", "local")
        self.options = (
            None if custom else {"chat_template_kwargs": {"enable_thinking": False}}
        )
        if os.getenv("OLLAMA_NO_THINK") == "1":
            self.options = {"reasoning_effort": "none"}

    async def status(self):
        """Check this chat's configured provider without generating any tokens."""
        base = urlsplit(self.endpoint)
        default = self.model == "default_model"
        name = None if default else Path(self.model).name
        try:
            async with (
                asyncio.timeout(4),
                httpx.AsyncClient(
                    trust_env=False,
                    follow_redirects=False,
                    timeout=2,
                    headers={"Authorization": f"Bearer {self.key}"},
                ) as client,
            ):
                if base.path == "/v1":
                    health = await client.get(base._replace(path="/health").geturl())
                    if health.is_success:
                        data = health.json()
                        if isinstance(data, dict) and data.get("status") in (
                            "error",
                            "unavailable",
                        ):
                            return {"status": "unavailable", "model": name}
                        if (
                            default
                            and isinstance(data, dict)
                            and data.get("status") == "ok"
                        ):
                            name = await asyncio.to_thread(mlx_model_name, base.port)
                            if name:
                                return {"status": "running", "model": name}
                response = await client.get(self.endpoint + "/models")
                response.raise_for_status()
                ids = {
                    entry["id"]
                    for entry in response.json()["data"]
                    if isinstance(entry, dict)
                    and isinstance(entry.get("id"), str)
                    and entry["id"]
                }
                if default and len(ids) == 1:
                    name = Path(next(iter(ids))).name
                available = bool(ids) if default else self.model in ids
                return {
                    "status": "connected" if available else "unavailable",
                    "model": name,
                }
        except (httpx.TransportError, TimeoutError):
            return {"status": "offline", "model": name}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return {"status": "unavailable", "model": name}

    async def answer(self, run, message, history, example):
        async with AsyncOpenAI(
            base_url=self.endpoint,
            api_key=self.key,
            max_retries=0,
            http_client=httpx.AsyncClient(trust_env=False, follow_redirects=False),
            timeout=httpx.Timeout(MODEL_TIMEOUT_SECONDS, connect=3),
        ) as client:
            model = OpenAIChatCompletionsModel(self.model, client)
            return await run.execute(model, self.options, message, history, example)
