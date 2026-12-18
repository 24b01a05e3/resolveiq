"""Read models: full incident report, workflow status, dashboard statistics."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AgentExecution, HistoricalResolution, Incident, IncidentAnalysis, IncidentLog, Postmortem, RemediationAction,
    RootCause, SolutionRecommendation, ValidationReport, WorkflowTransition,
)
from app.config import settings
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
    # Prefer the engineer-recorded recovery time from the post-mortem; clock time from report to
    # resolution also counts hours spent waiting for someone to click Approve.
    pm_minutes = {p.incident_id: p.recovery_time_minutes for p in db.scalars(select(Postmortem)).all()
                  if p.recovery_time_minutes is not None}
    durations = [pm_minutes[i.id] if i.id in pm_minutes else (i.resolved_at - i.created_at).total_seconds() / 60
                 for i in resolved if i.id in pm_minutes or (i.resolved_at and i.created_at)]
    hist = db.scalars(select(HistoricalResolution).where(HistoricalResolution.is_active.is_(True))).all()
    vs = sum(1 for h in hist if h.outcome_status == "VERIFIED_SUCCESS")
    vf = sum(1 for h in hist if h.outcome_status == "VERIFIED_FAILURE")
    recent = sorted(incs, key=lambda i: i.created_at, reverse=True)[:RECENT_LIMIT]
    pending = [i for i in incs if i.status != "RESOLVED"]
    in_progress = {"RECEIVED", "ANALYZING", "MEMORY_RETRIEVAL", "RECOMMENDING", "VALIDATING",
                   "EXECUTING_SIMULATION", "VERIFYING"}
    matched = memory_matches(db, recent)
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
        "recent_incidents": [{**incident_summary(i), "memory_matched": matched.get(i.id)} for i in recent],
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


# ------------------------------------------------------------------ agent impact
# Read-only metrics that show whether the agents helped. Every number is calculated
# from stored incidents, recommendations, remediations, post-mortems and memory.

PRIORITY = {"Critical": "P1", "High": "P2", "Medium": "P3", "Low": "P4"}
SLA_MINUTES = {"P1": 60, "P2": 240, "P3": 1440, "P4": 4320}


def _utc(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def memory_matches(db: Session, incs) -> dict:
    """incident id -> True/False: did the validated recommendations cite a real past incident?
    None when the incident has no recommendations yet."""
    ids = [i.id for i in incs]
    if not ids:
        return {}
    known = set(db.scalars(select(HistoricalResolution.incident_ref)).all())
    latest: dict[str, int] = {}
    rows = db.scalars(select(SolutionRecommendation).where(SolutionRecommendation.incident_id.in_(ids))).all()
    for r in rows:
        latest[r.incident_id] = max(latest.get(r.incident_id, -1), r.attempt)
    out = {i: False for i in latest}
    for r in rows:
        if r.attempt == latest[r.incident_id] and any(ref in known for ref in (r.payload or {}).get("historical_refs", [])):
            out[r.incident_id] = True
    return out


def _top_root_cause(db: Session, inc_id: str):
    analysis = db.scalar(select(IncidentAnalysis).where(IncidentAnalysis.incident_id == inc_id)
                         .order_by(IncidentAnalysis.created_at.desc()))
    if not analysis:
        return None
    rc = db.scalar(select(RootCause).where(RootCause.analysis_id == analysis.id)
                   .order_by(RootCause.confidence.desc()))
    return rc.cause_key if rc else None


def _pct(n, d):
    return round(100 * n / d) if d else None


def agent_impact(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    incs = db.scalars(select(Incident)).all()
    by_id = {i.id: i for i in incs}
    hist = db.scalars(select(HistoricalResolution).where(HistoricalResolution.is_active.is_(True))).all()
    pms = db.scalars(select(Postmortem)).all()
    pm_by_inc = {p.incident_id: p for p in pms}
    actions = db.scalars(select(RemediationAction)).all()
    executed: dict[str, list[RemediationAction]] = defaultdict(list)
    for a in actions:
        if a.executed_at:
            executed[a.incident_id].append(a)

    # 1. Memory match rate: incidents whose recommendations cited a real past incident.
    matches = memory_matches(db, incs)
    matched = sum(1 for v in matches.values() if v)

    # 2. Before vs now: past (pre-ResolveIQ) verified recovery time for the same root cause
    #    versus the recovery time the engineer recorded in this incident's successful post-mortem.
    baseline: dict[str, list[float]] = defaultdict(list)
    for h in hist:
        if h.source == "seed" and h.recovery_time_minutes is not None and h.outcome_status in (
                "VERIFIED_SUCCESS", "VERIFIED_FAILURE"):
            baseline[h.root_cause_key].append(h.recovery_time_minutes)
    compared = []
    for p in pms:
        inc = by_id.get(p.incident_id)
        past = baseline.get(p.actual_root_cause_key)
        if not inc or not p.success or not past or p.recovery_time_minutes is None:
            continue
        before = sum(past) / len(past)
        compared.append({"reference": inc.reference, "category": inc.category or "Unclassified",
                         "before": before, "now": p.recovery_time_minutes})
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for c in compared:
        by_cat[c["category"]].append(c)
    before_avg = sum(c["before"] for c in compared) / len(compared) if compared else None
    now_avg = sum(c["now"] for c in compared) / len(compared) if compared else None
    saved = sum(max(0.0, c["before"] - c["now"]) for c in compared)

    # 3. Failed fixes avoided: for incidents where a fix was executed, fixes that memory already
    #    knew had FAILED for the same root cause (recorded before this incident) and were not repeated.
    failed_by_cause: dict[str, list[HistoricalResolution]] = defaultdict(list)
    for h in hist:
        if h.outcome_status == "VERIFIED_FAILURE":
            failed_by_cause[h.root_cause_key].append(h)
    avoided, avoided_examples = 0, []
    for inc_id, acts in executed.items():
        inc = by_id.get(inc_id)
        cause = (pm_by_inc[inc_id].actual_root_cause_key if inc_id in pm_by_inc else _top_root_cause(db, inc_id))
        if not inc or not cause:
            continue
        used = {a.action_key for a in acts}
        known_bad = {h.action_key: h.incident_ref for h in failed_by_cause.get(cause, [])
                     if h.source_incident_id != inc_id and _utc(h.created_at) <= _utc(inc.created_at)}
        for action, ref in known_bad.items():
            if action not in used:
                avoided += 1
                if len(avoided_examples) < 3:
                    avoided_examples.append({"incident": inc.reference, "action_key": action, "failed_in": ref})

    # 4. First-fix success: resolved incidents fixed by the first executed remediation.
    resolved = [i for i in incs if i.status == "RESOLVED"]
    first_fix = sum(1 for i in resolved if len(executed.get(i.id, [])) == 1)

    # 5. Root-cause accuracy: the engineer's confirmed root cause equals Agent 1's top hypothesis.
    judged = [(p, _top_root_cause(db, p.incident_id)) for p in pms]
    judged = [(p, top) for p, top in judged if top]
    correct = sum(1 for p, top in judged if p.actual_root_cause_key == top)

    # 6. SLA, by priority (Critical = P1 ... Low = P4).
    def minutes_to_resolve(i):
        p = pm_by_inc.get(i.id)
        if p and p.recovery_time_minutes is not None:
            return p.recovery_time_minutes
        if i.resolved_at and i.created_at:
            return (_utc(i.resolved_at) - _utc(i.created_at)).total_seconds() / 60
        return None
    breached = 0
    timed = 0
    for i in resolved:
        m = minutes_to_resolve(i)
        if m is None:
            continue
        timed += 1
        breached += m > SLA_MINUTES.get(PRIORITY.get(i.severity, "P4"), SLA_MINUTES["P4"])
    open_past_sla = sum(
        1 for i in incs if i.status not in ("RESOLVED", "ESCALATED") and i.created_at
        and (now - _utc(i.created_at)).total_seconds() / 60 > SLA_MINUTES.get(PRIORITY.get(i.severity, "P4"), 4320))
    priorities = Counter(PRIORITY.get(i.severity) for i in incs if PRIORITY.get(i.severity))

    rnd = lambda x: round(x, 1) if x is not None else None
    return {
        "speed": {
            "before_minutes": rnd(before_avg), "now_minutes": rnd(now_avg),
            "faster_percent": (round(100 * (before_avg - now_avg) / before_avg)
                               if before_avg and now_avg is not None else None),
            "incidents_compared": len(compared),
            "time_saved_minutes": rnd(saved),
            "cost_per_minute_inr": settings.cost_per_minute_inr,
            "cost_saved_inr": round(saved * settings.cost_per_minute_inr),
            "by_category": [{"category": k, "before_minutes": rnd(sum(c["before"] for c in v) / len(v)),
                             "now_minutes": rnd(sum(c["now"] for c in v) / len(v)), "incidents": len(v)}
                            for k, v in sorted(by_cat.items())],
        },
        "sla": {"targets_minutes": SLA_MINUTES, "resolved_with_time": timed, "breached": breached,
                "breach_percent": _pct(breached, timed), "open_past_sla": open_past_sla},
        "intelligence": {
            "memory_match": {"matched": matched, "analysed": len(matches), "percent": _pct(matched, len(matches))},
            "failed_fixes_avoided": {"count": avoided, "examples": avoided_examples},
            "first_fix_success": {"first_fix": first_fix, "resolved": len(resolved),
                                  "percent": _pct(first_fix, len(resolved))},
            "root_cause_accuracy": {"correct": correct, "postmortems": len(judged), "percent": _pct(correct, len(judged))},
        },
        "priorities": [{"priority": p, "label": s, "count": priorities.get(p, 0), "sla_minutes": SLA_MINUTES[p]}
                       for s, p in PRIORITY.items()],
        "simulated": True,
    }
