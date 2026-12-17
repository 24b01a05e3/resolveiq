import pytest

from app.agents.analysis_agent import IncidentAnalysisAgent
from app.agents.memory_agent import MemoryAgent
from app.agents.recommendation_agent import SolutionRecommendationAgent
from app.models import AgentExecution, SolutionRecommendation, ValidationReport, WorkflowTransition
from app.orchestrator import IncidentOrchestrator, InvalidTransition, transition
from app.schemas import WorkflowState as S
from app.services.incidents import ConflictError
from tests.helpers import make_incident


def _states(db, inc):
    return [t.to_state for t in db.query(WorkflowTransition).filter_by(incident_id=inc.id)
            .order_by(WorkflowTransition.created_at)]


def test_complete_workflow(db):
    inc = make_incident(db)
    IncidentOrchestrator().process(db, inc.id)
    assert inc.status == S.AWAITING_APPROVAL.value
    assert _states(db, inc) == ["ANALYZING", "MEMORY_RETRIEVAL", "RECOMMENDING", "VALIDATING", "AWAITING_APPROVAL"]
    agents = {r.agent_name for r in db.query(AgentExecution).filter_by(incident_id=inc.id)}
    assert agents == {"incident_analysis", "memory_learning", "solution_recommendation", "validation_safety"}
    assert inc.category == "Database"


def test_validation_correction_loop(db):
    inc = make_incident(db, demo_fault_injection=True)
    IncidentOrchestrator().process(db, inc.id)
    reports = db.query(ValidationReport).filter_by(incident_id=inc.id).order_by(ValidationReport.attempt).all()
    assert [r.outcome for r in reports] == ["REJECTED", "APPROVED"]
    assert inc.status == S.AWAITING_APPROVAL.value
    injected = db.query(SolutionRecommendation).filter_by(incident_id=inc.id, recommendation_ref="REC-INJECTED-1").one()
    assert injected.status == "REJECTED" and injected.attempt == 0


class AlwaysBadRecommender(SolutionRecommendationAgent):
    def execute(self, d, db):
        out = super().execute(d.model_copy(update={"feedback": None, "attempt": 0, "demo_fault_injection": True}), db)
        out.attempt = d.attempt
        return out


def test_retry_limit_and_escalation(db):
    inc = make_incident(db)
    IncidentOrchestrator(recommender=AlwaysBadRecommender()).process(db, inc.id)
    reports = db.query(ValidationReport).filter_by(incident_id=inc.id).all()
    assert len(reports) == 3  # initial + max 2 corrections
    assert all(r.outcome == "REJECTED" for r in reports)
    assert inc.status == S.ESCALATED.value


def test_agent_failure_escalates(db):
    class Boom(IncidentAnalysisAgent):
        def execute(self, d, db):
            raise RuntimeError("boom")
    inc = make_incident(db)
    IncidentOrchestrator(analysis=Boom()).process(db, inc.id)
    assert inc.status == S.ESCALATED.value
    row = db.query(AgentExecution).filter_by(incident_id=inc.id, agent_name="incident_analysis").one()
    assert row.status == "FAILED" and "boom" in row.error


def test_memory_failure_is_partial_not_fatal(db):
    class BrokenMemory(MemoryAgent):
        def execute(self, q, db):
            raise RuntimeError("memory down")
    inc = make_incident(db)
    IncidentOrchestrator(memory=BrokenMemory()).process(db, inc.id)
    assert inc.status in (S.AWAITING_APPROVAL.value, S.ESCALATED.value)
    assert "RECOMMENDING" in _states(db, inc)


def test_cannot_reprocess_and_illegal_transitions(db):
    inc = make_incident(db)
    IncidentOrchestrator().process(db, inc.id)
    with pytest.raises(ConflictError):
        IncidentOrchestrator().process(db, inc.id)
    with pytest.raises(InvalidTransition):
        transition(db, inc, S.RESOLVED)
