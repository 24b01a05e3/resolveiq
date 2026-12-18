"""Memory, recommendations/validation, remediation, post-mortem, agents and dashboard routers."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.llm.providers import provider_status
from app.memory.service import get_memory_service
from app.models import AgentExecution, HistoricalResolution, IncidentAnalysis, MemoryFeedback, MemoryReflection
from app.schemas import (
    AnalysisOutput, ApprovalRequest, MemoryCorrection, MemoryQuery, PostmortemCreate, RejectionRequest,
)
from app.services import incidents as svc
from app.services import postmortem as pm_svc
from app.services import reporting
from app.remediation import simulator

memory_router = APIRouter(prefix="/api/memory", tags=["memory"])
rec_router = APIRouter(prefix="/api/incidents", tags=["recommendations"])
remediation_router = APIRouter(prefix="/api", tags=["remediation"])
pm_router = APIRouter(prefix="/api/incidents", tags=["postmortem"])
agents_router = APIRouter(prefix="/api/agents", tags=["agents"])
dashboard_router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def _hist_dict(h: HistoricalResolution) -> dict:
    return {c.name: getattr(h, c.name) for c in h.__table__.columns if c.name != "content_hash"}


# ------------------------------------------------------------------ memory
@memory_router.get("/similar/{incident_id}")
def similar(incident_id: str, db: Session = Depends(get_db)):
    inc = svc.get_incident(db, incident_id)
    a = db.scalar(select(IncidentAnalysis).where(IncidentAnalysis.incident_id == inc.id)
                  .order_by(IncidentAnalysis.created_at.desc()))
    if a is None:
        raise HTTPException(409, "incident has not been analysed yet")
    analysis = AnalysisOutput(**a.payload)
    q = MemoryQuery(incident_id=inc.id, description=f"{inc.title}. {inc.description}", category=analysis.incident_type,
                    service=inc.service, environment=inc.environment, root_causes=analysis.possible_root_causes)
    out = get_memory_service().retrieve(db, q).model_dump()
    refl = db.scalar(select(MemoryReflection).where(MemoryReflection.incident_id == inc.id)
                     .order_by(MemoryReflection.created_at.desc()))
    if refl is not None:  # stored when the pipeline ran; not regenerated on every view
        out["reflection"], out["reflection_error"] = refl.text, refl.error
    return out


@memory_router.get("/resolutions")
def resolutions(include_inactive: bool = False, db: Session = Depends(get_db)):
    stmt = select(HistoricalResolution).order_by(HistoricalResolution.incident_ref)
    if not include_inactive:
        stmt = stmt.where(HistoricalResolution.is_active.is_(True))
    return [_hist_dict(h) for h in db.scalars(stmt)]


@memory_router.get("/resolutions/{record_id}/history")
def resolution_history(record_id: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(MemoryFeedback).where(MemoryFeedback.historical_resolution_id == record_id)
                      .order_by(MemoryFeedback.version)).all()
    return [{"action": r.action, "version": r.version, "previous": r.previous_values, "new": r.new_values,
             "reason": r.reason, "actor": r.actor, "at": r.created_at.isoformat()} for r in rows]


@memory_router.get("/stats")
def learning_stats(db: Session = Depends(get_db)):
    m = get_memory_service()
    return {**m.learning_stats(db), "status": m.status(db)}


@memory_router.patch("/resolutions/{record_id}")
def correct(record_id: str, body: MemoryCorrection, db: Session = Depends(get_db)):
    try:
        rec = get_memory_service().correct(db, record_id, **body.model_dump())
    except KeyError:
        raise HTTPException(404, "memory record not found")
    db.commit()
    return _hist_dict(rec)


@memory_router.post("/rebuild")
def rebuild(db: Session = Depends(get_db)):
    out = get_memory_service().rebuild_index(db)
    db.commit()
    return out


# ------------------------------------------------------------------ recommendations / validation
@rec_router.get("/{incident_id}/recommendations")
def get_recommendations(incident_id: str, all_attempts: bool = False, db: Session = Depends(get_db)):
    return reporting.recommendations(db, svc.get_incident(db, incident_id), include_history=all_attempts)


@rec_router.get("/{incident_id}/validation")
def get_validation(incident_id: str, db: Session = Depends(get_db)):
    return reporting.validation_reports(db, svc.get_incident(db, incident_id))


# ------------------------------------------------------------------ remediation (SIMULATED)
@remediation_router.post("/incidents/{incident_id}/remediation/approve", status_code=201)
def approve(incident_id: str, body: ApprovalRequest, db: Session = Depends(get_db)):
    a = simulator.approve(db, incident_id, body.recommendation_id, body.approver, body.comment)
    db.commit()
    return reporting.remediation_dict(a)


@remediation_router.post("/incidents/{incident_id}/remediation/reject", status_code=201)
def reject(incident_id: str, body: RejectionRequest, db: Session = Depends(get_db)):
    a = simulator.reject(db, incident_id, body.recommendation_id, body.approver, body.reason)
    db.commit()
    return reporting.remediation_dict(a)


@remediation_router.post("/remediation/{action_id}/execute")
def execute(action_id: str, db: Session = Depends(get_db)):
    a = simulator.execute(db, action_id)
    db.commit()
    return reporting.remediation_dict(a)


@remediation_router.post("/remediation/{action_id}/verify")
def verify(action_id: str, db: Session = Depends(get_db)):
    a = simulator.verify(db, action_id)
    db.commit()
    return reporting.remediation_dict(a)


# ------------------------------------------------------------------ post-mortem
@pm_router.post("/{incident_id}/postmortem", status_code=201)
def submit_pm(incident_id: str, body: PostmortemCreate, db: Session = Depends(get_db)):
    out = pm_svc.submit_postmortem(db, get_memory_service(), incident_id, body)
    db.commit()
    return out


@pm_router.get("/{incident_id}/postmortem")
def get_pm(incident_id: str, db: Session = Depends(get_db)):
    pm = pm_svc.get_postmortem(db, incident_id)
    if pm is None:
        raise HTTPException(404, "no post-mortem for this incident")
    return {c.name: getattr(pm, c.name) for c in pm.__table__.columns}


# ------------------------------------------------------------------ agents
@agents_router.get("/executions")
def executions(limit: int = 100, db: Session = Depends(get_db)):
    rows = db.scalars(select(AgentExecution).order_by(AgentExecution.created_at.desc()).limit(min(limit, 500))).all()
    return [{"incident_id": r.incident_id, "agent": r.agent_name, "task": r.task, "status": r.status,
             "duration_ms": r.duration_ms, "input_summary": r.input_summary, "output_summary": r.output_summary,
             "error": r.error, "at": r.created_at.isoformat()} for r in rows]


@agents_router.get("/workflow/{incident_id}")
def workflow_status(incident_id: str, db: Session = Depends(get_db)):
    inc = svc.get_incident(db, incident_id)
    return {**reporting.workflow(db, inc), "agents": reporting.agent_history(db, inc)}


@agents_router.get("/provider")
def provider():
    return provider_status()


# ------------------------------------------------------------------ dashboard
@dashboard_router.get("/overview")
def overview(db: Session = Depends(get_db)):
    return reporting.dashboard_overview(db)


@dashboard_router.get("/impact")
def dashboard_impact(db: Session = Depends(get_db)):
    """Read-only 'Agent impact' metrics, calculated from stored incidents, post-mortems and memory."""
    return reporting.agent_impact(db)


@dashboard_router.get("/categories")
def categories(db: Session = Depends(get_db)):
    return reporting.categories(db)


@dashboard_router.get("/service-health")
def service_health(db: Session = Depends(get_db)):
    return reporting.service_health(db)
