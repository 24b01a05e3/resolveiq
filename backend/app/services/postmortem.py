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
    failed_attempts = []
    if outcome != OutcomeStatus.UNVERIFIED:
        failed_attempts = learn_failed_attempts(db, memory, inc, data.action_key, data.actual_root_cause_key,
                                                data.actual_root_cause, data.submitted_by)
        notes += [f"Also learned: '{f['action_key']}' failed health verification in {inc.reference}; "
                  f"stored as VERIFIED_FAILURE so it ranks lower next time." for f in failed_attempts]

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
        "failed_attempts_learned": failed_attempts,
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
    """The memory record of the fix the post-mortem confirmed (failed attempts have their own records)."""
    pm = db.scalar(select(Postmortem).where(Postmortem.incident_id == incident_id))
    return db.get(HistoricalResolution, pm.historical_resolution_id) if pm else None


def learn_failed_attempts(db: Session, memory: MemoryService, inc, fixed_action: str, cause_key: str,
                          cause: str, engineer: str) -> list[dict]:
    """Store each fix that health verification proved FAILED during this incident as VERIFIED_FAILURE.

    Only failures confirmed by verification are stored, and only once the engineer's post-mortem has
    confirmed the root cause, so the next similar incident ranks that fix lower and cites where it failed.
    """
    failed = db.scalars(select(RemediationAction).where(
        RemediationAction.incident_id == inc.id, RemediationAction.status == "VERIFIED_FAILURE",
        RemediationAction.action_key.is_not(None), RemediationAction.action_key != fixed_action)
        .order_by(RemediationAction.executed_at)).all()
    learned = []
    for key in dict.fromkeys(a.action_key for a in failed):
        if db.scalar(select(HistoricalResolution).where(
                HistoricalResolution.source_incident_id == inc.id, HistoricalResolution.action_key == key,
                HistoricalResolution.is_active.is_(True))):
            continue  # already learned
        rb = db.scalar(select(Runbook).where(Runbook.action_key == key))
        rec = memory.add_resolution(
            db, actor=engineer, incident_ref=inc.reference, source_incident_id=inc.id, title=inc.title,
            description=inc.description, category=inc.category or "Application", service=inc.service,
            environment=inc.environment, root_cause_key=cause_key, root_cause=cause,
            solution_title=(rb.title if rb else key)[:255], action_key=key, runbook_id=rb.id if rb else None,
            outcome_status=OutcomeStatus.VERIFIED_FAILURE.value, recovery_time_minutes=None,
            evidence_summary=f"Tried during {inc.reference}; simulated health verification failed.",
            source="postmortem", verified_by=engineer, is_simulated=inc.is_simulated)
        learned.append({"action_key": key, "historical_resolution_id": rec.id})
    return learned


def backfill_failed_attempts(db: Session, memory: MemoryService) -> int:
    """Catch up post-mortems submitted before failed attempts were learned. Safe to run repeatedly."""
    count = 0
    for pm in db.scalars(select(Postmortem).where(Postmortem.memory_outcome_status != OutcomeStatus.UNVERIFIED.value)):
        inc = get_incident(db, pm.incident_id)
        count += len(learn_failed_attempts(db, memory, inc, pm.action_key, pm.actual_root_cause_key,
                                           pm.actual_root_cause, pm.submitted_by))
    return count
