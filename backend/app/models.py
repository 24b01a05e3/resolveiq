"""SQLAlchemy ORM models. SQLite is the authoritative source of truth.

All IDs are UUID strings (portable to PostgreSQL). All timestamps are UTC.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


# --------------------------------------------------------------------------- incidents
class Incident(TimestampMixin, Base):
    __tablename__ = "incidents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    reference: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # e.g. INC-1001
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    service: Mapped[str] = mapped_column(String(128), index=True)
    environment: Mapped[str] = mapped_column(String(32), index=True, default="production")
    reported_severity: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    severity: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="RECEIVED", index=True)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    demo_fault_injection: Mapped[bool] = mapped_column(Boolean, default=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    logs = relationship("IncidentLog", back_populates="incident", cascade="all, delete-orphan")
    evidence = relationship("IncidentEvidence", back_populates="incident", cascade="all, delete-orphan")


class IncidentLog(TimestampMixin, Base):
    __tablename__ = "incident_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(16))  # txt | log | json | metrics
    size_bytes: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    incident = relationship("Incident", back_populates="logs")
    __table_args__ = (UniqueConstraint("incident_id", "sha256", name="uq_log_per_incident"),)


class IncidentEvidence(TimestampMixin, Base):
    __tablename__ = "incident_evidence"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    evidence_ref: Mapped[str] = mapped_column(String(32))  # LOG-001, METRIC-002, DESC-001
    kind: Mapped[str] = mapped_column(String(16))  # log | metric | description
    timestamp: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    service: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    level: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    content: Mapped[str] = mapped_column(Text)
    metric_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    metric_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    suspicious: Mapped[bool] = mapped_column(Boolean, default=False)  # prompt-injection flag
    incident = relationship("Incident", back_populates="evidence")
    __table_args__ = (UniqueConstraint("incident_id", "evidence_ref", name="uq_evidence_ref"),)


class IncidentAnalysis(TimestampMixin, Base):
    __tablename__ = "incident_analysis"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[float] = mapped_column(Float)
    payload: Mapped[dict] = mapped_column(JSON)  # full AnalysisOutput


class RootCause(TimestampMixin, Base):
    __tablename__ = "root_causes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("incident_analysis.id", ondelete="CASCADE"), index=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    cause_key: Mapped[str] = mapped_column(String(64))
    cause: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16), default="HYPOTHESIS")  # HYPOTHESIS | CONFIRMED
    confidence: Mapped[float] = mapped_column(Float)
    evidence_refs: Mapped[list] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text)


# --------------------------------------------------------------------------- knowledge
class Runbook(TimestampMixin, Base):
    """Trusted, approved operational procedures. Never derived from incident content."""
    __tablename__ = "runbooks"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # RB-DB-001
    title: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(32), index=True)
    root_cause_keys: Mapped[list] = mapped_column(JSON, default=list)
    action_key: Mapped[str] = mapped_column(String(64))
    steps: Mapped[list] = mapped_column(JSON, default=list)
    preconditions: Mapped[list] = mapped_column(JSON, default=list)
    side_effects: Mapped[list] = mapped_column(JSON, default=list)
    rollback: Mapped[str] = mapped_column(Text)
    risk_level: Mapped[str] = mapped_column(String(16))  # Low | Medium | High
    environments: Mapped[list] = mapped_column(JSON, default=list)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    approved: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class HistoricalResolution(TimestampMixin, Base):
    """Authoritative historical knowledge record with its full outcome lifecycle."""
    __tablename__ = "historical_resolutions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_ref: Mapped[str] = mapped_column(String(32), index=True)
    source_incident_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(32), index=True)
    service: Mapped[str] = mapped_column(String(128), index=True)
    environment: Mapped[str] = mapped_column(String(32))
    root_cause_key: Mapped[str] = mapped_column(String(64), index=True)
    root_cause: Mapped[str] = mapped_column(String(255))
    solution_title: Mapped[str] = mapped_column(String(255))
    action_key: Mapped[str] = mapped_column(String(64), index=True)
    runbook_id: Mapped[Optional[str]] = mapped_column(ForeignKey("runbooks.id"), nullable=True)
    # SUGGESTED | VALIDATED | APPROVED | EXECUTED | VERIFIED_SUCCESS | VERIFIED_FAILURE | UNVERIFIED
    outcome_status: Mapped[str] = mapped_column(String(24), index=True)
    recovery_time_minutes: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    evidence_summary: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(16), default="seed")  # seed | postmortem
    verified_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    vector_indexed: Mapped[bool] = mapped_column(Boolean, default=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (Index("ix_hist_cause_outcome", "root_cause_key", "outcome_status"),)


class MemoryFeedback(TimestampMixin, Base):
    """Audit/version history for memory: creations, corrections, re-index events."""
    __tablename__ = "memory_feedback"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    historical_resolution_id: Mapped[str] = mapped_column(
        ForeignKey("historical_resolutions.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(32))  # CREATED | CORRECTED | DEACTIVATED | OUTCOME_UPDATED
    previous_values: Mapped[dict] = mapped_column(JSON, default=dict)
    new_values: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(128), default="system")
    version: Mapped[int] = mapped_column(Integer, default=1)


# --------------------------------------------------------------------------- recommendations
class SolutionRecommendation(TimestampMixin, Base):
    __tablename__ = "solution_recommendations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    recommendation_ref: Mapped[str] = mapped_column(String(32))  # REC-1
    attempt: Mapped[int] = mapped_column(Integer, default=0)  # 0 = first draft, 1..2 = corrections
    rank: Mapped[int] = mapped_column(Integer)
    score: Mapped[float] = mapped_column(Float)
    title: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16))  # remediation | diagnostic | escalation
    action_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    runbook_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    # DRAFT | VALIDATED | REJECTED | NEEDS_MORE_EVIDENCE | HUMAN_REVIEW_REQUIRED | SUPERSEDED
    status: Mapped[str] = mapped_column(String(24), default="DRAFT", index=True)
    payload: Mapped[dict] = mapped_column(JSON)


class ValidationReport(TimestampMixin, Base):
    __tablename__ = "validation_reports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    attempt: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict] = mapped_column(JSON)


class RemediationAction(TimestampMixin, Base):
    __tablename__ = "remediation_actions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    recommendation_id: Mapped[str] = mapped_column(ForeignKey("solution_recommendations.id", ondelete="CASCADE"))
    action_key: Mapped[str] = mapped_column(String(64))
    # PENDING_APPROVAL | APPROVED | REJECTED | EXECUTING | EXECUTED | VERIFIED_SUCCESS | VERIFIED_FAILURE
    status: Mapped[str] = mapped_column(String(24), default="PENDING_APPROVAL")
    approved_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    executed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    pre_metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    post_metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    execution_log: Mapped[list] = mapped_column(JSON, default=list)
    verification: Mapped[dict] = mapped_column(JSON, default=dict)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("recommendation_id", name="uq_one_action_per_recommendation"),)


class Postmortem(TimestampMixin, Base):
    __tablename__ = "postmortems"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), unique=True)
    actual_root_cause_key: Mapped[str] = mapped_column(String(64))
    actual_root_cause: Mapped[str] = mapped_column(String(255))
    actual_resolution: Mapped[str] = mapped_column(Text)
    action_key: Mapped[str] = mapped_column(String(64))
    success: Mapped[bool] = mapped_column(Boolean)
    recovery_time_minutes: Mapped[float] = mapped_column(Float)
    feedback: Mapped[str] = mapped_column(Text, default="")
    submitted_by: Mapped[str] = mapped_column(String(128))
    memory_outcome_status: Mapped[str] = mapped_column(String(24))
    historical_resolution_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)


# --------------------------------------------------------------------------- audit
class AgentExecution(TimestampMixin, Base):
    __tablename__ = "agent_execution_history"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[Optional[str]] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True, nullable=True)
    agent_name: Mapped[str] = mapped_column(String(64), index=True)
    task: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16))  # SUCCESS | FAILED
    input_summary: Mapped[str] = mapped_column(Text)
    output_summary: Mapped[str] = mapped_column(Text)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[float] = mapped_column(Float)
    llm_provider: Mapped[str] = mapped_column(String(32), default="mock")


class MemoryReflection(TimestampMixin, Base):
    """Advisory Hindsight `reflect` answer produced by Agent 2 for one incident. Never used for ranking."""
    __tablename__ = "memory_reflections"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    backend: Mapped[str] = mapped_column(String(32))
    text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class WorkflowTransition(TimestampMixin, Base):
    __tablename__ = "workflow_transitions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    from_state: Mapped[str] = mapped_column(String(32))
    to_state: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text, default="")


class SystemEvent(TimestampMixin, Base):
    """Records degraded states (e.g. vector index unavailable) instead of failing silently."""
    __tablename__ = "system_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    component: Mapped[str] = mapped_column(String(64))
    level: Mapped[str] = mapped_column(String(16))  # INFO | DEGRADED | ERROR
    message: Mapped[str] = mapped_column(Text)
