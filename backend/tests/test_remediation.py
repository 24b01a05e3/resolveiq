import pytest

from app.memory.service import get_memory_service
from app.models import HistoricalResolution, RemediationAction
from app.orchestrator import IncidentOrchestrator
from app.remediation import simulator
from app.schemas import PostmortemCreate, WorkflowState as S
from app.services.incidents import ConflictError
from app.services.postmortem import submit_postmortem
from tests.helpers import PM_SUCCESS, make_incident


def _ready(db, **kw):
    inc = make_incident(db, **kw)
    IncidentOrchestrator().process(db, inc.id)
    assert inc.status == S.AWAITING_APPROVAL.value
    return inc


def test_execution_requires_approval(db):
    inc = _ready(db)
    a = simulator.approve(db, inc.id, "REC-RB-DB-001", "alice")
    a.status = "PENDING_APPROVAL"  # tamper: not approved
    with pytest.raises(ConflictError):
        simulator.execute(db, a.id)


def test_rejected_recommendation_cannot_be_approved(db):
    inc = _ready(db, demo_fault_injection=True)
    with pytest.raises(ConflictError):
        simulator.approve(db, inc.id, "REC-INJECTED-1", "alice")


def test_successful_simulation_and_no_repeat_execution(db):
    inc = _ready(db)
    a = simulator.approve(db, inc.id, "REC-RB-DB-001", "alice")
    assert a.approved_by == "alice" and a.approved_at is not None
    with pytest.raises(ConflictError):
        simulator.approve(db, inc.id, "REC-RB-DB-001", "alice")  # duplicate approval
    simulator.execute(db, a.id)
    with pytest.raises(ConflictError):
        simulator.execute(db, a.id)  # no unintended repeat
    simulator.verify(db, a.id)
    assert a.status == "VERIFIED_SUCCESS" and inc.status == S.RESOLVED.value
    assert a.simulated and all("[SIMULATION]" in e["detail"] for e in a.execution_log if e["event"] == "STEP")
    assert a.post_metrics["db_connection_utilization_percent"] < 90


def test_wrong_action_fails_verification(db):
    inc = _ready(db)
    a = simulator.approve(db, inc.id, "REC-RB-DB-002", "alice")  # restart only mitigates pool exhaustion
    simulator.execute(db, a.id)
    simulator.verify(db, a.id)
    assert a.status == "VERIFIED_FAILURE" and inc.status == S.FAILED.value
    # engineer can approve another validated option after a failure
    b = simulator.approve(db, inc.id, "REC-RB-DB-001", "alice")
    simulator.execute(db, b.id)
    simulator.verify(db, b.id)
    assert inc.status == S.RESOLVED.value


def test_rejection_of_all_options_escalates(db):
    inc = _ready(db)
    for ref in ("REC-RB-DB-001", "REC-RB-DB-002", "REC-RB-DB-003"):
        simulator.reject(db, inc.id, ref, "alice", "not now")
    assert inc.status == S.ESCALATED.value
    assert db.query(RemediationAction).filter_by(incident_id=inc.id, status="REJECTED").count() == 3


def test_postmortem_records_verified_outcome_and_changes_ranking(db):
    inc = _ready(db)
    a = simulator.approve(db, inc.id, "REC-RB-DB-001", "alice")
    simulator.execute(db, a.id)
    simulator.verify(db, a.id)
    out = submit_postmortem(db, get_memory_service(), inc.id, PostmortemCreate(**PM_SUCCESS))
    assert out["memory_outcome_status"] == "VERIFIED_SUCCESS" and out["vector_indexed"]
    le = out["learning_effect"]
    assert le["outcome_score_after"] > le["outcome_score_before"]
    with pytest.raises(ConflictError):
        submit_postmortem(db, get_memory_service(), inc.id, PostmortemCreate(**PM_SUCCESS))

    inc2 = _ready(db)
    from app.services.reporting import recommendations
    top = recommendations(db, inc2)[0]
    assert top["recommendation_id"] == "REC-RB-DB-001"
    assert inc.reference in top["historical_refs"]  # first incident's verified outcome is used


def test_postmortem_conflicting_with_verification_stays_unverified(db):
    inc = _ready(db)
    a = simulator.approve(db, inc.id, "REC-RB-DB-002", "alice")
    simulator.execute(db, a.id)
    simulator.verify(db, a.id)  # VERIFIED_FAILURE
    out = submit_postmortem(db, get_memory_service(), inc.id,
                            PostmortemCreate(**{**PM_SUCCESS, "action_key": "restart_app_service", "success": True}))
    assert out["memory_outcome_status"] == "UNVERIFIED"
    rec = db.get(HistoricalResolution, out["historical_resolution_id"])
    assert rec.outcome_status == "UNVERIFIED" and rec.verified_by is None


def test_postmortem_requires_closed_incident(db):
    inc = _ready(db)
    with pytest.raises(ConflictError):
        submit_postmortem(db, get_memory_service(), inc.id, PostmortemCreate(**PM_SUCCESS))
