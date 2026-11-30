"""Shared Pydantic models for the RDR investigation harness."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    """Base model that rejects unexpected fields."""

    model_config = ConfigDict(extra="forbid")


class Incident(StrictModel):
    """User-reported RDR incident."""

    incident_id: str
    title: str
    description: str
    support_request: str

    application: str = "RDR"
    incident_date: date | None = None
    reported_status: str | None = None

    vin: str | None = None
    dealer_id: str | None = None
    submission_id: str | None = None
    rdr_id: str | None = None
    correlation_id: str | None = None


class IncidentContext(StrictModel):
    """Small, incident-specific working memory."""

    incident: Incident
    run_id: str
    environment: str = "synthetic"
    authorized_sources: list[
        Literal["database", "logs", "browser", "docs"]
    ] = Field(default_factory=list)

    max_tool_calls: int = 20
    time_window_start: datetime | None = None
    time_window_end: datetime | None = None
    relevant_entity_ids: list[str] = Field(default_factory=list)
    findings: list[AgentFinding] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    completed_tasks: list[str] = Field(default_factory=list)
    hypotheses: list[str] = Field(default_factory=list)
    rca_summary: str | None = None
    investigation_status: str = "created"
    hitl_status: Literal["not_required", "pending", "approved", "rejected", "executed"] = "not_required"


class Evidence(StrictModel):
    """Trusted evidence record created by Python tools."""

    evidence_id: str
    incident_id: str
    run_id: str

    source: Literal[
        "database",
        "logs",
        "browser",
        "docs",
    ]

    locator: str
    observed_at: datetime
    observation: str

    artifact: str | None = None
    supports_diagnosis: bool | None = None


class AgentFinding(StrictModel):
    """Structured result returned by one specialist."""

    specialist: Literal[
        "database",
        "logs",
        "browser",
        "docs",
    ]

    status: Literal[
        "findings",
        "no_match",
        "unavailable",
        "inconclusive",
    ]

    summary: str
    observations: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    hypotheses: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    suggested_next_steps: list[str] = Field(default_factory=list)


IncidentContext.model_rebuild()


class InvestigationState(StrictModel):
    """Persisted state for one investigation run."""

    incident_id: str
    run_id: str
    status: Literal[
        "created",
        "investigating",
        "diagnosed",
        "inconclusive",
        "failed",
    ]

    manager_turns: int = 0
    specialist_turns: int = 0
    tool_calls: int = 0
    investigation_rounds: int = 0

    collected_evidence_ids: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    updated_at: datetime


class RootCauseAnalysis(StrictModel):
    """Final evidence-backed Layer 2 investigation result."""

    incident_id: str
    run_id: str

    diagnosis_status: Literal[
        "diagnosed",
        "inconclusive",
        "failed",
    ]

    summary: str
    cause: str | None = None
    impact: str | None = None

    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)

    recommended_action: str
    escalation_reason: str | None = None


class Layer1Result(StrictModel):
    """Result from retrieval-first Layer 1 resolution."""

    resolved: bool
    summary: str
    recommended_action: str
    source_evidence_ids: list[str] = Field(default_factory=list)
    applicability_notes: list[str] = Field(default_factory=list)
    escalation_reason: str | None = None


class DataChangeRequest(StrictModel):
    """Synthetic data-change request awaiting policy evaluation."""

    request_id: str
    title: str
    description: str
    vin: str | None = None
    dealer_id: str | None = None
    submission_id: str | None = None
    rdr_id: str | None = None
    field: str
    proposed_value: str
    policy_status: Literal["eligible", "blocked"]
    policy_reason: str


class PendingChange(StrictModel):
    """Exact business update prepared for human approval."""

    request_id: str
    vin: str
    field: Literal["customer_name", "delivery_date", "sale_type"]
    old_value: str | None
    new_value: str
    row_version: int
    status: Literal["pending", "approved", "rejected", "executed", "failed"]
