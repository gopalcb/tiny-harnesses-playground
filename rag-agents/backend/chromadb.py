"""Persistent Chroma collections with workspace and document revision filters."""

from __future__ import annotations

from pathlib import Path

from chromadb import PersistentClient
from chromadb.config import Settings


def document_info(meta):
    # Records from before semantic chunking were all fixed-size.
    return {key: meta[key] for key in ("id", "name", "size", "chunks")} | {
        "chunking": meta.get("chunker", "fixed-v1").split("-")[0]
    }


class ChromaStore:
    def __init__(self, path: Path, *, lightweight: bool):
        self.path = path.resolve()
        self._client = PersistentClient(
            path=str(path), settings=Settings(anonymized_telemetry=False)
        )
        # Separate collections prevent accidental comparison of different vector spaces.
        self._collection = self._client.get_or_create_collection(
            name="rag_hash_v1" if lightweight else "rag_minilm_v1",
            embedding_function=None,
            configuration={"hnsw": {"space": "cosine"}},
        )

    def files(self, workspace: str) -> list[dict]:
        return self._collection.get(
            where={"$and": [{"workspace": workspace}, {"chunk": 1}]},
            include=["metadatas"],
        )["metadatas"]

    def list(self, workspace: str) -> list[dict]:
        return [document_info(m) for m in self.files(workspace)]

    def delete(self, workspace: str, doc_id: str) -> bool:
        if not any(m["id"] == doc_id for m in self.files(workspace)):
            return False
        self._collection.delete(where={"$and": [{"workspace": workspace}, {"id": doc_id}]})
        return True

    def upsert(self, workspace, file, digest, leaves, embeddings, previous):
        doc_id = file["id"]
        revision = f"{doc_id}:{digest}:{file['chunker']}"
        self._collection.upsert(
            ids=[f"{doc_id}-{i}" for i in range(1, len(leaves) + 1)],
            documents=[leaf for leaf, _ in leaves],
            embeddings=embeddings,
            metadatas=[
                {
                    **file,
                    "workspace": workspace,
                    "sha256": digest,
                    "revision": revision,
                    "chunk": i,
                    "parent": parent,
                }
                for i, (_, parent) in enumerate(leaves, 1)
            ],
        )
        if previous and previous["chunks"] > len(leaves):
            self._collection.delete(
                where={
                    "$and": [
                        {"workspace": workspace},
                        {"id": doc_id},
                        {"chunk": {"$gt": len(leaves)}},
                    ]
                }
            )
        return document_info(file)

    def active(self, workspace: str) -> WorkspaceReader | None:
        # Chunk 1 identifies the active revision even if cleanup was interrupted
        # after a replacement shortened the file.
        revisions = [m["revision"] for m in self.files(workspace)]
        if not revisions:
            return None
        return WorkspaceReader(self._collection, workspace, revisions)


class WorkspaceReader:
    """Apply the same scope to lexical candidates, dense neighbors and source text."""

    def __init__(self, collection, workspace: str, revisions: list[str]):
        self._collection = collection
        self._where = {"$and": [{"workspace": workspace}, {"revision": {"$in": revisions}}]}

    def documents(self) -> dict[str, str]:
        rows = self._collection.get(where=self._where, include=["documents"])
        return dict(zip(rows["ids"], rows["documents"]))

    def neighbors(self, vectors, limit: int) -> list[list[str]]:
        return self._collection.query(
            where=self._where, query_embeddings=vectors, n_results=limit, include=[]
        )["ids"]

    def metadata(self, keys: list[str]) -> dict[str, dict]:
        rows = self._collection.get(ids=keys, where=self._where, include=["metadatas"])
        return dict(zip(rows["ids"], rows["metadatas"]))
