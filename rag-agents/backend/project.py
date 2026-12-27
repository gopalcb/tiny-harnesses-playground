"""Repository shell with session-local writes and a live RAG embed command."""

import os
import re
import shlex
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path, PurePosixPath

from .ingestion import MAX_BYTES

ROOT = Path(__file__).resolve().parents[2]
MAX_FILE = 1_000_000
MAX_OUTPUT = 6000
TEXT_TYPES = {
    ".md", ".txt", ".py", ".ts", ".js", ".mjs", ".css", ".html", ".svg",
    ".json", ".yaml", ".yml", ".toml", ".lock", ".command", ".sh", ".service",
}
PROJECT_TYPES = TEXT_TYPES | {".pdf", ".docx"}
SKIP_DIRS = {"node_modules", "dist", "data", "__pycache__", "out-tsc", "venv"}
PRIVATE = re.compile(r"(^|[._-])(credentials?|secrets?|tokens?|private|system_instructions)([._-]|$)", re.I)


class ProjectError(ValueError):
    """A message safe to return to the model and browser."""


def key(name: str) -> str:
    path = PurePosixPath(name)
    if (
        path.is_absolute() or not name or len(name) > 240 or "\\" in name
        or not name.isprintable() or any(p.startswith(".") for p in path.parts)
    ):
        raise ProjectError("Use a relative project path without hidden files or '..'.")
    return str(path)


def project_files(excluded: set[Path]) -> dict[str, Path]:
    """Build the shell view from the checkout, never from user-selected host paths."""
    files = {}
    for parent, dirs, names in os.walk(ROOT):
        folder = Path(parent)
        dirs[:] = [
            d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS
            and not PRIVATE.search(d) and folder / d not in excluded
            and not (folder / d).is_symlink()
        ]
        for name in names:
            path = folder / name
            if (name.startswith(".") or PRIVATE.search(name)
                    or path.suffix.lower() not in PROJECT_TYPES
                    or path.is_symlink() or not path.is_file()):
                continue
            files[path.relative_to(ROOT).as_posix()] = path
    return files


