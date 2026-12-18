"""Read models: full incident report, workflow status, dashboard statistics."""
from __future__ import annotations

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AgentExecution, HistoricalResolution, Incident, IncidentAnalysis, IncidentLog, Postmortem, RemediationAction,
    SolutionRecommendation, ValidationReport, WorkflowTransition,
)
from app.services.incidents import load_evidence


def _iso(dt):
    return dt.isoformat() if dt else None


def incident_summary(inc: Incident) -> dict:
    return {"id": inc.id, "reference": inc.reference, "title": inc.title, "service": inc.service,
            "environment": inc.environment, "severity": inc.severity, "category": inc.category,
            "status": inc.status, "is_simulated": inc.is_simulated, "created_at": _iso(inc.created_at),
            "resolved_at": _iso(inc.resolved_at), "demo_fault_injection": inc.demo_fault_injection}


def recommendations(db: Session, inc: Incident, include_history: bool = False) -> list[dict]:
    rows = db.scalars(select(SolutionRecommendation).where(SolutionRecommendation.incident_id == inc.id)
                      .order_by(SolutionRecommendation.attempt, SolutionRecommendation.rank)).all()
    if not include_history and rows:
        last = max(r.attempt for r in rows)
        rows = [r for r in rows if r.attempt == last]
    actions = {a.recommendation_id: a for a in db.scalars(
        select(RemediationAction).where(RemediationAction.incident_id == inc.id))}
    out = []
    for r in rows:
        a = actions.get(r.id)
        out.append({"db_id": r.id, "attempt": r.attempt, "status": r.status, **r.payload,
                    "remediation": remediation_dict(a) if a else None})
    return out


def remediation_dict(a: RemediationAction) -> dict:
    return {"id": a.id, "action_key": a.action_key, "status": a.status, "approved_by": a.approved_by,
            "approved_at": _iso(a.approved_at), "rejection_reason": a.rejection_reason,
            "executed_at": _iso(a.executed_at), "pre_metrics": a.pre_metrics, "post_metrics": a.post_metrics,
            "execution_log": a.execution_log, "verification": a.verification, "simulated": a.simulated}


def validation_reports(db: Session, inc: Incident) -> list[dict]:
    rows = db.scalars(select(ValidationReport).where(ValidationReport.incident_id == inc.id)
                      .order_by(ValidationReport.attempt)).all()
    return [{"attempt": r.attempt, "outcome": r.outcome, "created_at": _iso(r.created_at), **r.payload} for r in rows]


def agent_history(db: Session, inc: Incident) -> list[dict]:
    rows = db.scalars(select(AgentExecution).where(AgentExecution.incident_id == inc.id)
                      .order_by(AgentExecution.created_at)).all()
    return [{"agent": r.agent_name, "task": r.task, "status": r.status, "input_summary": r.input_summary,
             "output_summary": r.output_summary, "error": r.error, "duration_ms": r.duration_ms,
             "llm_provider": r.llm_provider, "at": _iso(r.created_at)} for r in rows]


def workflow(db: Session, inc: Incident) -> dict:
    rows = db.scalars(select(WorkflowTransition).where(WorkflowTransition.incident_id == inc.id)
                      .order_by(WorkflowTransition.created_at)).all()
    return {"current_state": inc.status,
            "transitions": [{"from": r.from_state, "to": r.to_state, "reason": r.reason, "at": _iso(r.created_at)}
                            for r in rows]}


def incident_report(db: Session, inc: Incident) -> dict:
    analysis = db.scalar(select(IncidentAnalysis).where(IncidentAnalysis.incident_id == inc.id)
                         .order_by(IncidentAnalysis.created_at.desc()))
    reports = validation_reports(db, inc)
    memory = None
    for r in agent_history(db, inc):
        if r["agent"] == "memory_learning":
            memory = r
    pm = db.scalar(select(Postmortem).where(Postmortem.incident_id == inc.id))
    logs = db.scalars(select(IncidentLog).where(IncidentLog.incident_id == inc.id)).all()
    return {
        "incident": {**incident_summary(inc), "description": inc.description, "metrics": inc.metrics},
        "uploads": [{"filename": l.filename, "type": l.content_type, "size_bytes": l.size_bytes} for l in logs],
        "evidence": [e.model_dump() for e in load_evidence(db, inc.id)],
        "analysis": analysis.payload if analysis else None,
        "memory_summary": memory,
        "recommendations": recommendations(db, inc),
        "validation": reports[-1] if reports else None,
        "correction_attempts": max(0, len(reports) - 1),
        "workflow": workflow(db, inc),
        "postmortem": ({"actual_root_cause": pm.actual_root_cause, "action_key": pm.action_key,
                        "success": pm.success, "recovery_time_minutes": pm.recovery_time_minutes,
                        "memory_outcome_status": pm.memory_outcome_status, "submitted_by": pm.submitted_by}
                       if pm else None),
        "disclaimer": "All remediation is SIMULATED. Sample data is simulated demonstration data.",
    }


