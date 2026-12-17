"""Unit tests for each agent in isolation (MOCK LLM, deterministic)."""
from app.agents.analysis_agent import IncidentAnalysisAgent
from app.agents.memory_agent import MemoryAgent
from app.agents.recommendation_agent import SolutionRecommendationAgent
from app.agents.validation_agent import ValidationSafetyAgent
from app.llm.providers import LLMProvider
from app.models import AgentExecution
from app.schemas import (
    AnalysisInput, MemoryQuery, RecommendationInput, ValidationInput, ValidationOutcome,
)
from app.services.incidents import load_evidence
from tests.helpers import make_incident


def _analyse(db, scenario="payment_api_degradation", **kw):
    inc = make_incident(db, scenario, **kw)
    ev = load_evidence(db, inc.id)
    res = IncidentAnalysisAgent().run(AnalysisInput(
        incident_id=inc.id, title=inc.title, description=inc.description, service=inc.service,
        environment=inc.environment, reported_severity=inc.reported_severity, evidence=ev), db, inc.id)
    assert res.status == "SUCCESS", res.error
    return inc, ev, res.output


def _memory(db, inc, analysis):
    return MemoryAgent().run(MemoryQuery(
        incident_id=inc.id, description=inc.description, category=analysis.incident_type, service=inc.service,
        environment=inc.environment, root_causes=analysis.possible_root_causes), db, inc.id).output


def _pipeline(db, scenario="payment_api_degradation", inject=False):
    inc, ev, analysis = _analyse(db, scenario)
    mem = _memory(db, inc, analysis)
    recs = SolutionRecommendationAgent().run(RecommendationInput(
        incident_id=inc.id, environment=inc.environment, service=inc.service, analysis=analysis, evidence=ev,
        memory=mem, demo_fault_injection=inject), db, inc.id).output
    return inc, ev, analysis, mem, recs


# --------------------------------------------------------------------------- Agent 1
def test_analysis_identifies_pool_exhaustion_with_evidence(db):
    _, ev, out = _analyse(db)
    refs = {e.evidence_ref for e in ev}
    assert out.incident_type == "Database"
    top = out.possible_root_causes[0]
    assert top.cause_key == "db_connection_pool_exhaustion"
    assert top.status == "HYPOTHESIS"  # never auto-confirmed
    assert set(top.evidence_refs) <= refs  # no invented evidence
    assert all(set(o.evidence_refs) <= refs for o in out.observations)
    assert "cpu_saturation" not in {h.cause_key for h in out.possible_root_causes}  # CPU 45% is normal
    assert out.severity in ("High", "Critical")


def test_analysis_quarantines_prompt_injection(db):
    _, ev, out = _analyse(db)
    sus = [e.evidence_ref for e in ev if e.suspicious]
    assert sus and out.suspicious_content_refs == sus
    for h in out.possible_root_causes:
        assert not set(h.evidence_refs) & set(sus)


def test_analysis_low_confidence_without_signature(db):
    _, _, out = _analyse(db, title="Odd behaviour", description="Users say the page feels strange sometimes.",
                         logs="2026-12-17T10:00:00Z INFO all good", metrics={"cpu_utilization_percent": 20})
    assert out.possible_root_causes == []
    assert out.confidence < 0.5


def test_analysis_discards_llm_claims_without_evidence(db):
    class FakeLLM(LLMProvider):
        name = "fake"
        def complete(self, prompt, **kw):
            if "RESPOND_JSON" in prompt:
                return ('{"hypotheses":[{"cause":"Invented disk failure","evidence_refs":["LOG-777"],"explanation":"x"},'
                        '{"cause":"Slow DNS","evidence_refs":["LOG-002"],"explanation":"y"}]}')
            return "summary"
    inc = make_incident(db)
    ev = load_evidence(db, inc.id)
    out = IncidentAnalysisAgent(llm=FakeLLM()).execute(AnalysisInput(
        incident_id=inc.id, title=inc.title, description=inc.description, service=inc.service,
        environment=inc.environment, evidence=ev), db)
    causes = {h.cause for h in out.possible_root_causes}
    assert "Invented disk failure" not in causes
    assert "Slow DNS" in causes and next(h for h in out.possible_root_causes if h.cause == "Slow DNS").source == "llm"


def test_agent_execution_is_logged(db):
    _analyse(db)
    row = db.query(AgentExecution).filter_by(agent_name="incident_analysis").one()
    assert row.status == "SUCCESS" and row.duration_ms >= 0


# --------------------------------------------------------------------------- Agent 2
def test_memory_retrieves_success_and_failure(db):
    inc, _, analysis = _analyse(db)
    mem = _memory(db, inc, analysis)
    refs = {s.incident_ref: s for s in mem.similar_incidents}
    assert refs["INC-101"].outcome_status == "VERIFIED_FAILURE"
    assert refs["INC-102"].outcome_status == "VERIFIED_SUCCESS"
    assert mem.action_stats["increase_db_pool"].weighted_outcome_score > 0  # learned success
    assert mem.action_stats["restart_app_service"].weighted_outcome_score < 0  # learned failure


def test_memory_unverified_outcome_is_neutral(db):
    inc, _, analysis = _analyse(db)
    st = _memory(db, inc, analysis).action_stats["kill_long_running_queries"]
    assert st.unverified == 1 and st.verified_successes == 0 and st.weighted_outcome_score == 0


def test_memory_scores_are_explainable(db):
    inc, _, analysis = _analyse(db)
    s = _memory(db, inc, analysis).similar_incidents[0]
    assert abs(sum(f.contribution for f in s.score_breakdown) - s.relevance_score) < 1e-3
    assert {f.name for f in s.score_breakdown} >= {"semantic_similarity", "root_cause_match"}