def run_command(args: list[str], data: bytes = b"") -> str:
    """Pass arguments as data to fixed shell code. File contents arrive on stdin."""
    try:
        result = subprocess.run(
            ["/bin/sh", "-c", '"$@"', "project-shell", *args],
            cwd=ROOT, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            input=data, capture_output=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ProjectError("The project command could not finish.") from None
    if result.returncode and not (args[0] == "grep" and result.returncode == 1):
        raise ProjectError("The command failed. Check its arguments.")
    return result.stdout.decode("utf-8", errors="replace")


class Project:
    def __init__(self, index, workspace: str):
        self.index = index
        self.workspace = workspace
        self.database = index.files.directory(workspace) / "drafts.sqlite3"
        self.sources = project_files({index.files.root, index.store.path})

    def _connect(self):
        db = sqlite3.connect(self.database)
        db.execute("CREATE TABLE IF NOT EXISTS drafts (path TEXT PRIMARY KEY, content TEXT NOT NULL)")
        return db

    def _paths(self, db) -> set[str]:
        return self.sources.keys() | {row[0] for row in db.execute("SELECT path FROM drafts")}

    def _read(self, db, path: str, *, embed=False) -> bytes:
        row = db.execute("SELECT content FROM drafts WHERE path=?", (path,)).fetchone()
        if row:
            return row[0].encode()
        source = self.sources.get(path)
        if not source or source.resolve() != source or not source.is_file():
            raise ProjectError("File not found. Use ls or find with a project directory.")
        if not embed and source.suffix.lower() not in TEXT_TYPES:
            raise ProjectError("Use rag embed for PDF or DOCX files.")
        limit = MAX_BYTES if embed else 2 * MAX_FILE
        with source.open("rb") as file:
            data = file.read(limit + 1)
        if len(data) > limit:
            raise ProjectError("File exceeds the size limit for this command.")
        return data

    def read(self, name: str, *, embed=False) -> bytes:
        with closing(self._connect()) as db:
            return self._read(db, key(name), embed=embed)

    def write(self, name: str, text: str, append: bool = False):
        path = key(name)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            paths = self._paths(db)
            if path == "." or any(
                p.startswith(path + "/") or path.startswith(p + "/") for p in paths
            ):
                raise ProjectError("Choose a file path.")
            if append and path in paths:
                text = self._read(db, path).decode("utf-8", errors="replace") + text
            if len(text.encode()) > MAX_FILE:
                raise ProjectError("The draft exceeds 1 MB.")
            db.execute("INSERT OR REPLACE INTO drafts VALUES (?, ?)", (path, text))
            count, size = db.execute(
                "SELECT count(*), sum(length(cast(content AS blob))) FROM drafts"
            ).fetchone()
            if count > 32 or size > 4_000_000:
                raise ProjectError("Draft limit reached (32 files or 4 MB). Remove a draft with rm.")

    def _embed(self, path: str) -> dict:
        # Run against the API's existing index, just like POST /api/rag/documents.
        data = self.read(path, embed=True)
        document = self.index.add(self.workspace, PurePosixPath(path).name, data, replace=False)
        return {"document": document}

    def shell(self, command: str) -> dict:
        if not 0 < len(command) <= 32_000 or "\x00" in command:
            raise ProjectError("Provide a command of up to 32,000 characters.")
        lexer = shlex.shlex(command, posix=True, punctuation_chars="><|;&")
        lexer.whitespace_split = True
        lexer.commenters = ""
        try:
            args = list(lexer)
        except ValueError:
            raise ProjectError("Check the quotes in the command.") from None

        # Support one write followed by embedding that very file in a single call.
        embed = None
        if args[-4:-1] == ["&&", "rag", "embed"]:
            embed = key(args[-1])
            args = args[:-4]
        dest = None
        if len(args) >= 3 and args[-2] in (">", ">>"):
            redirect, dest = args[-2], key(args[-1])
            args = args[:-2]
        if embed and embed != dest:
            raise ProjectError("Write and embed the same file, or use rag embed FILE alone.")
        if not args or any(s in {";", "&&", "&", "|", "||", "<", ">", ">>"} for s in args):
            raise ProjectError("Run one command or write a file followed by && rag embed FILE.")
        match args:
            case ["rag", "embed", path] if dest is None:
                return self._embed(path)
            case ["cp", source, target] if dest is None:
                self.write(target, self.read(source).decode("utf-8", errors="replace"))
                return {"written": key(target)}
            case ["rm", name] if dest is None:
                with closing(self._connect()) as db, db:
                    if not db.execute("DELETE FROM drafts WHERE path=?", (key(name),)).rowcount:
                        raise ProjectError("Only session drafts can be removed.")
                return {"removed": key(name)}
            case _:
                output = self._output(args)
        if dest is not None:
            self.write(dest, output, redirect == ">>")
            return {"written": dest, **(self._embed(dest) if embed else {})}
        return {"output": output[:MAX_OUTPUT], "truncated": len(output) > MAX_OUTPUT}

    def _output(self, args: list[str]) -> str:
        match args:
            case ["pwd"]:
                return ROOT.name
            case ["ls" | "find", *rest] if len(rest) <= 1:
                path = key(rest[0]) if rest else "."
                prefix = "" if path == "." else path + "/"
                entries = set()
                with closing(self._connect()) as db:
                    paths = self._paths(db)
                for name in paths:
                    if name.startswith(prefix):
                        child = name.removeprefix(prefix)
                        first, slash, _ = child.partition("/")
                        entries.add(first + slash if args[0] == "ls" else name)
                return "\n".join(sorted(entries))
            case ["echo", *words]:
                return run_command(["printf", "%s\\n", " ".join(words)])
            case ["printf", fmt, *values]:
                # Never accept dynamic field widths or a format that amplifies output.
                if not values:
                    return run_command(["printf", "%s", fmt.replace("\\n", "\n").replace("\\t", "\t")])
                if fmt not in ("%s", "%s\\n", "%s\n"):
                    raise ProjectError("Use printf '%s\\n' followed by quoted lines.")
                return run_command(args)
            case ["cat" | "wc" | "head" | "tail", name]:
                return run_command([args[0]], self.read(name))
            case ["grep", needle, name]:
                return run_command(["grep", "-nF", "-e", needle], self.read(name))
            case ["sed", "-n", selection, name] if re.fullmatch(r"[1-9]\d{0,5},[1-9]\d{0,5}p", selection):
                return run_command(args[:3], self.read(name))
            case ["head" | "tail", "-n", count, name] if re.fullmatch(r"[0-9]{1,6}", count):
                return run_command(args[:3], self.read(name))
            case _:
                raise ProjectError(
                    "Use rag embed FILE, pwd, ls, find, cat, grep, sed -n 'START,ENDp', "
                    "head, tail, wc, echo, printf, cp or rm."
                )
