"""Human-approved SIMULATED self-healing.

approve -> execute (simulation only) -> verify. Every step is recorded with actor
and timestamp. Execution only changes simulated metrics stored in the database.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.knowledge import ABNORMAL_RULES
from app.models import Incident, IncidentAnalysis, RemediationAction, SolutionRecommendation
from app.orchestrator import transition
from app.remediation.registry import get_action
from app.schemas import Evidence, WorkflowState as S
from app.services.incidents import ConflictError, NotFoundError, get_incident

HEALTHY_VALUES = [  # (alias substrings, healthy value)
    (("latency", "response_time"), 210.0), (("db_connection", "db_pool", "connection_pool"), 55.0),
    (("error_rate",), 0.4), (("5xx", "http_500", "errors"), 2.0), (("cpu",), 42.0), (("memory", "heap"), 58.0),
    (("packet_loss",), 0.0), (("auth_fail", "login_fail"), 0.0), (("401",), 0.0), (("upstream_latency",), 300.0),
    (("db_query_time", "query_latency"), 120.0),
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _healthy(name: str, value: float) -> float:
    n = name.lower()
    for aliases, healthy in HEALTHY_VALUES:
        if any(a in n for a in aliases):
            return min(value, healthy)
    return value


def health_check(metrics: dict) -> dict:
    """Deterministic health verification against the same thresholds Agent 1 uses."""
    failing = []
    for label, rule in ABNORMAL_RULES:
        for k, v in metrics.items():
            if isinstance(v, (int, float)) and rule.matches(Evidence(evidence_ref="X", kind="metric", content="",
                                                                      metric_name=k, metric_value=float(v))):
                failing.append(f"{label}: {k}={v:g}")
    return {"healthy": not failing, "failing_checks": failing,
            "checked_at": _now().isoformat()}


def _recommendation(db: Session, inc: Incident, rec_ref: str) -> SolutionRecommendation:
    rec = db.scalar(select(SolutionRecommendation).where(
        SolutionRecommendation.incident_id == inc.id, SolutionRecommendation.recommendation_ref == rec_ref,
        SolutionRecommendation.status.notin_(["SUPERSEDED"])).order_by(SolutionRecommendation.attempt.desc()))
    if rec is None:
        raise NotFoundError(f"recommendation {rec_ref} not found for incident")
    return rec


def approve(db: Session, incident_id: str, rec_ref: str, approver: str, comment: str | None = None) -> RemediationAction:
    inc = get_incident(db, incident_id)
    if inc.status not in (S.AWAITING_APPROVAL.value, S.FAILED.value):
        raise ConflictError(f"incident is {inc.status}; approval not possible")
    rec = _recommendation(db, inc, rec_ref)
    if rec.status not in ("VALIDATED", "HUMAN_REVIEW_REQUIRED"):
        raise ConflictError(f"recommendation status {rec.status} cannot be approved (must pass validation)")
    if rec.kind == "escalation" or get_action(rec.action_key) is None:
        raise ConflictError("recommendation has no allowlisted simulated action")
    if db.scalar(select(RemediationAction).where(RemediationAction.recommendation_id == rec.id)):
        raise ConflictError("this recommendation already has an approval decision")
    action = RemediationAction(incident_id=inc.id, recommendation_id=rec.id, action_key=rec.action_key,
                               status="APPROVED", approved_by=approver, approved_at=_now(),
                               execution_log=[{"at": _now().isoformat(), "event": "APPROVED", "by": approver,
                                               "comment": comment or ""}])
    db.add(action)
    db.flush()
    return action


def reject(db: Session, incident_id: str, rec_ref: str, approver: str, reason: str) -> RemediationAction:
    inc = get_incident(db, incident_id)
    if inc.status not in (S.AWAITING_APPROVAL.value, S.FAILED.value):
        raise ConflictError(f"incident is {inc.status}; rejection not possible")
    rec = _recommendation(db, inc, rec_ref)
    if db.scalar(select(RemediationAction).where(RemediationAction.recommendation_id == rec.id)):
        raise ConflictError("this recommendation already has an approval decision")
    action = RemediationAction(incident_id=inc.id, recommendation_id=rec.id, action_key=rec.action_key or "none",
                               status="REJECTED", approved_by=approver, approved_at=_now(), rejection_reason=reason,
                               execution_log=[{"at": _now().isoformat(), "event": "REJECTED", "by": approver,
                                               "reason": reason}])
    db.add(action)
    db.flush()
    remaining = [r for r in db.scalars(select(SolutionRecommendation).where(
        SolutionRecommendation.incident_id == inc.id,
        SolutionRecommendation.status.in_(["VALIDATED", "HUMAN_REVIEW_REQUIRED"]),
        SolutionRecommendation.kind != "escalation"))
        if not db.scalar(select(RemediationAction).where(RemediationAction.recommendation_id == r.id))]
    if not remaining:
        transition(db, inc, S.ESCALATED, "all validated recommendations rejected by engineer")
    return action


def _get_action(db: Session, action_id: str) -> RemediationAction:
    a = db.get(RemediationAction, action_id)
    if a is None:
        raise NotFoundError(f"remediation action {action_id} not found")
    return a


def execute(db: Session, action_id: str) -> RemediationAction:
    a = _get_action(db, action_id)
    if a.status != "APPROVED":
        raise ConflictError(f"action is {a.status}; only APPROVED actions can execute (once)")
    spec = get_action(a.action_key)
    if spec is None:  # defence in depth
        raise ConflictError("action not in allowlisted registry")
    inc = db.get(Incident, a.incident_id)
    transition(db, inc, S.EXECUTING_SIMULATION, f"executing simulated action {a.action_key}")
    a.status = "EXECUTING"
    pre = dict(inc.metrics or {})
    analysis = db.scalar(select(IncidentAnalysis).where(IncidentAnalysis.incident_id == inc.id)
                         .order_by(IncidentAnalysis.created_at.desc()))
    hyps = (analysis.payload or {}).get("possible_root_causes", []) if analysis else []
    sim_cause = hyps[0]["cause_key"] if hyps else None
    log = list(a.execution_log or [])
    for step in spec.duration_steps:
        log.append({"at": _now().isoformat(), "event": "STEP", "detail": f"[SIMULATION] {step}"})
    if spec.read_only:
        post = pre
        effect = "read-only diagnostics collected; no state changed"
    elif sim_cause in spec.resolves:
        post = {k: (_healthy(k, v) if isinstance(v, (int, float)) else v) for k, v in pre.items()}
        effect = f"simulation model: action addresses '{sim_cause}'; metrics normalised"
    elif sim_cause in spec.mitigates:
        post = {k: (round(v * 0.97, 2) if isinstance(v, (int, float)) else v) for k, v in pre.items()}
        effect = f"simulation model: temporary relief only for '{sim_cause}'; metrics relapsed"
    else:
        post = pre
        effect = f"simulation model: action does not address '{sim_cause}'; no improvement"
    log.append({"at": _now().isoformat(), "event": "EXECUTED", "detail": f"[SIMULATION] {effect}"})
    a.pre_metrics, a.post_metrics, a.execution_log = pre, post, log
    a.executed_at, a.status = _now(), "EXECUTED"
    transition(db, inc, S.VERIFYING, "simulation complete; verifying health")
    return a


def verify(db: Session, action_id: str) -> RemediationAction:
    a = _get_action(db, action_id)
    if a.status != "EXECUTED":
        raise ConflictError(f"action is {a.status}; only EXECUTED actions can be verified")
    inc = db.get(Incident, a.incident_id)
    spec = get_action(a.action_key)
    result = health_check(a.post_metrics or {})
    a.verification = {**result, "simulated": True}
    log = list(a.execution_log or [])
    if spec is not None and spec.read_only:
        a.status = "VERIFIED_SUCCESS"
        log.append({"at": _now().isoformat(), "event": "VERIFIED", "detail": "diagnostics collected (no fix expected)"})
        transition(db, inc, S.AWAITING_APPROVAL, "diagnostics collected; awaiting next decision")
    elif result["healthy"]:
        a.status = "VERIFIED_SUCCESS"
        log.append({"at": _now().isoformat(), "event": "VERIFIED", "detail": "all health checks passing"})
        inc.metrics = a.post_metrics
        inc.resolved_at = _now()
        transition(db, inc, S.RESOLVED, f"simulated recovery verified for {a.action_key}")
    else:
        a.status = "VERIFIED_FAILURE"
        log.append({"at": _now().isoformat(), "event": "VERIFIED",
                    "detail": "health checks failing: " + "; ".join(result["failing_checks"])})
        transition(db, inc, S.FAILED, f"simulated recovery failed for {a.action_key}")
    a.execution_log = log
    db.flush()
    return a
