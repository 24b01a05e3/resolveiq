"""Memory service: SQLite (authoritative) + semantic index (retrieval aid).

Responsibilities: store historical resolutions with outcome lifecycle, prevent
duplicates, retrieve + rank similar incidents with a transparent score, compute
per-action verified outcome statistics, correct memory with version history,
rebuild the vector index from SQLite, and record degraded states.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.memory import vector_store as vs_module
from app.memory.vector_store import VectorStore, build_vector_store, tokenize
from app.models import HistoricalResolution, MemoryFeedback, SystemEvent
from app.schemas import (
    VERIFIED_OUTCOMES, ActionOutcomeStats, MemoryOutput, MemoryQuery, OutcomeStatus,
    ScoreFactor, SimilarIncident,
)

log = logging.getLogger("resolveiq.memory")

# Transparent ranking weights (sum to 1.0)
WEIGHTS = {
    "semantic_similarity": 0.35,
    "root_cause_match": 0.30,
    "category_match": 0.10,
    "service_match": 0.10,
    "environment_compatibility": 0.10,
    "evidence_quality": 0.05,
}
RELEVANCE_THRESHOLD = 0.35  # minimum relevance for a record to influence outcome stats
# Smoothing: verified outcomes are averaged together with one neutral "prior" observation,
# so one success gives a moderate boost and each further verified outcome strengthens it.
PRIOR_WEIGHT = 1.0


def content_hash(incident_ref: str, root_cause_key: str, action_key: str, outcome: str, description: str) -> str:
    raw = "|".join([incident_ref.strip().upper(), root_cause_key, action_key, outcome,
                    " ".join(tokenize(description))])
    return hashlib.sha256(raw.encode()).hexdigest()


def record_document(r: HistoricalResolution) -> str:
    return (f"{r.title}. {r.description}. Category: {r.category}. Service: {r.service}. "
            f"Root cause: {r.root_cause}. Resolution: {r.solution_title}. Outcome: {r.outcome_status}.")


def jaccard(a: str, b: str) -> float:
    sa, sb = set(tokenize(a)), set(tokenize(b))
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


class DuplicateMemoryError(ValueError):
    pass


class MemoryService:
    def __init__(self, vector_store: Optional[VectorStore] = None, *, auto_build: bool = True):
        self.degraded_reason: Optional[str] = None
        if vector_store is not None or not auto_build:
            self.vector = vector_store
        else:
            try:
                self.vector = build_vector_store()
                self.degraded_reason = vs_module.last_fallback_reason
            except Exception as exc:  # never lose the app because of the index
                self.vector = None
                self.degraded_reason = f"vector store init failed: {exc}"

    @property
    def backend(self) -> str:
        return getattr(self.vector, "backend", "disabled")

    def reflect(self, question: str, context: Optional[str] = None) -> str:
        """Ask the memory backend to reason over past incidents (Hindsight only). Advisory text."""
        fn = getattr(self.vector, "reflect", None)
        if fn is None:
            raise RuntimeError(f"reflection needs the Hindsight backend (current: {self.backend})")
        return fn(question, context)

    # ------------------------------------------------------------------ status
    def _record_degraded(self, db: Session, message: str) -> None:
        self.degraded_reason = message
        log.warning("memory degraded: %s", message)
        db.add(SystemEvent(component="vector_memory", level="DEGRADED", message=message))
        db.flush()

    def status(self, db: Session) -> dict:
        total = db.scalar(select(HistoricalResolution.id).limit(1)) is not None
        records = db.query(HistoricalResolution).filter_by(is_active=True).count()
        indexed = db.query(HistoricalResolution).filter_by(is_active=True, vector_indexed=True).count()
        vcount = None
        try:
            vcount = self.vector.count() if self.vector else None
        except Exception as exc:
            self.degraded_reason = f"vector count failed: {exc}"
        return {
            "vector_backend": getattr(self.vector, "backend", "disabled"),
            "embedder": getattr(getattr(self.vector, "embedder", None), "name", None),
            "vector_count": vcount,
            "sqlite_active_records": records,
            "sqlite_indexed_records": indexed,
            "degraded": self.vector is None or self.degraded_reason is not None,
            "degraded_reason": self.degraded_reason or (None if self.vector else "vector index disabled"),
            "has_records": total,
            "configured_backend": settings.vector_backend,
            "hindsight": ({"url": settings.hindsight_url, "bank": settings.hindsight_bank,
                           "server_version": getattr(self.vector, "server_version", None),
                           "connected": self.backend == "hindsight"}
                          if settings.vector_backend == "hindsight" else None),
        }

    # ------------------------------------------------------------------ write
    def add_resolution(self, db: Session, *, actor: str = "system", **fields) -> HistoricalResolution:
        outcome = fields["outcome_status"]
        if outcome not in {o.value for o in OutcomeStatus}:
            raise ValueError(f"invalid outcome status {outcome}")
        h = content_hash(fields["incident_ref"], fields["root_cause_key"], fields["action_key"],
                         outcome, fields["description"])
        if db.scalar(select(HistoricalResolution).where(HistoricalResolution.content_hash == h)):
            raise DuplicateMemoryError(f"duplicate memory record for {fields['incident_ref']}")
        # One active record per (incident, action): an incident that tried a fix that failed and
        # then one that worked is remembered as two lessons, never the same action twice.
        if fields.get("source_incident_id") and db.scalar(
                select(HistoricalResolution).where(
                    HistoricalResolution.source_incident_id == fields["source_incident_id"],
                    HistoricalResolution.action_key == fields["action_key"],
                    HistoricalResolution.is_active.is_(True))):
            raise DuplicateMemoryError("incident already has an active memory record for this action")
        rec = HistoricalResolution(content_hash=h, **fields)
        if outcome in VERIFIED_OUTCOMES and rec.verified_at is None:
            rec.verified_at = datetime.now(timezone.utc)
        db.add(rec)
        db.flush()
        db.add(MemoryFeedback(historical_resolution_id=rec.id, action="CREATED", actor=actor,
                              new_values={"outcome_status": outcome, "action_key": rec.action_key},
                              reason=f"source={rec.source}", version=1))
        self.index_record(db, rec)
        return rec

    def index_record(self, db: Session, rec: HistoricalResolution) -> bool:
        if self.vector is None:
            rec.vector_indexed = False
            return False
        try:
            self.vector.upsert([rec.id], [record_document(rec)], [{
                "category": rec.category, "outcome_status": rec.outcome_status,
                "root_cause_key": rec.root_cause_key, "active": rec.is_active}])
            rec.vector_indexed = True
            return True
        except Exception as exc:
            rec.vector_indexed = False
            self._record_degraded(db, f"vector upsert failed for {rec.incident_ref}: {exc}")
            return False

    def correct(self, db: Session, record_id: str, *, reason: str, actor: str, **changes) -> HistoricalResolution:
        rec = db.get(HistoricalResolution, record_id)
        if rec is None:
            raise KeyError(record_id)
        prev, new = {}, {}
        for k, v in changes.items():
            if v is None:
                continue
            if isinstance(v, OutcomeStatus):
                v = v.value
            if getattr(rec, k) != v:
                prev[k], new[k] = getattr(rec, k), v
                setattr(rec, k, v)
        if not new:
            return rec
        if "outcome_status" in new:
            if new["outcome_status"] in VERIFIED_OUTCOMES:
                rec.verified_by, rec.verified_at = actor, datetime.now(timezone.utc)
            else:
                rec.verified_by, rec.verified_at = None, None
        rec.version += 1
        rec.content_hash = content_hash(rec.incident_ref, rec.root_cause_key, rec.action_key,
                                        rec.outcome_status, rec.description) + f":v{rec.version}"
        db.add(MemoryFeedback(historical_resolution_id=rec.id,
                              action="DEACTIVATED" if new.get("is_active") is False else "CORRECTED",
                              previous_values=prev, new_values=new, reason=reason, actor=actor,
                              version=rec.version))
        db.flush()
        if rec.is_active:
            self.index_record(db, rec)
        elif self.vector is not None:
            try:
                self.vector.delete([rec.id])
            except Exception as exc:
                self._record_degraded(db, f"vector delete failed: {exc}")
        return rec

    def rebuild_index(self, db: Session) -> dict:
        """Rebuild the semantic index from authoritative SQLite records."""
        if self.vector is None or vs_module.last_fallback_reason:
            self.vector = build_vector_store()
            self.degraded_reason = vs_module.last_fallback_reason
        if self.vector is None:
            return {"rebuilt": 0, "backend": "disabled"}
        self.vector.reset()
        recs = db.scalars(select(HistoricalResolution).where(HistoricalResolution.is_active.is_(True))).all()
        ok = sum(1 for r in recs if self.index_record(db, r))
        if ok == len(recs) and not vs_module.last_fallback_reason:
            self.degraded_reason = None
        db.add(SystemEvent(component="vector_memory", level="INFO",
                           message=f"vector index rebuilt from SQLite: {ok}/{len(recs)} records"))
        db.flush()
        return {"rebuilt": ok, "total": len(recs), "backend": self.vector.backend}

    def sync_index(self, db: Session) -> Optional[dict]:
        """Re-index when the backend holds fewer records than SQLite, e.g. right after
        switching VECTOR_BACKEND to hindsight on an existing database."""
        if self.vector is None:
            return None
        active = db.query(HistoricalResolution).filter_by(is_active=True).count()
        try:
            if self.vector.count() >= active:
                return None
        except Exception as exc:
            self._record_degraded(db, f"vector count failed: {exc}")
            return None
        existing = getattr(self.vector, "existing_ids", None)
        if existing is None:
            return self.rebuild_index(db)
        # Hindsight: send only the records it does not hold yet. A full rebuild would
        # delete the bank and spend the LLM quota again on records already stored.
        try:
            have = existing()
        except Exception as exc:
            self._record_degraded(db, f"vector listing failed: {exc}")
            return None
        recs = db.scalars(select(HistoricalResolution).where(HistoricalResolution.is_active.is_(True))).all()
        missing = [r for r in recs if r.id not in have]
        ok = sum(1 for r in missing if self.index_record(db, r))
        if ok == len(missing) and not vs_module.last_fallback_reason:
            self.degraded_reason = None
        db.add(SystemEvent(component="vector_memory", level="INFO",
                           message=f"vector index sync: sent {ok}/{len(missing)} missing records"))
        db.flush()
        return {"synced": ok, "missing": len(missing), "backend": self.vector.backend}

    # ------------------------------------------------------------------ read
    def retrieve(self, db: Session, q: MemoryQuery) -> MemoryOutput:
        notes: list[str] = []
        query_text = (f"{q.description}. Category: {q.category}. Service: {q.service}. Root cause: "
                      + "; ".join(h.cause for h in q.root_causes))
        semantic: dict[str, float] = {}
        mode = "semantic+structured"
        if self.vector is not None:
            try:
                for rid, score in self.vector.query(query_text, max(q.top_k * 3, 20)):
                    semantic[rid] = score
            except Exception as exc:
                self._record_degraded(db, f"semantic query failed: {exc}")
                mode = "structured_only"
        else:
            mode = "structured_only"
        if mode == "structured_only":
            notes.append("Semantic index unavailable: used structured SQLite retrieval with lexical similarity.")

        # Structured candidates (always): same category or any hypothesised root cause.
        cause_keys = [h.cause_key for h in q.root_causes]
        conds = [HistoricalResolution.category == q.category]
        if cause_keys:
            conds.append(HistoricalResolution.root_cause_key.in_(cause_keys))
        stmt = select(HistoricalResolution).where(HistoricalResolution.is_active.is_(True), or_(*conds))
        candidates = {r.id: r for r in db.scalars(stmt).all()}
        if semantic:
            for r in db.scalars(select(HistoricalResolution).where(
                    HistoricalResolution.id.in_(list(semantic)), HistoricalResolution.is_active.is_(True))):
                candidates[r.id] = r
        candidates.pop(None, None)

        results: list[SimilarIncident] = []
        for r in candidates.values():
            if r.source_incident_id == q.incident_id:
                continue  # never retrieve the incident itself
            sem = semantic.get(r.id)
            if sem is None:
                sem = jaccard(query_text, record_document(r))
            results.append(self._score(r, sem, q))
        results.sort(key=lambda s: s.relevance_score, reverse=True)
        results = results[: q.top_k]
        stats = self._action_stats(results)
        return MemoryOutput(similar_incidents=results, action_stats=stats, retrieval_mode=mode,
                            degraded=mode != "semantic+structured", notes=notes, memory_backend=self.backend)

    def _score(self, r: HistoricalResolution, sem: float, q: MemoryQuery) -> SimilarIncident:
        rc = 0.0
        rc_note = "no matching hypothesis"
        for h in q.root_causes:
            if h.cause_key == r.root_cause_key:
                if h.confidence > rc:
                    rc, rc_note = h.confidence, f"matches hypothesis '{h.cause}' (conf {h.confidence:.2f})"
            else:
                lex = 0.5 * jaccard(h.cause, r.root_cause)
                if lex > rc:
                    rc, rc_note = lex, "partial lexical root-cause overlap"
        cat = 1.0 if r.category == q.category else 0.0
        svc = 1.0 if r.service.lower() == q.service.lower() else 0.0
        if r.environment == q.environment:
            env = 1.0
        elif {r.environment, q.environment} == {"production", "staging"}:
            env = 0.5
        else:
            env = 0.25
        verified = r.outcome_status in VERIFIED_OUTCOMES
        evq = (0.6 if verified else 0.2) + (0.4 if r.evidence_summary else 0.0)
        vals = {"semantic_similarity": (sem, f"{sem:.2f}"), "root_cause_match": (rc, rc_note),
                "category_match": (cat, r.category), "service_match": (svc, r.service),
                "environment_compatibility": (env, r.environment),
                "evidence_quality": (evq, "verified outcome" if verified else "unverified outcome")}
        factors = [ScoreFactor(name=k, value=round(v, 3), weight=WEIGHTS[k],
                               contribution=round(v * WEIGHTS[k], 4), note=n) for k, (v, n) in vals.items()]
        return SimilarIncident(
            historical_id=r.id, incident_ref=r.incident_ref, title=r.title, category=r.category,
            service=r.service, environment=r.environment, root_cause_key=r.root_cause_key,
            root_cause=r.root_cause, solution_title=r.solution_title, action_key=r.action_key,
            runbook_id=r.runbook_id, outcome_status=r.outcome_status, verified=verified,
            recovery_time_minutes=r.recovery_time_minutes, semantic_similarity=round(sem, 3),
            relevance_score=round(sum(f.contribution for f in factors), 4), score_breakdown=factors,
            root_cause_matched=rc >= 0.5 and any(h.cause_key == r.root_cause_key for h in q.root_causes),
            source=r.source)

    @staticmethod
    def _action_stats(similar: list[SimilarIncident]) -> dict[str, ActionOutcomeStats]:
        acc: dict[str, dict] = {}
        for s in similar:
            # Learning signal only from sufficiently relevant incidents with the SAME root cause.
            if s.relevance_score < RELEVANCE_THRESHOLD or not s.root_cause_matched:
                continue
            a = acc.setdefault(s.action_key, {"s": [], "f": [], "u": [], "num": 0.0, "den": 0.0, "rt": []})
            if s.outcome_status == OutcomeStatus.VERIFIED_SUCCESS.value:
                a["s"].append(s.incident_ref); a["num"] += s.relevance_score; a["den"] += s.relevance_score
                if s.recovery_time_minutes is not None:
                    a["rt"].append(s.recovery_time_minutes)
            elif s.outcome_status == OutcomeStatus.VERIFIED_FAILURE.value:
                a["f"].append(s.incident_ref); a["num"] -= s.relevance_score; a["den"] += s.relevance_score
            else:
                a["u"].append(s.incident_ref)  # never counted as success or failure
        out = {}
        for key, a in acc.items():
            score = a["num"] / (a["den"] + PRIOR_WEIGHT) if a["den"] else 0.0
            parts = []
            if a["s"]:
                parts.append(f"verified success in {', '.join(a['s'])}")
            if a["f"]:
                parts.append(f"verified failure in {', '.join(a['f'])}")
            if a["u"]:
                parts.append(f"unverified (ignored for learning) in {', '.join(a['u'])}")
            out[key] = ActionOutcomeStats(
                action_key=key, verified_successes=len(a["s"]), verified_failures=len(a["f"]),
                unverified=len(a["u"]), weighted_outcome_score=round(score, 4),
                avg_success_recovery_minutes=round(sum(a["rt"]) / len(a["rt"]), 1) if a["rt"] else None,
                success_refs=a["s"], failure_refs=a["f"], unverified_refs=a["u"],
                explanation="; ".join(parts) or "no history")
        return out

    def learning_stats(self, db: Session) -> dict:
        recs = db.scalars(select(HistoricalResolution).where(HistoricalResolution.is_active.is_(True))).all()
        by_outcome: dict[str, int] = {}
        for r in recs:
            by_outcome[r.outcome_status] = by_outcome.get(r.outcome_status, 0) + 1
        verified = by_outcome.get("VERIFIED_SUCCESS", 0) + by_outcome.get("VERIFIED_FAILURE", 0)
        return {"total_records": len(recs), "by_outcome": by_outcome,
                "from_postmortems": sum(1 for r in recs if r.source == "postmortem"),
                "verified_success_rate": round(by_outcome.get("VERIFIED_SUCCESS", 0) / verified, 3) if verified else None}


_memory: Optional[MemoryService] = None


def get_memory_service() -> MemoryService:
    global _memory
    if _memory is None:
        _memory = MemoryService()
    return _memory


def set_memory_service(m: Optional[MemoryService]) -> None:
    global _memory
    _memory = m
