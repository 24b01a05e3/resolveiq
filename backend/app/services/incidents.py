"""Incident intake: creation, safe log/metric ingestion, deterministic evidence numbering."""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Incident, IncidentEvidence, IncidentLog
from app.parsing.log_parser import ParseError, build_evidence, parse_metrics
from app.schemas import Evidence, IncidentCreate, WorkflowState


class ConflictError(RuntimeError):
    pass


class NotFoundError(LookupError):
    pass


def next_reference(db: Session) -> str:
    n = db.scalar(select(func.count(Incident.id))) or 0
    ref = f"INC-{1001 + n}"
    while db.scalar(select(Incident.id).where(Incident.reference == ref)):
        n += 1
        ref = f"INC-{1001 + n}"
    return ref


def get_incident(db: Session, incident_id: str) -> Incident:
    inc = db.get(Incident, incident_id) or db.scalar(select(Incident).where(Incident.reference == incident_id))
    if inc is None:
        raise NotFoundError(f"incident {incident_id} not found")
    return inc


def create_incident(db: Session, data: IncidentCreate) -> Incident:
    if data.metrics is not None:
        parse_metrics(data.metrics)  # validate early
    inc = Incident(reference=next_reference(db), title=data.title, description=data.description,
                   service=data.service, environment=data.environment, reported_severity=data.severity,
                   severity=data.severity, metrics=data.metrics or {}, status=WorkflowState.RECEIVED.value,
                   demo_fault_injection=data.demo_fault_injection)
    db.add(inc)
    db.flush()
    if data.logs:
        add_log(db, inc, "inline.log", "log", data.logs, rebuild=False)
    rebuild_evidence(db, inc)
    return inc


def _require_editable(inc: Incident) -> None:
    if inc.status != WorkflowState.RECEIVED.value:
        raise ConflictError("evidence can only be added before analysis starts")


def add_log(db: Session, inc: Incident, filename: str, kind: str, text: str, rebuild: bool = True) -> IncidentLog:
    _require_editable(inc)
    raw = text.encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    if db.scalar(select(IncidentLog).where(IncidentLog.incident_id == inc.id, IncidentLog.sha256 == sha)):
        raise ConflictError("this file was already uploaded for the incident")
    log = IncidentLog(incident_id=inc.id, filename=filename[:255], content_type=kind, size_bytes=len(raw),
                      content=text, sha256=sha)
    db.add(log)
    db.flush()
    if rebuild:
        rebuild_evidence(db, inc)
    return log


def set_metrics(db: Session, inc: Incident, metrics: dict | list) -> None:
    _require_editable(inc)
    parse_metrics(metrics)
    if isinstance(metrics, list):
        metrics = {m["name"]: m["value"] for m in metrics}
    inc.metrics = {**(inc.metrics or {}), **metrics}
    db.flush()
    rebuild_evidence(db, inc)


def rebuild_evidence(db: Session, inc: Incident) -> list[Evidence]:
    logs = db.scalars(select(IncidentLog).where(IncidentLog.incident_id == inc.id, IncidentLog.content_type != "metrics")
                      .order_by(IncidentLog.created_at)).all()
    try:
        evidence = build_evidence(inc.description, [(l.content_type, l.content) for l in logs], inc.metrics)
    except ParseError:
        raise
    db.query(IncidentEvidence).filter(IncidentEvidence.incident_id == inc.id).delete()
    for e in evidence:
        db.add(IncidentEvidence(incident_id=inc.id, **e.model_dump()))
    db.flush()
    return evidence


def load_evidence(db: Session, incident_id: str) -> list[Evidence]:
    rows = db.scalars(select(IncidentEvidence).where(IncidentEvidence.incident_id == incident_id)).all()
    order = {"description": 0, "log": 1, "metric": 2}
    rows = sorted(rows, key=lambda r: (order[r.kind], r.evidence_ref))
    return [Evidence(evidence_ref=r.evidence_ref, kind=r.kind, content=r.content, timestamp=r.timestamp,
                     service=r.service, level=r.level, metric_name=r.metric_name, metric_value=r.metric_value,
                     suspicious=r.suspicious) for r in rows]


def metrics_from_json_text(text: str) -> dict | list:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"invalid metrics JSON: {exc}") from exc
