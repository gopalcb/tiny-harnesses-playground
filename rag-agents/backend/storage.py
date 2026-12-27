"""Local runtime files and per-page session directories, outside the web root."""

import logging
import re
import secrets
import sqlite3
from contextlib import closing, contextmanager
from hashlib import sha256
from logging.handlers import RotatingFileHandler
from pathlib import Path


class SessionFiles:
    def __init__(self, root: Path, lightweight: bool):
        self.root = root.resolve()
        self.sessions = self.root / "sessions"
        self.mode = "hash" if lightweight else "minilm"
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.sessions.mkdir(mode=0o700, exist_ok=True)

    def create(self) -> str:
        token = secrets.token_hex(32)
        workspace = sha256(token.encode()).hexdigest()
        (self.sessions / workspace).mkdir(mode=0o700)
        return token

    def resolve(self, token: str) -> str | None:
        if not re.fullmatch(r"[0-9a-f]{64}", token):
            return None
        workspace = sha256(token.encode()).hexdigest()
        return workspace if (self.sessions / workspace).is_dir() else None

    def directory(self, workspace: str) -> Path:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", workspace):
            raise ValueError("Invalid workspace.")
        directory = self.sessions / workspace / self.mode
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        return directory

    def sync(self, workspace: str, documents: list[dict]) -> Path:
        """Publish a complete inventory of active files in one transaction."""
        path = self.directory(workspace) / "metadata.sqlite3"
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, size INTEGER NOT NULL,
                chunks INTEGER NOT NULL, chunking TEXT NOT NULL
            )""")
            db.execute("DELETE FROM documents")
            db.executemany(
                "INSERT INTO documents VALUES (:id, :name, :size, :chunks, :chunking)",
                documents,
            )
        return path


@contextmanager
def runtime_log(root: Path, logger: logging.Logger):
    directory = root / "logs"
    directory.mkdir(mode=0o700, exist_ok=True)
    handler = RotatingFileHandler(
        directory / "rag.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    previous = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    try:
        yield
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)
        handler.close()
