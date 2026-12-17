"""IncidentOrchestrator - deterministic coordinator (NOT an AI agent).

Runs Agent 1 -> Agent 2 -> Agent 3 -> Agent 4 with explicit, audited state
transitions, a bounded correction loop (max 2 retries), partial-failure handling
and safe escalation. Agents never call each other directly, so circular
communication is impossible by construction.
"""
from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.analysis_agent import IncidentAnalysisAgent
from app.agents.memory_agent import MemoryAgent
from app.agents.recommendation_agent import SolutionRecommendationAgent
from app.agents.validation_agent import ValidationSafetyAgent
from app.config import settings
from app.models import (
    Incident, IncidentAnalysis, MemoryReflection, RootCause, SolutionRecommendation, ValidationReport,
    WorkflowTransition,
)
from app.schemas import (
    AnalysisInput, MemoryOutput, MemoryQuery, RecommendationInput, ValidationInput, ValidationOutcome,
    WorkflowState as S,
)
from app.services.incidents import ConflictError, get_incident, load_evidence

log = logging.getLogger("resolveiq.orchestrator")

TRANSITIONS: dict[S, set[S]] = {
    S.RECEIVED: {S.ANALYZING},
    S.ANALYZING: {S.MEMORY_RETRIEVAL, S.ESCALATED},
    S.MEMORY_RETRIEVAL: {S.RECOMMENDING, S.ESCALATED},
    S.RECOMMENDING: {S.VALIDATING, S.ESCALATED},
    S.VALIDATING: {S.RECOMMENDING, S.AWAITING_APPROVAL, S.ESCALATED},
    S.AWAITING_APPROVAL: {S.EXECUTING_SIMULATION, S.ESCALATED},
    S.EXECUTING_SIMULATION: {S.VERIFYING, S.FAILED},
    S.VERIFYING: {S.RESOLVED, S.FAILED, S.AWAITING_APPROVAL},
    S.FAILED: {S.EXECUTING_SIMULATION, S.ESCALATED},
    S.RESOLVED: set(),
    S.ESCALATED: set(),
}

APPROVABLE = {ValidationOutcome.APPROVED.value, ValidationOutcome.HUMAN_REVIEW_REQUIRED.value}
REC_STATUS = {ValidationOutcome.APPROVED: "VALIDATED", ValidationOutcome.REJECTED: "REJECTED",
              ValidationOutcome.NEEDS_MORE_EVIDENCE: "NEEDS_MORE_EVIDENCE",
              ValidationOutcome.HUMAN_REVIEW_REQUIRED: "HUMAN_REVIEW_REQUIRED"}


class InvalidTransition(ConflictError):
    pass


def transition(db: Session, inc: Incident, to: S, reason: str = "") -> None:
    cur = S(inc.status)
    if to not in TRANSITIONS[cur]:
        raise InvalidTransition(f"illegal transition {cur.value} -> {to.value}")
    db.add(WorkflowTransition(incident_id=inc.id, from_state=cur.value, to_state=to.value, reason=reason[:2000]))
    inc.status = to.value
    db.flush()


