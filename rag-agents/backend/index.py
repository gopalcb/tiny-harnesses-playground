"""Coordinate document operations and keep each retrieval on one consistent revision."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from threading import Lock

from .chromadb import ChromaStore, document_info
from .embedding import EmbeddingService
from .ingestion import UploadError, check_upload
from .retrieval import Retriever
from .storage import SessionFiles


class Index:
    def __init__(
        self,
        path: Path,
        *,
        lightweight: bool = False,
        chunking: str | None = None,
        chroma_path: Path | None = None,
    ):
        self.embeddings = EmbeddingService(lightweight=lightweight, chunking=chunking)
        self.files = SessionFiles(path, lightweight)
        self.store = ChromaStore(
            chroma_path or path / "chroma", lightweight=lightweight
        )
        self.retriever = Retriever(self.store, self.embeddings)
        self._lock = Lock()

    @property
    def chunking(self) -> str:
        return self.embeddings.chunking

    def list(self, workspace: str) -> list[dict]:
        with self._lock:
            return self.store.list(workspace)

    def inventory(self, workspace: str) -> Path:
        # Reconcile after a crash between a Chroma mutation and the SQLite commit.
        with self._lock:
            return self.files.sync(workspace, self.store.list(workspace))

    def delete(self, workspace: str, doc_id: str) -> bool:
        with self._lock:
            if not self.store.delete(workspace, doc_id):
                return False
            self.files.sync(workspace, self.store.list(workspace))
            return True

    def add(self, workspace: str, name: str, data: bytes, *, replace: bool = True) -> dict:
        name = check_upload(name, data)
        doc_id = sha256(f"{workspace}\0{name}".encode()).hexdigest()
        digest = sha256(data).hexdigest()
        with self._lock:
            files = {m["id"]: m for m in self.store.files(workspace)}
            previous = files.pop(doc_id, None)
            if (
                previous
                and previous["sha256"] == digest
                and previous.get("chunker", "fixed-v1") == self.embeddings.chunker
            ):
                return document_info(previous)
            if previous and not replace:
                raise UploadError("That filename is already embedded. Choose a different name.")
            leaves = self.embeddings.chunks(name, data)
            if (
                len(files) >= 32
                or sum(m["chunks"] for m in files.values()) + len(leaves) > 4000
            ):
                raise UploadError(
                    "Remove a document first. The limit is 32 files and 4,000 chunks."
                )
            file = {
                "id": doc_id,
                "name": name,
                "size": len(data),
                "chunks": len(leaves),
                "chunker": self.embeddings.chunker,
            }
            vectors = self.embeddings.encode([leaf for leaf, _ in leaves])
            result = self.store.upsert(
                workspace, file, digest, leaves, vectors, previous
            )
            self.files.sync(
                workspace, [document_info(m) for m in files.values()] + [result]
            )
            return result

    def search(
        self, workspace: str, queries: list[str], top_k: int, top_n: int
    ) -> list[dict]:
        with self._lock:
            return self.retriever.search(workspace, queries, top_k, top_n)
