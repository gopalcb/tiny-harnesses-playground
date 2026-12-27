"""Read a single-agent configuration or the named entries in a shared YAML file."""
import json
import os
import re
from pathlib import Path
import yaml

MODEL_TIMEOUT_SECONDS = 5 * 60


def json_setting(value, directory):
    if isinstance(value, str):
        return json.loads((directory / value).read_text(encoding="utf-8"))
    return value


def read_agents(text):
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        location = f" on line {mark.line + 1}" if mark else ""
        raise ValueError(f"Invalid YAML{location}.") from None

    if not isinstance(document, dict):
        raise ValueError("Expected an agent configuration mapping.")

    entries = document.get("agents", {None: document})
    if not isinstance(entries, dict) or not entries:
        raise ValueError("agents must be a nonempty mapping.")

    result = {}
    for member, config in entries.items():
        if "agents" in document and (
            not isinstance(member, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", member)
        ):
            raise ValueError("Agent keys must use lowercase letters, digits and single hyphens.")

        if not isinstance(config, dict):
            raise ValueError("Each agent must be a YAML mapping.")

        name = member or config.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Enter an agent name.")

        metadata = config.get("metadata", {})
        if not isinstance(metadata, dict) or not isinstance(
            metadata.get("system_instructions", ""), str
        ):
            raise ValueError("metadata.system_instructions must be text.")

        if "reasoning" in config and not isinstance(config["reasoning"], bool):
            raise ValueError("Set reasoning to true or false.")

        if "max_turns" in config:
            limit = config["max_turns"]
            if type(limit) is not int or limit < 1:
                raise ValueError("Set max_turns to a positive whole number.")

        if config.get("permission") not in (None, "", "full"):
            raise ValueError("Set permission to full or leave it empty.")

        workspace = config.get("workspace_dir")
        if workspace is not None and (not isinstance(workspace, str) or "\x00" in workspace):
            raise ValueError("Set workspace_dir to a directory path or leave it empty.")

        result[member] = {**config, "name": name}

    return result


def workspace_directory(config, config_path, agents_dir=None):
    configured = (config.get("workspace_dir") or "").strip()
    if configured:
        return (config_path.parent / Path(configured).expanduser()).resolve()

    if agents_dir is None:
        agents_dir = next(
            (parent for parent in config_path.resolve().parents if parent.name == "AGENTS"),
            Path(os.environ.get("TOOL_SYSTEM_AGENTS_DIR") or Path(__file__).resolve().parents[1] / "AGENTS")
        )

    name = config["name"].strip().replace("/", "-").strip(".") or "agent"
    return agents_dir.resolve().parent / "AGENT_WORKSPACE" / name


def prepare_workspace(directory):
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise ValueError(f"Could not open agent workspace {directory}: {error.strerror}") from None

    return directory