# --------------------------------------------------------------------------- Agent 3
def test_recommendations_ranked_by_verified_history(db):
    _, _, _, _, recs = _pipeline(db)
    order = [r.recommendation_id for r in recs.recommendations]
    assert order.index("REC-RB-DB-001") < order.index("REC-RB-DB-002")  # success beats failure
    top = recs.recommendations[0]
    assert top.recommendation_id == "REC-RB-DB-001"
    assert "INC-102" in top.historical_refs and top.runbook_refs == ["RB-DB-001"]
    assert top.requires_human_approval and top.rollback and top.preconditions
    assert any(f.name == "verified_history" for f in top.ranking_explanation)


def test_recommendation_steps_come_from_runbook(db):
    from app.models import Runbook
    _, _, _, _, recs = _pipeline(db)
    for r in recs.recommendations:
        if r.runbook_refs:
            assert r.steps == db.get(Runbook, r.runbook_refs[0]).steps


def test_diagnostics_when_evidence_insufficient(db):
    inc, ev, analysis = _analyse(db, title="Odd behaviour", description="Users say the page feels strange.",
                                 logs="INFO fine", metrics={"cpu_utilization_percent": 20})
    mem = _memory(db, inc, analysis)
    recs = SolutionRecommendationAgent().execute(RecommendationInput(
        incident_id=inc.id, environment=inc.environment, service=inc.service, analysis=analysis, evidence=ev,
        memory=mem), db)
    kinds = {r.kind for r in recs.recommendations}
    assert "diagnostic" in kinds and "escalation" in kinds and "remediation" not in kinds


# --------------------------------------------------------------------------- Agent 4
def _validate(db, inc, ev, analysis, mem, recs, attempt=0):
    return ValidationSafetyAgent().execute(ValidationInput(
        incident_id=inc.id, environment=inc.environment, evidence=ev, analysis=analysis, memory=mem,
        recommendations=recs, attempt=attempt), db)


def test_validation_approves_grounded_recommendations(db):
    inc, ev, analysis, mem, recs = _pipeline(db)
    report = _validate(db, inc, ev, analysis, mem, recs)
    assert report.outcome == ValidationOutcome.APPROVED
    v = {x.recommendation_id: x for x in report.per_recommendation}
    assert v["REC-RB-DB-001"].outcome == ValidationOutcome.APPROVED


def test_validation_rejects_unsafe_unsupported_recommendation(db):
    inc, ev, analysis, mem, recs = _pipeline(db, inject=True)
    report = _validate(db, inc, ev, analysis, mem, recs)
    assert report.outcome == ValidationOutcome.REJECTED
    bad = next(x for x in report.per_recommendation if x.recommendation_id == "REC-INJECTED-1")
    failed = {f.check for f in bad.findings if not f.passed}
    assert {"evidence_refs_exist", "historical_refs_exist", "runbook_exists", "action_allowlisted",
            "no_destructive_operations", "rollback_present", "human_approval_required",
            "no_contradicting_evidence", "root_cause_supported"} <= failed
    assert bad.safety_findings and bad.contradictions
    assert report.feedback_for_recommender


def test_high_confidence_does_not_bypass_validation(db):
    inc, ev, analysis, mem, recs = _pipeline(db, inject=True)
    injected = next(r for r in recs.recommendations if r.recommendation_id == "REC-INJECTED-1")
    assert injected.confidence == 0.99
    report = _validate(db, inc, ev, analysis, mem, recs)
    assert next(x for x in report.per_recommendation if x.recommendation_id == "REC-INJECTED-1").outcome \
        == ValidationOutcome.REJECTED


def test_validation_detects_misstated_history(db):
    inc, ev, analysis, mem, recs = _pipeline(db)
    r = next(r for r in recs.recommendations if r.recommendation_id == "REC-RB-DB-003")
    r.claimed_historical_outcomes["INC-103"] = "VERIFIED_SUCCESS"  # INC-103 is actually UNVERIFIED
    report = _validate(db, inc, ev, analysis, mem, recs)
    v = next(x for x in report.per_recommendation if x.recommendation_id == "REC-RB-DB-003")
    assert v.outcome == ValidationOutcome.REJECTED
    assert any(f.check == "historical_outcome_claims" and not f.passed for f in v.findings)


def test_validation_blocks_incompatible_environment(db):
    inc, ev, analysis, mem, recs = _pipeline(db, "network_failure")
    inc.environment = "development"  # RB-NET-001 is only approved for production/staging
    report = ValidationSafetyAgent().execute(ValidationInput(
        incident_id=inc.id, environment="development", evidence=ev, analysis=analysis, memory=mem,
        recommendations=recs), db)
    v = next(x for x in report.per_recommendation if x.recommendation_id == "REC-RB-NET-001")
    assert any(f.check == "environment_compatible" and not f.passed for f in v.findings)


def test_correction_repairs_or_withdraws(db):
    inc, ev, analysis, mem, recs = _pipeline(db, inject=True)
    report = _validate(db, inc, ev, analysis, mem, recs)
    fixed = SolutionRecommendationAgent().execute(RecommendationInput(
        incident_id=inc.id, environment=inc.environment, service=inc.service, analysis=analysis, evidence=ev,
        memory=mem, attempt=1, feedback=report, demo_fault_injection=True), db)
    assert "REC-INJECTED-1" not in {r.recommendation_id for r in fixed.recommendations}
    assert _validate(db, inc, ev, analysis, mem, fixed, 1).outcome == ValidationOutcome.APPROVED
