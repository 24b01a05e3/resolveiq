"""Typed Pydantic contracts used for agent-to-agent communication and the REST API."""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

CATEGORIES = ["Database", "Network", "API", "Authentication", "Server", "Memory", "CPU", "Application"]
SEVERITIES = ["Low", "Medium", "High", "Critical"]
ENVIRONMENTS = ["production", "staging", "development"]


class WorkflowState(str, Enum):
    RECEIVED = "RECEIVED"
    ANALYZING = "ANALYZING"
    MEMORY_RETRIEVAL = "MEMORY_RETRIEVAL"
    RECOMMENDING = "RECOMMENDING"
    VALIDATING = "VALIDATING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    EXECUTING_SIMULATION = "EXECUTING_SIMULATION"
    VERIFYING = "VERIFYING"
    RESOLVED = "RESOLVED"
    FAILED = "FAILED"
    ESCALATED = "ESCALATED"


class OutcomeStatus(str, Enum):
    SUGGESTED = "SUGGESTED"
    VALIDATED = "VALIDATED"
    APPROVED = "APPROVED"
    EXECUTED = "EXECUTED"
    VERIFIED_SUCCESS = "VERIFIED_SUCCESS"
    VERIFIED_FAILURE = "VERIFIED_FAILURE"
    UNVERIFIED = "UNVERIFIED"


VERIFIED_OUTCOMES = {OutcomeStatus.VERIFIED_SUCCESS.value, OutcomeStatus.VERIFIED_FAILURE.value}


class ValidationOutcome(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    NEEDS_MORE_EVIDENCE = "NEEDS_MORE_EVIDENCE"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"


# --------------------------------------------------------------------------- incident input
class IncidentCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=10, max_length=20000)
    service: str = Field(..., min_length=1, max_length=128)
    environment: Literal["production", "staging", "development"] = "production"
    severity: Optional[Literal["Low", "Medium", "High", "Critical"]] = None
    logs: Optional[str] = Field(default=None, max_length=2_000_000)
    metrics: Optional[dict[str, Any]] = None
    demo_fault_injection: bool = Field(
        default=False,
        description="DEMO ONLY: Agent 3 adds an intentionally unsupported recommendation to its first draft "
                    "so the validation/correction loop can be demonstrated.")


class Evidence(BaseModel):
    evidence_ref: str
    kind: Literal["log", "metric", "description"]
    content: str
    timestamp: Optional[str] = None
    service: Optional[str] = None
    level: Optional[str] = None
    metric_name: Optional[str] = None
    metric_value: Optional[float] = None
    suspicious: bool = False


# --------------------------------------------------------------------------- agent 1
class AnalysisInput(BaseModel):
    incident_id: str
    title: str
    description: str
    service: str
    environment: str
    reported_severity: Optional[str] = None
    evidence: list[Evidence]


class Observation(BaseModel):
    claim: str
    evidence_refs: list[str]
    type: Literal["fact"] = "fact"


class RootCauseHypothesis(BaseModel):
    cause_key: str
    cause: str
    evidence_refs: list[str]
    confidence: float = Field(ge=0.0, le=1.0)
    explanation: str
    status: Literal["HYPOTHESIS"] = "HYPOTHESIS"  # never auto-confirmed
    source: Literal["rules", "llm"] = "rules"


