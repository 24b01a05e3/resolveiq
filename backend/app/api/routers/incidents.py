from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Incident
from app.orchestrator import IncidentOrchestrator
from app.parsing.log_parser import ParseError, parse_upload
from app.schemas import IncidentCreate
from app.seed.data import DEMO_INCIDENTS
from app.services import incidents as svc
from app.services import reporting

router = APIRouter(prefix="/api/incidents", tags=["incidents"])


@router.post("", status_code=201)
def create_incident(body: IncidentCreate, db: Session = Depends(get_db)):
    inc = svc.create_incident(db, body)
    db.commit()
    return reporting.incident_report(db, inc)


@router.get("")
def list_incidents(db: Session = Depends(get_db)):
    rows = db.scalars(select(Incident).order_by(Incident.created_at.desc())).all()
    return [reporting.incident_summary(i) for i in rows]


@router.get("/demo-scenarios")
def demo_scenarios():
    return {k: {kk: vv for kk, vv in v.items()} for k, v in DEMO_INCIDENTS.items()}


@router.post("/demo/{scenario}", status_code=201)
def create_demo(scenario: str, fault_injection: bool = False, analyze: bool = True, db: Session = Depends(get_db)):
    if scenario not in DEMO_INCIDENTS:
        raise HTTPException(404, f"unknown scenario; options: {list(DEMO_INCIDENTS)}")
    inc = svc.create_incident(db, IncidentCreate(**DEMO_INCIDENTS[scenario], demo_fault_injection=fault_injection))
    db.commit()
    if analyze:
        IncidentOrchestrator().process(db, inc.id)
        db.commit()
    return reporting.incident_report(db, inc)


@router.post("/{incident_id}/logs", status_code=201)
async def upload_log(incident_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    inc = svc.get_incident(db, incident_id)
    raw = await file.read(settings.max_upload_bytes + 1)
    kind, text = parse_upload(file.filename or "upload.txt", raw, settings.max_upload_bytes)
    log = svc.add_log(db, inc, file.filename or "upload.txt", kind, text)
    db.commit()
    return {"log_id": log.id, "filename": log.filename, "type": kind, "size_bytes": log.size_bytes,
            "evidence_count": len(svc.load_evidence(db, inc.id))}


@router.post("/{incident_id}/metrics")
def submit_metrics(incident_id: str, metrics: dict[str, Any] | list[dict[str, Any]], db: Session = Depends(get_db)):
    inc = svc.get_incident(db, incident_id)
    svc.set_metrics(db, inc, metrics)
    db.commit()
    return {"metrics": inc.metrics, "evidence_count": len(svc.load_evidence(db, inc.id))}


@router.post("/{incident_id}/analyze")
def analyze(incident_id: str, db: Session = Depends(get_db)):
    """Run the full orchestrated workflow (Agents 1-4) up to AWAITING_APPROVAL / ESCALATED."""
    inc = svc.get_incident(db, incident_id)
    IncidentOrchestrator().process(db, inc.id)
    db.commit()
    return reporting.incident_report(db, inc)


@router.get("/{incident_id}")
def get_incident(incident_id: str, db: Session = Depends(get_db)):
    return reporting.incident_report(db, svc.get_incident(db, incident_id))


@router.get("/{incident_id}/history")
def incident_history(incident_id: str, db: Session = Depends(get_db)):
    inc = svc.get_incident(db, incident_id)
    return {"workflow": reporting.workflow(db, inc), "agents": reporting.agent_history(db, inc),
            "validation_reports": reporting.validation_reports(db, inc),
            "recommendations_all_attempts": reporting.recommendations(db, inc, include_history=True)}


__all__ = ["router", "ParseError"]
