"""Hindsight memory backend (https://hindsight.vectorize.io).

Hindsight is an agent-memory server: ResolveIQ *retains* every resolved incident
(root cause, action taken and its verified outcome) into a Hindsight memory bank,
*recalls* similar experiences when a new incident arrives, and asks Hindsight to
*reflect* on what has worked before.

Division of responsibility:
  * SQLite stays the system of record for outcome status, versions and audit.
  * Hindsight does the retrieval (semantic + keyword + entity graph + temporal)
    and produces an advisory reflection shown to the engineer.
  * Ranking decisions still use only verified outcomes, so an LLM-written
    reflection can never turn an unverified fix into a "proven" one.

The Hindsight client is async (aiohttp). ResolveIQ's endpoints are sync and the
app's startup runs inside an event loop, so every call goes through one private
event loop on a background thread.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Optional

from app.config import settings
from app.memory.vector_store import VectorStore

log = logging.getLogger("resolveiq.hindsight")

BANK_MISSION = (
    "Incident-response memory for ResolveIQ. Each memory is a past production incident: its symptoms, "
    "the confirmed root cause, the remediation action taken and whether that action was verified to work. "
    "Help engineers learn which fixes succeeded or failed for the same root cause."
)


class _LoopThread:
    """A private asyncio loop on a daemon thread, so sync code can await safely."""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="hindsight-loop", daemon=True)
        self.thread.start()

    def run(self, coro, timeout: float):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)


def _str_meta(meta: dict) -> dict[str, str]:
    return {k: str(v) for k, v in meta.items() if v is not None}


class HindsightVectorStore(VectorStore):
    backend = "hindsight"

    def __init__(self, base_url: str, bank_id: str, api_key: Optional[str] = None,
                 timeout: float = 60.0, client: Any = None, retain_async: bool = False):
        self.base_url, self.bank_id, self.timeout = base_url, bank_id, timeout
        self.retain_async = retain_async
        self._loop = _LoopThread()
        if client is None:
            from hindsight_client import Hindsight  # optional dependency
            client = self._loop.run(self._make_client(Hindsight, base_url, api_key, timeout), timeout)
        self.client = client
        # Fail fast if the server is unreachable, so the caller can fall back.
        try:
            version = self._run(self.client.aget_version())
        except Exception:
            self.close()
            raise
        self.server_version = getattr(version, "api_version", None)
        try:
            self._run(self.client.acreate_bank(bank_id=bank_id, mission=BANK_MISSION))
        except Exception as exc:  # bank already exists, or the server auto-creates banks on retain
            log.debug("create_bank skipped: %s", exc)

    @staticmethod
    async def _make_client(cls, base_url, api_key, timeout):
        # Created inside the private loop so its aiohttp session belongs to that loop.
        return cls(base_url=base_url, api_key=api_key or None, timeout=timeout, user_agent="resolveiq")

    def _run(self, coro):
        return self._loop.run(coro, self.timeout)

    # ------------------------------------------------------------------ VectorStore
    def upsert(self, ids, texts, metadatas):
        for rid, text, meta in zip(ids, texts, metadatas):
            tags = [f"category:{meta.get('category')}", f"outcome:{meta.get('outcome_status')}",
                    f"cause:{meta.get('root_cause_key')}"]
            self._run(self.client.aretain(
                bank_id=self.bank_id, content=text, document_id=rid, update_mode="replace",
                context="A resolved production incident and the verified outcome of the fix that was applied",
                metadata=_str_meta({"record_id": rid, **meta}), tags=tags,
                **({"retain_async": True} if self.retain_async else {})))

    def existing_ids(self) -> set[str]:
        """Document ids Hindsight has finished storing (queued or failed retains are not listed)."""
        ids: set[str] = set()
        cursor = None
        while True:
            kwargs = {"limit": 1000}
            if cursor:
                kwargs["cursor"] = cursor
            resp = self._run(self.client.documents.list_documents(self.bank_id, **kwargs))
            ids.update(item.id for item in (getattr(resp, "items", None) or []))
            cursor = getattr(resp, "next_cursor", None)
            if not cursor:
                return ids

    def query(self, text, k, where=None):
        resp = self._run(self.client.arecall(bank_id=self.bank_id, query=text, max_tokens=4096, budget="mid"))
        best: dict[str, float] = {}
        results = list(getattr(resp, "results", None) or [])
        for rank, r in enumerate(results):
            rid = (r.metadata or {}).get("record_id") or r.document_id
            if not rid:
                continue
            scores = getattr(r, "scores", None)
            raw = None
            if scores is not None:
                raw = scores.semantic if scores.semantic is not None else scores.final
            # Fall back to rank when the server returns no comparable score.
            score = float(raw) if raw is not None else 1.0 - rank / max(len(results), 1)
            best[rid] = max(best.get(rid, 0.0), min(1.0, max(0.0, score)))
        return sorted(best.items(), key=lambda x: x[1], reverse=True)[:k]

    def delete(self, ids):
        for rid in ids:
            self._run(self.client.documents.delete_document(self.bank_id, rid))

    def reset(self):
        try:
            self._run(self.client.banks.delete_bank(self.bank_id))
        except Exception as exc:
            log.debug("delete_bank skipped: %s", exc)
        try:
            self._run(self.client.acreate_bank(bank_id=self.bank_id, mission=BANK_MISSION))
        except Exception as exc:
            log.debug("create_bank skipped: %s", exc)

    def count(self):
        resp = self._run(self.client.documents.list_documents(self.bank_id, limit=1))
        return int(resp.total)

    # ------------------------------------------------------------------ extras
    def close(self) -> None:
        aclose = getattr(self.client, "aclose", None)
        if aclose is not None:
            try:
                self._loop.run(aclose(), 5)
            except Exception as exc:
                log.debug("close failed: %s", exc)
        self._loop.loop.call_soon_threadsafe(self._loop.loop.stop)

    def reflect(self, question: str, context: Optional[str] = None) -> str:
        resp = self._run(self.client.areflect(bank_id=self.bank_id, query=question, context=context, budget="low"))
        return resp.text


def build_hindsight_store() -> HindsightVectorStore:
    return HindsightVectorStore(settings.hindsight_url, settings.hindsight_bank,
                                settings.hindsight_api_key, settings.hindsight_timeout,
                                retain_async=settings.hindsight_retain_async)