class AnalysisOutput(BaseModel):
    incident_type: str
    severity: str
    affected_services: list[str]
    observations: list[Observation]
    possible_root_causes: list[RootCauseHypothesis]
    abnormal_patterns: list[str]
    confidence: float
    confidence_explanation: str
    suspicious_content_refs: list[str] = []
    summary: str = ""

    @field_validator("incident_type")
    @classmethod
    def _cat(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError(f"unknown category {v}")
        return v


# --------------------------------------------------------------------------- agent 2
class MemoryQuery(BaseModel):
    incident_id: str
    description: str
    category: str
    service: str
    environment: str
    root_causes: list[RootCauseHypothesis]
    top_k: int = 8


class ScoreFactor(BaseModel):
    name: str
    value: float
    weight: float
    contribution: float
    note: str = ""


class SimilarIncident(BaseModel):
    historical_id: str
    incident_ref: str
    title: str
    category: str
    service: str
    environment: str
    root_cause_key: str
    root_cause: str
    solution_title: str
    action_key: str
    runbook_id: Optional[str]
    outcome_status: str
    verified: bool
    recovery_time_minutes: Optional[float]
    semantic_similarity: float
    relevance_score: float
    root_cause_matched: bool = False
    score_breakdown: list[ScoreFactor]
    source: str


class ActionOutcomeStats(BaseModel):
    action_key: str
    verified_successes: int
    verified_failures: int
    unverified: int
    weighted_outcome_score: float  # in [-1, 1]; only verified outcomes contribute
    avg_success_recovery_minutes: Optional[float]
    success_refs: list[str]
    failure_refs: list[str]
    unverified_refs: list[str]
    explanation: str


class MemoryOutput(BaseModel):
    similar_incidents: list[SimilarIncident]
    action_stats: dict[str, ActionOutcomeStats]
    retrieval_mode: Literal["semantic+structured", "structured_only"]
    degraded: bool
    notes: list[str] = []
    memory_backend: str = "local"
    # Advisory text from Hindsight `reflect`. Shown to engineers, never used for ranking.
    reflection: Optional[str] = None
    reflection_error: Optional[str] = None


# --------------------------------------------------------------------------- agent 3
class Recommendation(BaseModel):
    recommendation_id: str
    title: str
    kind: Literal["remediation", "diagnostic", "escalation"]
    root_cause_addressed: Optional[str]
    root_cause_key: Optional[str] = None
    steps: list[str]
    evidence_refs: list[str]
    historical_refs: list[str]
    claimed_historical_outcomes: dict[str, str] = {}
    runbook_refs: list[str]
    action_key: Optional[str]
    expected_benefit: str
    risk_level: Literal["Low", "Medium", "High"]
    preconditions: list[str]
    side_effects: list[str]
    rollback: str
    requires_human_approval: bool
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_explanation: str
    evidence_backed: bool
    score: float = 0.0
    rank: int = 0
    ranking_explanation: list[ScoreFactor] = []
    ranking_summary: str = ""
    environments: list[str] = []


class RecommendationInput(BaseModel):
    incident_id: str
    environment: str
    service: str
    analysis: AnalysisOutput
    evidence: list[Evidence]
    memory: MemoryOutput
    attempt: int = 0
    feedback: Optional["ValidationReportModel"] = None
    demo_fault_injection: bool = False


class RecommendationOutput(BaseModel):
    recommendations: list[Recommendation]
    notes: list[str] = []
    attempt: int = 0


# --------------------------------------------------------------------------- agent 4
class ValidationFinding(BaseModel):
    check: str
    passed: bool
    severity: Literal["info", "warning", "blocking"]
    message: str
    refs: list[str] = []


class RecommendationValidation(BaseModel):
    recommendation_id: str
    outcome: ValidationOutcome
    findings: list[ValidationFinding]
    supported_claims: list[str] = []
    unsupported_claims: list[str] = []
    safety_findings: list[str] = []
    contradictions: list[str] = []


class ValidationReportModel(BaseModel):
    attempt: int
    outcome: ValidationOutcome
    per_recommendation: list[RecommendationValidation]
    analysis_findings: list[ValidationFinding]
    contradictions: list[str]
    unsupported_claims: list[str]
    missing_evidence: list[str]
    safety_findings: list[str]
    llm_review: Optional[str] = None
    feedback_for_recommender: list[str] = []


class ValidationInput(BaseModel):
    incident_id: str
    environment: str
    evidence: list[Evidence]
    analysis: AnalysisOutput
    memory: MemoryOutput
    recommendations: RecommendationOutput
    attempt: int = 0


RecommendationInput.model_rebuild()


# --------------------------------------------------------------------------- remediation & post-mortem
class ApprovalRequest(BaseModel):
    recommendation_id: str
    approver: str = Field(..., min_length=2, max_length=128)
    comment: Optional[str] = None


class RejectionRequest(BaseModel):
    recommendation_id: str
    approver: str = Field(..., min_length=2, max_length=128)
    reason: str = Field(..., min_length=3)


class PostmortemCreate(BaseModel):
    actual_root_cause_key: str = Field(..., min_length=2, max_length=64)
    actual_root_cause: str = Field(..., min_length=3, max_length=255)
    actual_resolution: str = Field(..., min_length=3)
    action_key: str = Field(..., min_length=2, max_length=64)
    success: bool
    recovery_time_minutes: float = Field(..., ge=0, le=100000)
    feedback: str = ""
    submitted_by: str = Field(..., min_length=2, max_length=128)


class MemoryCorrection(BaseModel):
    outcome_status: Optional[OutcomeStatus] = None
    root_cause_key: Optional[str] = None
    root_cause: Optional[str] = None
    recovery_time_minutes: Optional[float] = None
    is_active: Optional[bool] = None
    reason: str = Field(..., min_length=3)
    actor: str = Field(..., min_length=2)