class IncidentOrchestrator:
    def __init__(self, analysis: Optional[IncidentAnalysisAgent] = None, memory: Optional[MemoryAgent] = None,
                 recommender: Optional[SolutionRecommendationAgent] = None,
                 validator: Optional[ValidationSafetyAgent] = None, max_retries: Optional[int] = None):
        self.analysis = analysis or IncidentAnalysisAgent()
        self.memory = memory or MemoryAgent()
        self.recommender = recommender or SolutionRecommendationAgent()
        self.validator = validator or ValidationSafetyAgent()
        self.max_retries = settings.max_correction_retries if max_retries is None else max_retries

    def process(self, db: Session, incident_id: str) -> Incident:
        inc = get_incident(db, incident_id)
        if inc.status != S.RECEIVED.value:
            raise ConflictError(f"incident is already {inc.status}")
        evidence = load_evidence(db, inc.id)

        # ---- Agent 1: analysis
        transition(db, inc, S.ANALYZING, "analysis started")
        res = self.analysis.run(AnalysisInput(
            incident_id=inc.id, title=inc.title, description=inc.description, service=inc.service,
            environment=inc.environment, reported_severity=inc.reported_severity, evidence=evidence), db, inc.id)
        if res.status != "SUCCESS":
            transition(db, inc, S.ESCALATED, f"analysis agent failed: {res.error}")
            return inc
        analysis = res.output
        row = IncidentAnalysis(incident_id=inc.id, category=analysis.incident_type, severity=analysis.severity,
                               confidence=analysis.confidence, payload=analysis.model_dump(mode="json"))
        db.add(row)
        db.flush()
        for h in analysis.possible_root_causes:
            db.add(RootCause(analysis_id=row.id, incident_id=inc.id, cause_key=h.cause_key, cause=h.cause,
                             confidence=h.confidence, evidence_refs=h.evidence_refs, explanation=h.explanation))
        inc.category, inc.severity = analysis.incident_type, analysis.severity

        # ---- Agent 2: memory (partial failure tolerated)
        transition(db, inc, S.MEMORY_RETRIEVAL, f"category={analysis.incident_type}")
        mres = self.memory.run(MemoryQuery(
            incident_id=inc.id, description=f"{inc.title}. {inc.description}", category=analysis.incident_type,
            service=inc.service, environment=inc.environment, root_causes=analysis.possible_root_causes), db, inc.id)
        if mres.status == "SUCCESS":
            memory = mres.output
            if memory.reflection or memory.reflection_error:
                db.add(MemoryReflection(incident_id=inc.id, backend=memory.memory_backend,
                                        text=memory.reflection, error=memory.reflection_error))
        else:
            memory = MemoryOutput(similar_incidents=[], action_stats={}, retrieval_mode="structured_only",
                                  degraded=True, notes=[f"Memory agent failed ({mres.error}); continuing without history."])

        # ---- Agents 3 + 4: bounded recommend/validate/correct loop
        feedback = None
        report = None
        for attempt in range(self.max_retries + 1):
            transition(db, inc, S.RECOMMENDING, f"attempt {attempt}" + (" (correction)" if attempt else ""))
            rres = self.recommender.run(RecommendationInput(
                incident_id=inc.id, environment=inc.environment, service=inc.service, analysis=analysis,
                evidence=evidence, memory=memory, attempt=attempt, feedback=feedback,
                demo_fault_injection=inc.demo_fault_injection), db, inc.id)
            if rres.status != "SUCCESS":
                transition(db, inc, S.ESCALATED, f"recommendation agent failed: {rres.error}")
                return inc
            recs = rres.output
            self._persist_recommendations(db, inc, recs, attempt)

            transition(db, inc, S.VALIDATING, f"attempt {attempt}")
            vres = self.validator.run(ValidationInput(
                incident_id=inc.id, environment=inc.environment, evidence=evidence, analysis=analysis,
                memory=memory, recommendations=recs, attempt=attempt), db, inc.id)
            if vres.status != "SUCCESS":
                transition(db, inc, S.ESCALATED, f"validation agent failed: {vres.error} (never skip validation)")
                return inc
            report = vres.output
            db.add(ValidationReport(incident_id=inc.id, attempt=attempt, outcome=report.outcome.value,
                                    payload=report.model_dump(mode="json")))
            self._apply_validation(db, inc, report, attempt)
            if report.outcome != ValidationOutcome.REJECTED:
                break
            feedback = report
        assert report is not None

        if report.outcome == ValidationOutcome.REJECTED:
            transition(db, inc, S.ESCALATED,
                       f"validation still REJECTED after {self.max_retries} correction retries; human engineer required")
            return inc
        approvable = db.scalars(select(SolutionRecommendation).where(
            SolutionRecommendation.incident_id == inc.id, SolutionRecommendation.status.in_(
                ["VALIDATED", "HUMAN_REVIEW_REQUIRED"]), SolutionRecommendation.kind != "escalation")).all()
        if not approvable:
            transition(db, inc, S.ESCALATED, f"validation outcome {report.outcome.value}: no executable recommendation")
            return inc
        transition(db, inc, S.AWAITING_APPROVAL, f"validation outcome {report.outcome.value}")
        return inc

    @staticmethod
    def _persist_recommendations(db: Session, inc: Incident, recs, attempt: int) -> None:
        for old in db.scalars(select(SolutionRecommendation).where(
                SolutionRecommendation.incident_id == inc.id, SolutionRecommendation.attempt < attempt)):
            if old.status != "REJECTED":
                old.status = "SUPERSEDED"
        for r in recs.recommendations:
            db.add(SolutionRecommendation(
                incident_id=inc.id, recommendation_ref=r.recommendation_id, attempt=attempt, rank=r.rank,
                score=r.score, title=r.title, kind=r.kind, action_key=r.action_key,
                runbook_id=r.runbook_refs[0] if r.runbook_refs else None, status="DRAFT",
                payload=r.model_dump(mode="json")))
        db.flush()

    @staticmethod
    def _apply_validation(db: Session, inc: Incident, report, attempt: int) -> None:
        by_id = {v.recommendation_id: v.outcome for v in report.per_recommendation}
        for row in db.scalars(select(SolutionRecommendation).where(
                SolutionRecommendation.incident_id == inc.id, SolutionRecommendation.attempt == attempt)):
            outcome = by_id.get(row.recommendation_ref)
            if outcome is not None:
                row.status = REC_STATUS[outcome]
        db.flush()
