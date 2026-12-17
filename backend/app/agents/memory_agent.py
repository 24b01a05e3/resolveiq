"""Agent 2 - Memory Management & Continuous Learning Agent.

Retrieves similar historical incidents (semantic + structured), separates verified
from unverified outcomes, and produces per-action outcome statistics that Agent 3
uses for ranking. Learning writes happen through `learn_from_postmortem`, which only
stores verified outcomes as success/failure.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.config import settings
from app.memory.service import MemoryService, get_memory_service
from app.schemas import MemoryOutput, MemoryQuery


class MemoryAgent(BaseAgent[MemoryQuery, MemoryOutput]):
    name = "memory_learning"
    task = "Retrieve similar incidents and verified resolution outcomes"

    def __init__(self, memory: Optional[MemoryService] = None, **kw):
        super().__init__(**kw)
        self._memory = memory

    @property
    def memory(self) -> MemoryService:
        return self._memory or get_memory_service()

    def summarize_input(self, q: MemoryQuery) -> str:
        return f"category={q.category} service={q.service} hypotheses={[h.cause_key for h in q.root_causes]}"

    def summarize_output(self, o: MemoryOutput) -> str:
        s = sum(a.verified_successes for a in o.action_stats.values())
        f = sum(a.verified_failures for a in o.action_stats.values())
        return (f"{len(o.similar_incidents)} similar incidents ({o.retrieval_mode}); "
                f"verified successes={s}, failures={f}; actions={list(o.action_stats)}")

    def execute(self, q: MemoryQuery, db: Session) -> MemoryOutput:
        out = self.memory.retrieve(db, q)
        for key, st in out.action_stats.items():
            direction = ("promotes" if st.weighted_outcome_score > 0 else
                         "demotes" if st.weighted_outcome_score < 0 else "does not change")
            out.notes.append(f"History {direction} '{key}' (outcome score {st.weighted_outcome_score:+.2f}): "
                             f"{st.explanation}")
        if not out.similar_incidents:
            out.notes.append("No similar historical incidents found; recommendations rely on runbooks only.")
        if out.memory_backend == "hindsight":
            out.notes.append("Similar incidents recalled from the Hindsight memory bank "
                             f"'{settings.hindsight_bank}' (semantic, keyword, entity and temporal retrieval).")
            if settings.hindsight_reflect:
                self._reflect(q, out)
        return out

    def _reflect(self, q: MemoryQuery, out: MemoryOutput) -> None:
        causes = ", ".join(h.cause for h in q.root_causes) or "unknown"
        question = (f"A new {q.category} incident on {q.service}: {q.description[:400]} "
                    f"Suspected root cause: {causes}. Based on past incidents, which remediation actions "
                    "worked, which failed, and what should the engineer watch out for?")
        try:
            out.reflection = self.memory.reflect(
                question, context="Only cite outcomes recorded as verified; say so when history is thin.")
        except Exception as exc:  # advisory only: the pipeline never depends on it
            out.reflection_error = f"{type(exc).__name__}: {exc}"[:300]

