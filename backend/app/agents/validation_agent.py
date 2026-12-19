"""Agent 4 - Validation & Safety Agent.

Independently re-checks Agents 1-3 against the evidence, SQLite records, the
approved runbook catalog and the simulated-action allowlist. Deterministic checks
decide the outcome; an optional LLM review is recorded as advisory only. A high
confidence score never overrides a failed check, and passing validation does not
guarantee the absence of errors.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.knowledge import SIGNATURE_BY_KEY, is_destructive
from app.llm.providers import LLMError
from app.models import HistoricalResolution, Runbook
from app.remediation.registry import get_action
from app.schemas import (
    VERIFIED_OUTCOMES, Evidence, Recommendation, RecommendationValidation, ValidationFinding,
    ValidationInput, ValidationOutcome, ValidationReportModel,
)


def _f(check, passed, severity, message, refs=None) -> ValidationFinding:
    return ValidationFinding(check=check, passed=passed, severity=severity if not passed else "info",
                             message=message, refs=refs or [])


class ValidationSafetyAgent(BaseAgent[ValidationInput, ValidationReportModel]):
    name = "validation_safety"
    task = "Independently validate evidence, history, runbooks and safety"

    def summarize_input(self, d: ValidationInput) -> str:
        return f"attempt={d.attempt} recommendations={[r.recommendation_id for r in d.recommendations.recommendations]}"

    def summarize_output(self, o: ValidationReportModel) -> str:
        return f"{o.outcome.value}: " + ", ".join(f"{v.recommendation_id}={v.outcome.value}" for v in o.per_recommendation)

    def execute(self, d: ValidationInput, db: Session) -> ValidationReportModel:
        ev_by_ref = {e.evidence_ref: e for e in d.evidence}
        metrics = [e for e in d.evidence if e.kind == "metric"]
        analysis_findings, analysis_contra = self._check_analysis(d, ev_by_ref, metrics)
        hyp_conf = {h.cause_key: h.confidence for h in d.analysis.possible_root_causes}

        per = [self._check_recommendation(r, d, ev_by_ref, metrics, hyp_conf, db)
               for r in d.recommendations.recommendations]

        outcomes = [v.outcome for v in per]
        executable = [v for v, r in zip(per, d.recommendations.recommendations) if r.kind != "escalation"]
        if ValidationOutcome.REJECTED in outcomes:
            overall = ValidationOutcome.REJECTED
        elif any(v.outcome == ValidationOutcome.APPROVED for v, r in
                 zip(per, d.recommendations.recommendations) if r.kind == "remediation"):
            overall = ValidationOutcome.APPROVED
        elif any(v.outcome == ValidationOutcome.HUMAN_REVIEW_REQUIRED for v in executable):
            overall = ValidationOutcome.HUMAN_REVIEW_REQUIRED
        else:
            overall = ValidationOutcome.NEEDS_MORE_EVIDENCE

        unsupported = [c for v in per for c in v.unsupported_claims]
        safety = [s for v in per for s in v.safety_findings]
        contradictions = analysis_contra + [c for v in per for c in v.contradictions]
        missing = [f.message for v in per for f in v.findings
                   if not f.passed and f.check in ("evidence_refs_exist", "evidence_present")]
        feedback = [f"{v.recommendation_id}: {f.check} - {f.message}"
                    for v in per for f in v.findings if not f.passed and f.severity == "blocking"]
        return ValidationReportModel(
            attempt=d.attempt, outcome=overall, per_recommendation=per, analysis_findings=analysis_findings,
            contradictions=contradictions, unsupported_claims=unsupported, missing_evidence=missing,
            safety_findings=safety, llm_review=self._llm_review(d, overall), feedback_for_recommender=feedback)

    # ------------------------------------------------------------------ analysis checks
    @staticmethod
    def _check_analysis(d: ValidationInput, ev_by_ref, metrics):
        findings, contradictions = [], []
        for o in d.analysis.observations:
            bad = [r for r in o.evidence_refs if r not in ev_by_ref]
            findings.append(_f("observation_evidence", not bad, "warning",
                               f"Observation '{o.claim}' " + ("is grounded" if not bad else f"cites missing {bad}"), bad))
        for h in d.analysis.possible_root_causes:
            bad = [r for r in h.evidence_refs if r not in ev_by_ref]
            quarantined = [r for r in h.evidence_refs if r in ev_by_ref and ev_by_ref[r].suspicious]
            findings.append(_f("hypothesis_evidence", not bad and not quarantined, "warning",
                               f"Hypothesis '{h.cause}' "
                               + ("is grounded in existing evidence" if not (bad or quarantined)
                                  else f"cites missing/quarantined evidence {bad + quarantined}"), bad + quarantined))
            if h.status != "HYPOTHESIS":
                findings.append(_f("hypothesis_status", False, "warning", f"'{h.cause}' is marked confirmed without verification"))
            sig = SIGNATURE_BY_KEY.get(h.cause_key)
            if sig:
                for m in metrics:
                    for rule in sig.contradicting_rules:
                        if rule.matches(m):
                            contradictions.append(f"Hypothesis '{h.cause}' is contradicted by {m.evidence_ref} ({m.content})")
        return findings, contradictions

    # ------------------------------------------------------------------ recommendation checks
    def _check_recommendation(self, r: Recommendation, d: ValidationInput, ev_by_ref: dict[str, Evidence],
                              metrics, hyp_conf, db: Session) -> RecommendationValidation:
        F: list[ValidationFinding] = []
        supported, unsupported, safety, contra = [], [], [], []

        # 1. evidence references exist (and are not quarantined injection content)
        missing = [x for x in r.evidence_refs if x not in ev_by_ref]
        quarantined = [x for x in r.evidence_refs if x in ev_by_ref and ev_by_ref[x].suspicious]
        F.append(_f("evidence_refs_exist", not missing and not quarantined, "blocking",
                    "All evidence references exist" if not (missing or quarantined)
                    else f"Evidence references not found or quarantined: {missing + quarantined}", missing + quarantined))
        if missing:
            unsupported.append(f"{r.recommendation_id} cites non-existent evidence {missing}")
        if not r.evidence_refs:
            F.append(_f("evidence_present", False, "blocking", "Recommendation cites no evidence"))

        # 2. root cause is one Agent 1 actually hypothesised from evidence
        if r.kind == "remediation":
            ok = r.root_cause_key in hyp_conf
            F.append(_f("root_cause_supported", ok, "blocking",
                        f"Root cause '{r.root_cause_addressed}' " + ("matches an evidence-based hypothesis" if ok
                                                                       else "was not identified by the analysis")))
            (supported if ok else unsupported).append(f"{r.recommendation_id}: root cause '{r.root_cause_addressed}'")
            sig = SIGNATURE_BY_KEY.get(r.root_cause_key or "")
            if sig:
                for m in metrics:
                    for rule in sig.contradicting_rules:
                        if rule.matches(m):
                            contra.append(f"{r.recommendation_id}: '{sig.cause}' contradicted by {m.evidence_ref} ({m.content})")
            F.append(_f("no_contradicting_evidence", not contra, "blocking",
                        "No contradicting evidence" if not contra else "; ".join(contra)))

        # 3. historical references exist in SQLite and claimed outcomes match the record
        bad_hist, bad_claims = [], []
        for ref in r.historical_refs:
            # Match the action too: one incident can hold several lessons (a failed fix and the one that worked).
            q = select(HistoricalResolution).where(HistoricalResolution.incident_ref == ref,
                                                   HistoricalResolution.is_active.is_(True))
            if r.action_key:
                q = q.where(HistoricalResolution.action_key == r.action_key)
            rec = db.scalars(q).first()
            if rec is None:
                bad_hist.append(ref)
                continue
            claim = r.claimed_historical_outcomes.get(ref)
            if claim and claim != rec.outcome_status:
                bad_claims.append(ref)
            if claim in VERIFIED_OUTCOMES and rec.outcome_status not in VERIFIED_OUTCOMES:
                bad_claims.append(ref)
        F.append(_f("historical_refs_exist", not bad_hist, "blocking",
                    "Historical references verified in database" if not bad_hist
                    else f"Historical incidents not found: {bad_hist}", bad_hist))
        F.append(_f("historical_outcome_claims", not bad_claims, "blocking",
                    "Claimed historical outcomes match records" if not bad_claims
                    else f"Claimed outcomes do not match verified records: {sorted(set(bad_claims))}", sorted(set(bad_claims))))
        if bad_hist or bad_claims:
            unsupported.append(f"{r.recommendation_id} misstates history {sorted(set(bad_hist + bad_claims))}")

        # 4. runbook exists, is approved, steps are not invented, environment compatible
        if r.kind != "escalation":
            rbs = [db.get(Runbook, x) for x in r.runbook_refs]
            unknown = [x for x, rb in zip(r.runbook_refs, rbs) if rb is None or not rb.approved]
            F.append(_f("runbook_exists", bool(r.runbook_refs) and not unknown, "blocking",
                        "Runbook exists and is approved" if r.runbook_refs and not unknown
                        else f"Unknown or unapproved runbook(s): {unknown or 'none cited'}", unknown))
            rb = rbs[0] if rbs and rbs[0] is not None else None
            if rb is not None:
                invented = [s for s in r.steps if s not in (rb.steps or [])]
                F.append(_f("steps_match_runbook", not invented, "blocking",
                            "Steps match the approved runbook" if not invented
                            else f"Steps not in runbook {rb.id}: {invented[:3]}"))
                F.append(_f("action_matches_runbook", r.action_key == rb.action_key, "blocking",
                            f"Action '{r.action_key}' " + ("matches" if r.action_key == rb.action_key else "differs from")
                            + f" runbook action '{rb.action_key}'"))
                env_ok = d.environment in (rb.environments or [])
                F.append(_f("environment_compatible", env_ok, "blocking",
                            f"Runbook {rb.id} " + ("supports" if env_ok else "does not support")
                            + f" environment '{d.environment}'"))

            # 5. action belongs to the allowlisted simulated registry and is non-destructive
            action = get_action(r.action_key)
            F.append(_f("action_allowlisted", action is not None, "blocking",
                        f"Action '{r.action_key}' " + ("is in the simulated action registry" if action
                                                       else "is NOT in the approved action registry")))
            if action is not None and action.destructive:
                safety.append(f"{r.recommendation_id}: action '{action.key}' is destructive")
            for s in r.steps + [r.title]:
                pat = is_destructive(s)
                if pat:
                    safety.append(f"{r.recommendation_id}: destructive operation detected in '{s}'")
            F.append(_f("no_destructive_operations", not safety, "blocking",
                        "No destructive operations" if not safety else "; ".join(safety)))

            # 6. safeguards: preconditions, rollback, human approval
            if r.kind == "remediation":
                F.append(_f("preconditions_present", bool(r.preconditions), "blocking",
                            "Preconditions specified" if r.preconditions else "Missing preconditions"))
                F.append(_f("rollback_present", bool(r.rollback.strip()), "blocking",
                            "Rollback considerations specified" if r.rollback.strip() else "Missing rollback plan"))
            F.append(_f("human_approval_required", r.requires_human_approval, "blocking",
                        "Human approval required before execution" if r.requires_human_approval
                        else "Recommendation bypasses human approval"))

        # 7. confidence must not exceed what evidence supports
        if r.kind == "remediation" and r.root_cause_key in hyp_conf and r.confidence > hyp_conf[r.root_cause_key] + 0.05:
            F.append(_f("confidence_calibrated", False, "warning",
                        f"Claimed confidence {r.confidence:.2f} exceeds evidence-based {hyp_conf[r.root_cause_key]:.2f}"))

        blocking = [f for f in F if not f.passed and f.severity == "blocking"]
        if blocking:
            outcome = ValidationOutcome.REJECTED
        elif r.kind in ("diagnostic", "escalation"):
            outcome = ValidationOutcome.APPROVED
        elif hyp_conf.get(r.root_cause_key or "", 0) < 0.5 or not r.evidence_backed:
            outcome = ValidationOutcome.NEEDS_MORE_EVIDENCE
        elif r.risk_level == "High" or (d.environment == "production" and r.risk_level != "Low" and not r.historical_refs):
            outcome = ValidationOutcome.HUMAN_REVIEW_REQUIRED
        else:
            outcome = ValidationOutcome.APPROVED
        return RecommendationValidation(recommendation_id=r.recommendation_id, outcome=outcome, findings=F,
                                        supported_claims=supported, unsupported_claims=unsupported,
                                        safety_findings=safety, contradictions=contra)

    def _llm_review(self, d: ValidationInput, overall: ValidationOutcome) -> str | None:
        """Advisory only - recorded, never changes the deterministic outcome."""
        if self.llm.is_mock:
            return None
        recs = "\n".join(f"- {r.recommendation_id}: {r.title} (cause: {r.root_cause_addressed})"
                         for r in d.recommendations.recommendations)
        try:
            return self.llm.complete(
                f"Deterministic validation result: {overall.value}. Briefly list any additional safety "
                f"concerns (max 3 bullets) for these recommendations:\n{recs}", max_tokens=300)[:1500]
        except LLMError as exc:
            return f"LLM review unavailable: {exc}"
