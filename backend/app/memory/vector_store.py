"""Semantic index layer.

SQLite holds the authoritative records; this index only maps record IDs to vectors.
Backends (chosen by VECTOR_BACKEND):
  * chroma - ChromaDB PersistentClient (if `chromadb` is installed)
  * local  - built-in persistent JSON index (no extra dependencies)
  * disabled
Embeddings (EMBEDDING_BACKEND): sentence-transformers if installed, else a
deterministic hashing embedder (token + bigram feature hashing, L2-normalised).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from app.config import settings

log = logging.getLogger("resolveiq.vector")

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "was", "with", "at", "by",
         "from", "be", "are", "this", "that", "it", "as"}


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


class Embedder(ABC):
    name: str
    dim: int

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        ...


class HashingEmbedder(Embedder):
    name = "hashing-384"
    dim = 384

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            toks = tokenize(text)
            feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
            for f in feats:
                h = int(hashlib.md5(f.encode()).hexdigest(), 16)
                vec[h % self.dim] += 1.0 if (h >> 8) % 2 == 0 else -1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out


class SentenceTransformerEmbedder(Embedder):  # pragma: no cover - optional heavy dependency
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(model_name)
        self.name = f"st:{model_name}"
        self.dim = self.model.get_sentence_embedding_dimension()

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self.model.encode(texts, normalize_embeddings=True)]


def build_embedder() -> Embedder:
    choice = settings.embedding_backend
    if choice in ("auto", "sentence-transformers"):
        try:
            return SentenceTransformerEmbedder(settings.embedding_model)
        except Exception as exc:  # ImportError, model download failure, ...
            if choice == "sentence-transformers":
                log.warning("sentence-transformers unavailable (%s); using hashing embedder", exc)
    return HashingEmbedder()


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))  # vectors are normalised


class VectorStore(ABC):
    backend: str

    @abstractmethod
    def upsert(self, ids: list[str], texts: list[str], metadatas: list[dict]) -> None: ...

    @abstractmethod
    def query(self, text: str, k: int, where: Optional[dict] = None) -> list[tuple[str, float]]: ...

    @abstractmethod
    def delete(self, ids: list[str]) -> None: ...

    @abstractmethod
    def reset(self) -> None: ...

    @abstractmethod
    def count(self) -> int: ...


class LocalVectorStore(VectorStore):
    """Persistent JSON-file vector index. Upserts are keyed by ID, so re-indexing the
    same record never creates duplicate vectors."""
    backend = "local"

    def __init__(self, directory: Path, embedder: Embedder):
        self.path = directory / "local_index.json"
        self.embedder = embedder
        self._lock = threading.Lock()
        directory.mkdir(parents=True, exist_ok=True)
        self._data: dict[str, dict] = {}
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if raw.get("embedder") == embedder.name:
                self._data = raw.get("items", {})

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"embedder": self.embedder.name, "items": self._data}), encoding="utf-8")
        tmp.replace(self.path)

    def upsert(self, ids, texts, metadatas):
        vecs = self.embedder.embed(texts)
        with self._lock:
            for i, v, m in zip(ids, vecs, metadatas):
                self._data[i] = {"v": v, "m": m}
            self._save()

    def query(self, text, k, where=None):
        q = self.embedder.embed([text])[0]
        scored = []
        for i, item in self._data.items():
            if where and any(item["m"].get(key) != val for key, val in where.items()):
                continue
            scored.append((i, max(0.0, cosine(q, item["v"]))))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:k]

    def delete(self, ids):
        with self._lock:
            for i in ids:
                self._data.pop(i, None)
            self._save()

    def reset(self):
        with self._lock:
            self._data = {}
            self._save()

    def count(self):
        return len(self._data)


class ChromaVectorStore(VectorStore):  # pragma: no cover - optional dependency
    backend = "chroma"

    def __init__(self, directory: Path, embedder: Embedder):
        import chromadb
        directory.mkdir(parents=True, exist_ok=True)
        self.embedder = embedder
        self.client = chromadb.PersistentClient(path=str(directory / "chroma"))
        self.col = self.client.get_or_create_collection(
            "resolveiq_incidents", metadata={"hnsw:space": "cosine", "embedder": embedder.name})

    def upsert(self, ids, texts, metadatas):
        self.col.upsert(ids=ids, documents=texts, metadatas=metadatas, embeddings=self.embedder.embed(texts))

    def query(self, text, k, where=None):
        n = self.col.count()
        if n == 0:
            return []
        res = self.col.query(query_embeddings=self.embedder.embed([text]), n_results=min(k, n),
                             where=where or None)
        return [(i, max(0.0, 1.0 - d)) for i, d in zip(res["ids"][0], res["distances"][0])]

    def delete(self, ids):
        self.col.delete(ids=ids)

    def reset(self):
        self.client.delete_collection("resolveiq_incidents")
        self.col = self.client.get_or_create_collection("resolveiq_incidents", metadata={"hnsw:space": "cosine"})

    def count(self):
        return self.col.count()


# Why the configured backend could not be used (read by MemoryService.status).
last_fallback_reason: Optional[str] = None


def build_vector_store() -> Optional[VectorStore]:
    global last_fallback_reason
    last_fallback_reason = None
    choice = settings.vector_backend
    if choice == "disabled":
        return None
    if choice == "hindsight":
        try:
            from app.memory.hindsight_store import build_hindsight_store
            return build_hindsight_store()
        except Exception as exc:
            last_fallback_reason = f"Hindsight unavailable at {settings.hindsight_url} ({type(exc).__name__}: {exc}); using local index"
            log.warning(last_fallback_reason)
    directory = settings.resolve_path(settings.vector_dir)
    embedder = build_embedder()
    if choice in ("auto", "chroma"):
        try:
            return ChromaVectorStore(directory, embedder)
        except Exception as exc:
            if choice == "chroma":
                log.warning("ChromaDB unavailable (%s); falling back to local index", exc)
    return LocalVectorStore(directory, embedder)
