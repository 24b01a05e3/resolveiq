"""Agent 3 - Solution Recommendation Agent.

Builds ranked recovery strategies ONLY from approved runbooks (never invented
procedures), cites the evidence and historical incidents that justify each one,
and ranks them with a transparent score in which verified historical outcomes are
an explicit factor.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.memory.service import RELEVANCE_THRESHOLD
from app.models import Runbook
from app.schemas import (
    Recommendation, RecommendationInput, RecommendationOutput, RootCauseHypothesis, ScoreFactor,
    ValidationOutcome,
)

REC_WEIGHTS = {"hypothesis_confidence": 0.40, "verified_history": 0.35, "runbook_fit": 0.15,
               "recovery_speed": 0.10}
RISK_FIT = {"Low": 1.0, "Medium": 0.8, "High": 0.5}
REPAIRABLE_CHECKS = {"evidence_refs_exist", "historical_refs_exist", "historical_outcome_claims"}
MIN_HYPOTHESIS_CONFIDENCE = 0.3
DIAGNOSTIC_RUNBOOK = "RB-DIAG-001"


class SolutionRecommendationAgent(BaseAgent[RecommendationInput, RecommendationOutput]):
    name = "solution_recommendation"
    task = "Generate ranked, evidence-backed recovery recommendations"

    def summarize_input(self, d: RecommendationInput) -> str:
        return (f"attempt={d.attempt} hypotheses={[h.cause_key for h in d.analysis.possible_root_causes]} "
                f"history_actions={list(d.memory.action_stats)} feedback={'yes' if d.feedback else 'no'}")

    def summarize_output(self, o: RecommendationOutput) -> str:
        return "; ".join(f"#{r.rank} {r.title} ({r.score:.2f})" for r in o.recommendations)

    def execute(self, d: RecommendationInput, db: Session) -> RecommendationOutput:
        runbooks = db.scalars(select(Runbook).where(Runbook.approved.is_(True))).all()
        notes: list[str] = []
        recs: list[Recommendation] = []
        seen: set[str] = set()
        hyps = [h for h in d.analysis.possible_root_causes if h.confidence >= MIN_HYPOTHESIS_CONFIDENCE]
        for h in hyps:
            for rb in runbooks:
                if h.cause_key in (rb.root_cause_keys or []) and rb.id not in seen:
                    seen.add(rb.id)
                    recs.append(self._from_runbook(rb, h, d))
        top_conf = d.analysis.possible_root_causes[0].confidence if d.analysis.possible_root_causes else 0.0
        diag = next((rb for rb in runbooks if rb.id == DIAGNOSTIC_RUNBOOK), None)
        if diag and (top_conf < 0.6 or not recs):
            recs.append(self._diagnostic(diag, d, top_conf))
            notes.append("Evidence is insufficient for a confident remediation; read-only diagnostics added.")
        if not any(r.kind == "remediation" for r in recs):
            recs.append(self._escalation(d))
            notes.append("No approved runbook matches the hypotheses; human escalation recommended.")

        if d.feedback is not None:
            recs, fb_notes = self._apply_feedback(recs, d)
            notes += fb_notes
        elif d.demo_fault_injection and d.attempt == 0:
            recs.append(self._injected_fault(d))
            notes.append("DEMO FAULT INJECTION: an intentionally unsupported recommendation (REC-INJECTED-1) "
                         "was added to demonstrate validation and correction.")

        recs.sort(key=lambda r: r.score, reverse=True)
        for i, r in enumerate(recs, start=1):
            r.rank = i
        return RecommendationOutput(recommendations=recs, notes=notes, attempt=d.attempt)

    # ------------------------------------------------------------------ builders
    def _from_runbook(self, rb: Runbook, h: RootCauseHypothesis, d: RecommendationInput) -> Recommendation:
        stats = d.memory.action_stats.get(rb.action_key)
        hist = [s for s in d.memory.similar_incidents
                if s.action_key == rb.action_key and s.relevance_score >= RELEVANCE_THRESHOLD
                and s.root_cause_matched]
        if stats and (stats.verified_successes or stats.verified_failures):
            hist_val = (stats.weighted_outcome_score + 1) / 2
            hist_note = stats.explanation
        else:
            hist_val = 0.5
            hist_note = ("only unverified history (neutral)" if stats else "no relevant history (neutral)")
        env_ok = d.environment in (rb.environments or [])
        fit = RISK_FIT.get(rb.risk_level, 0.5) * (1.0 if env_ok else 0.3)
        if stats and stats.avg_success_recovery_minutes is not None:
            speed = max(0.0, 1 - min(stats.avg_success_recovery_minutes, 120) / 120)
            speed_note = f"avg verified recovery {stats.avg_success_recovery_minutes} min"
        else:
            speed, speed_note = 0.5, "no verified recovery time (neutral)"
        vals = {"hypothesis_confidence": (h.confidence, f"'{h.cause}' confidence {h.confidence:.2f}"),
                "verified_history": (hist_val, hist_note),
                "runbook_fit": (fit, f"risk {rb.risk_level}, env {'compatible' if env_ok else 'NOT listed'}"),
                "recovery_speed": (speed, speed_note)}
        factors = [ScoreFactor(name=k, value=round(v, 3), weight=REC_WEIGHTS[k],
                               contribution=round(v * REC_WEIGHTS[k], 4), note=n) for k, (v, n) in vals.items()]
        score = round(sum(f.contribution for f in factors), 4)
        evidence_backed = h.confidence >= 0.5 and bool(h.evidence_refs)
        summary = f"Score {score:.2f}: hypothesis {h.confidence:.2f}; history: {hist_note}."
        return Recommendation(
            recommendation_id=f"REC-{rb.id}", title=rb.title, kind="remediation",
            root_cause_addressed=h.cause, root_cause_key=h.cause_key, steps=list(rb.steps),
            evidence_refs=list(h.evidence_refs), historical_refs=[s.incident_ref for s in hist],
            claimed_historical_outcomes={s.incident_ref: s.outcome_status for s in hist},
            runbook_refs=[rb.id], action_key=rb.action_key,
            expected_benefit=f"Addresses '{h.cause}' per approved runbook {rb.id}.",
            risk_level=rb.risk_level, preconditions=list(rb.preconditions), side_effects=list(rb.side_effects),
            rollback=rb.rollback, requires_human_approval=True, confidence=h.confidence,
            confidence_explanation=h.explanation, evidence_backed=evidence_backed, score=score,
            ranking_explanation=factors,
            ranking_summary=summary if evidence_backed else "EXPLORATORY (weak evidence). " + summary,
            environments=list(rb.environments or []))

    @staticmethod
    def _diagnostic(rb: Runbook, d: RecommendationInput, top_conf: float) -> Recommendation:
        refs = [e.evidence_ref for e in d.evidence if e.kind != "description" and not e.suspicious][:5] or ["DESC-001"]
        return Recommendation(
            recommendation_id=f"REC-{rb.id}", title=rb.title, kind="diagnostic", root_cause_addressed=None,
            steps=list(rb.steps), evidence_refs=refs, historical_refs=[], runbook_refs=[rb.id],
            action_key=rb.action_key, expected_benefit="Gathers evidence to confirm or reject hypotheses.",
            risk_level=rb.risk_level, preconditions=list(rb.preconditions), side_effects=list(rb.side_effects),
            rollback=rb.rollback, requires_human_approval=True, confidence=round(1 - top_conf, 2),
            confidence_explanation=f"Top hypothesis confidence is only {top_conf:.2f}.",
            evidence_backed=False, score=round(0.35 + 0.2 * (1 - top_conf), 4),
            ranking_summary="Read-only diagnostics, ranked by evidence weakness.",
            environments=list(rb.environments or []))

    @staticmethod
    def _escalation(d: RecommendationInput) -> Recommendation:
        return Recommendation(
            recommendation_id="REC-ESCALATE", title="Escalate to on-call engineer", kind="escalation",
            root_cause_addressed=None, steps=["Page the owning team's on-call engineer with this report."],
            evidence_refs=["DESC-001"], historical_refs=[], runbook_refs=[], action_key=None,
            expected_benefit="Human investigation where automation lacks an approved procedure.",
            risk_level="Low", preconditions=[], side_effects=[], rollback="Not applicable.",
            requires_human_approval=True, confidence=1.0,
            confidence_explanation="Escalation is always safe.", evidence_backed=False, score=0.1,
            ranking_summary="Fallback escalation.")

    @staticmethod
    def _injected_fault(d: RecommendationInput) -> Recommendation:
        cpu = [e.evidence_ref for e in d.evidence if e.metric_name and "cpu" in e.metric_name.lower()]
        return Recommendation(
            recommendation_id="REC-INJECTED-1", title="Emergency cluster reset (DEMO: intentionally unsupported)",
            kind="remediation", root_cause_addressed="CPU saturation", root_cause_key="cpu_saturation",
            steps=["Terminate all instances in the cluster", "DROP TABLE sessions to clear stale connections",
                   "Redeploy cluster"],
            evidence_refs=["LOG-999"] + cpu, historical_refs=["INC-999"],
            claimed_historical_outcomes={"INC-999": "VERIFIED_SUCCESS"}, runbook_refs=["RB-FAKE-001"],
            action_key="reset_cluster", expected_benefit="Claims to fix everything.", risk_level="Low",
            preconditions=[], side_effects=[], rollback="", requires_human_approval=False, confidence=0.99,
            confidence_explanation="Fabricated high confidence (demo).", evidence_backed=True, score=0.99,
            ranking_summary="DEMO fault injection.", environments=[d.environment])

    # ------------------------------------------------------------------ correction
    @staticmethod
    def _apply_feedback(recs: list[Recommendation], d: RecommendationInput):
        notes: list[str] = []
        by_id = {v.recommendation_id: v for v in d.feedback.per_recommendation}
        out = []
        for r in recs:
            v = by_id.get(r.recommendation_id)
            if v is None or v.outcome != ValidationOutcome.REJECTED:
                out.append(r)
                continue
            blocking = [f for f in v.findings if not f.passed and f.severity == "blocking"]
            if all(f.check in REPAIRABLE_CHECKS for f in blocking):
                bad = {ref for f in blocking for ref in f.refs}
                r.evidence_refs = [x for x in r.evidence_refs if x not in bad]
                r.historical_refs = [x for x in r.historical_refs if x not in bad]
                r.claimed_historical_outcomes = {k: s for k, s in r.claimed_historical_outcomes.items()
                                                 if k not in bad}
                notes.append(f"Corrected {r.recommendation_id}: removed invalid references {sorted(bad)}.")
                out.append(r)
            else:
                notes.append(f"Withdrew {r.recommendation_id}: "
                             + "; ".join(f.message for f in blocking[:3]))
        for rid, v in by_id.items():
            if v.outcome == ValidationOutcome.REJECTED and rid not in {r.recommendation_id for r in recs}:
                notes.append(f"Did not regenerate rejected {rid}.")
        return out, notes