RECENT_LIMIT = 6


def dashboard_overview(db: Session) -> dict:
    incs = db.scalars(select(Incident)).all()
    open_states = {"RECEIVED", "ANALYZING", "MEMORY_RETRIEVAL", "RECOMMENDING", "VALIDATING",
                   "AWAITING_APPROVAL", "EXECUTING_SIMULATION", "VERIFYING", "FAILED"}
    resolved = [i for i in incs if i.status == "RESOLVED"]
    durations = [(i.resolved_at - i.created_at).total_seconds() / 60 for i in resolved
                 if i.resolved_at and i.created_at]
    hist = db.scalars(select(HistoricalResolution).where(HistoricalResolution.is_active.is_(True))).all()
    vs = sum(1 for h in hist if h.outcome_status == "VERIFIED_SUCCESS")
    vf = sum(1 for h in hist if h.outcome_status == "VERIFIED_FAILURE")
    recent = sorted(incs, key=lambda i: i.created_at, reverse=True)[:RECENT_LIMIT]
    pending = [i for i in incs if i.status != "RESOLVED"]
    in_progress = {"RECEIVED", "ANALYZING", "MEMORY_RETRIEVAL", "RECOMMENDING", "VALIDATING",
                   "EXECUTING_SIMULATION", "VERIFYING"}
    agents = Counter()
    durations_by_agent: dict[str, list[float]] = {}
    for r in db.scalars(select(AgentExecution)).all():
        agents[(r.agent_name, r.status)] += 1
        durations_by_agent.setdefault(r.agent_name, []).append(r.duration_ms)
    return {
        "total_incidents": len(incs),
        "critical_incidents": sum(1 for i in incs if i.severity == "Critical"),
        "open_incidents": sum(1 for i in incs if i.status in open_states),
        "resolved_incidents": len(resolved),
        "escalated_incidents": sum(1 for i in incs if i.status == "ESCALATED"),
        "avg_resolution_minutes": round(sum(durations) / len(durations), 2) if durations else None,
        "verified_success_rate": round(vs / (vs + vf), 3) if (vs + vf) else None,
        # Plain-language breakdown for the overview cards. "Pending" = anything not resolved.
        "pending_incidents": len(pending),
        "pending_breakdown": {
            "awaiting_approval": sum(1 for i in pending if i.status == "AWAITING_APPROVAL"),
            "fix_failed": sum(1 for i in pending if i.status == "FAILED"),
            "in_progress": sum(1 for i in pending if i.status in in_progress),
            "escalated": sum(1 for i in pending if i.status == "ESCALATED"),
        },
        "critical_pending": sum(1 for i in pending if i.severity == "Critical"),
        "verified_successes": vs,
        "verified_outcomes": vs + vf,
        "recent_incidents": [incident_summary(i) for i in recent],
        "agent_activity": [{"agent": a, "executions": sum(v for (n, _), v in agents.items() if n == a),
                            "failures": agents.get((a, "FAILED"), 0),
                            "avg_duration_ms": round(sum(d) / len(d), 2)} for a, d in durations_by_agent.items()],
    }


def categories(db: Session) -> list[dict]:
    c = Counter(i.category or "Unclassified" for i in db.scalars(select(Incident)).all())
    return [{"category": k, "count": v} for k, v in c.most_common()]


def service_health(db: Session) -> list[dict]:
    out: dict[str, dict] = {}
    for i in db.scalars(select(Incident).order_by(Incident.created_at)).all():
        s = out.setdefault(i.service, {"service": i.service, "incidents": 0, "open": 0, "last_status": None})
        s["incidents"] += 1
        s["open"] += i.status not in ("RESOLVED", "ESCALATED")
        s["last_status"] = i.status
    for s in out.values():
        s["health"] = "degraded" if s["open"] else "healthy"
    return list(out.values())
