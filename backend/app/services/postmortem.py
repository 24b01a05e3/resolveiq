"""Post-mortem submission -> verified memory update (outcome-based learning)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.memory.service import MemoryService
from app.models import HistoricalResolution, Postmortem, RemediationAction, Runbook
from app.schemas import MemoryQuery, OutcomeStatus, PostmortemCreate, RootCauseHypothesis, WorkflowState as S
from app.services.incidents import ConflictError, get_incident

CLOSED_STATES = {S.RESOLVED.value, S.FAILED.value, S.ESCALATED.value}


def _stats_snapshot(db: Session, memory: MemoryService, inc, cause_key: str, cause: str) -> dict:
    q = MemoryQuery(incident_id="__preview__", description=f"{inc.title}. {inc.description}",
                    category=inc.category or "Application", service=inc.service, environment=inc.environment,
                    root_causes=[RootCauseHypothesis(cause_key=cause_key, cause=cause, evidence_refs=["DESC-001"],
                                                     confidence=0.9, explanation="post-mortem root cause")])
    out = memory.retrieve(db, q)
    return {k: v.model_dump() for k, v in out.action_stats.items()}


def submit_postmortem(db: Session, memory: MemoryService, incident_id: str, data: PostmortemCreate) -> dict:
    inc = get_incident(db, incident_id)
    if inc.status not in CLOSED_STATES:
        raise ConflictError(f"post-mortem requires a closed incident (RESOLVED/FAILED/ESCALATED); it is {inc.status}")
    if db.scalar(select(Postmortem).where(Postmortem.incident_id == inc.id)):
        raise ConflictError("post-mortem already submitted for this incident")

    # Determine whether the outcome is appropriately verified.
    sim = db.scalar(select(RemediationAction).where(
        RemediationAction.incident_id == inc.id, RemediationAction.action_key == data.action_key,
        RemediationAction.status.in_(["VERIFIED_SUCCESS", "VERIFIED_FAILURE"]))
        .order_by(RemediationAction.executed_at.desc()))
    notes = []
    if sim is not None:
        sim_success = sim.status == "VERIFIED_SUCCESS"
        if sim_success == data.success:
            outcome = OutcomeStatus.VERIFIED_SUCCESS if data.success else OutcomeStatus.VERIFIED_FAILURE
            notes.append(f"Engineer post-mortem agrees with simulated health verification ({sim.status}).")
        else:
            outcome = OutcomeStatus.UNVERIFIED
            notes.append(f"Conflict: engineer reported success={data.success} but health verification was "
                         f"{sim.status}. Stored as UNVERIFIED; it will not influence ranking until corrected.")
    else:
        outcome = OutcomeStatus.VERIFIED_SUCCESS if data.success else OutcomeStatus.VERIFIED_FAILURE
        notes.append("No simulated execution for this action; outcome is engineer-attested via post-mortem.")

    before = _stats_snapshot(db, memory, inc, data.actual_root_cause_key, data.actual_root_cause)
    runbook = db.scalar(select(Runbook).where(Runbook.action_key == data.action_key))
    rec = memory.add_resolution(
        db, actor=data.submitted_by, incident_ref=inc.reference, source_incident_id=inc.id, title=inc.title,
        description=inc.description, category=inc.category or "Application", service=inc.service,
        environment=inc.environment, root_cause_key=data.actual_root_cause_key, root_cause=data.actual_root_cause,
        solution_title=data.actual_resolution[:255], action_key=data.action_key,
        runbook_id=runbook.id if runbook else None, outcome_status=outcome.value,
        recovery_time_minutes=data.recovery_time_minutes, evidence_summary=data.feedback or data.actual_resolution,
        source="postmortem", verified_by=data.submitted_by if outcome != OutcomeStatus.UNVERIFIED else None,
        is_simulated=inc.is_simulated)
    pm = Postmortem(incident_id=inc.id, submitted_by=data.submitted_by, memory_outcome_status=outcome.value,
                    historical_resolution_id=rec.id,
                    **data.model_dump(exclude={"submitted_by"}))
    db.add(pm)
    db.flush()
    after = _stats_snapshot(db, memory, inc, data.actual_root_cause_key, data.actual_root_cause)
    a_before = before.get(data.action_key, {}).get("weighted_outcome_score")
    a_after = after.get(data.action_key, {}).get("weighted_outcome_score")
    return {
        "postmortem_id": pm.id, "historical_resolution_id": rec.id, "incident_ref": inc.reference,
        "memory_outcome_status": outcome.value, "vector_indexed": rec.vector_indexed, "notes": notes,
        "learning_effect": {
            "action_key": data.action_key, "outcome_score_before": a_before, "outcome_score_after": a_after,
            "explanation": (f"Future '{data.actual_root_cause_key}' incidents will see '{data.action_key}' with "
                            f"outcome score {a_before} -> {a_after}, citing {inc.reference}."
                            if outcome != OutcomeStatus.UNVERIFIED else
                            "Unverified outcome stored separately; ranking unchanged."),
            "stats_before": before, "stats_after": after}}


def get_postmortem(db: Session, incident_id: str) -> Postmortem | None:
    inc = get_incident(db, incident_id)
    return db.scalar(select(Postmortem).where(Postmortem.incident_id == inc.id))


def historical_for_incident(db: Session, incident_id: str) -> HistoricalResolution | None:
    return db.scalar(select(HistoricalResolution).where(HistoricalResolution.source_incident_id == incident_id))
