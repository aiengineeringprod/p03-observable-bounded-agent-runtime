"""Versioned API and domain contracts. Extra fields are rejected everywhere.

Model-generated proposals use `Proposal`, which forbids identity fields: tenant and caller
always come from the authenticated credential, never from model output.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

API_VERSION = "v1"
POLICY_VERSION = "policy-2026.12-v1"
TENANT_PATTERN = r"^[A-Za-z0-9._-]{1,80}$"


class Role(StrEnum):
    READER = "reader"
    OPERATOR = "operator"
    STEWARD = "steward"


# Ordered from least to most privileged. Index comparison is the rule.
ROLE_ORDER: tuple[Role, ...] = (Role.READER, Role.OPERATOR, Role.STEWARD)


def role_at_least(role: str, required: str) -> bool:
    return ROLE_ORDER.index(Role(role)) >= ROLE_ORDER.index(Role(required))


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tenant_id: str = Field(pattern=TENANT_PATTERN)
    caller_id: str = Field(pattern=r"^[A-Za-z0-9._@-]{1,80}$")
    role: Role


class TerminationReason(StrEnum):
    COMPLETED = "completed"
    BUDGET_EXHAUSTED = "budget_exhausted"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"
    POLICY_DENIED = "policy_denied"
    DEPENDENCY_FAILED = "dependency_failed"
    UNKNOWN_OUTCOME = "unknown_outcome"
    VALIDATION_FAILED = "validation_failed"
    INTERNAL_FAILURE = "internal_failure"


TERMINAL_STATUSES = frozenset({"completed", "failed"})


class RunCreate(BaseModel):
    """Request to start one bounded agent run. Budgets are explicit and capped server-side."""

    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(pattern=TENANT_PATTERN, examples=["learning-lab"])
    caller_id: str = Field(pattern=r"^[A-Za-z0-9._@-]{1,80}$", examples=["local-engineer"])
    purpose: str = Field(min_length=5, max_length=200, examples=["Answer a leave-policy question"])
    task: str = Field(min_length=3, max_length=500, examples=["How is annual leave accrued?"])
    scenario: str = Field(default="happy-path", pattern=r"^[a-z0-9-]{3,64}$", examples=["happy-path"])
    step_budget: int = Field(default=8, ge=1, le=20, description="Maximum planner decisions in one run.")
    tool_call_budget: int = Field(default=4, ge=1, le=10, description="Maximum logical tool calls.")
    token_budget: int = Field(default=4000, ge=500, le=20000, description="Maximum model tokens (in + out).")
    deadline_seconds: float = Field(default=10.0, ge=1.0, le=30.0, description="Wall-clock deadline for the run.")
    max_retries: int = Field(default=2, ge=0, le=3, description="Retries per tool call after the first attempt.")
    correlation_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._-]{1,64}$")


class BudgetUsage(BaseModel):
    steps: int = 0
    tool_calls: int = 0
    retries: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    invalid_proposals: int = 0
    injection_flags: int = 0
    elapsed_ms: int = 0


class BudgetLimits(BaseModel):
    step_budget: int
    tool_call_budget: int
    token_budget: int
    deadline_seconds: float
    max_retries: int


class EvidenceRef(BaseModel):
    ref: str = Field(examples=["tool:policy_lookup#1"])
    sha256: str = Field(description="Hash of the tool output. The output itself is not persisted.")
    trust: Literal["untrusted"] = "untrusted"


class RunView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    tenant_id: str
    caller_id: str
    purpose: str
    scenario: str
    task_preview: str
    status: Literal["queued", "running", "completed", "failed"]
    termination_reason: TerminationReason | None = None
    error_code: str | None = None
    error_message: str | None = None
    answer: str | None = None
    evidence: list[EvidenceRef] = []
    limits: BudgetLimits
    usage: BudgetUsage
    estimated_cost_usd: float
    idempotency_key: str | None = None
    correlation_id: str
    trace_id: str
    cancel_requested: bool
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    policy_version: str = POLICY_VERSION


class SpanView(BaseModel):
    span_id: str
    parent_span_id: str | None
    seq: int
    name: str
    kind: Literal["ingress", "model", "validate", "policy", "tool", "verify", "finish"]
    status: Literal["ok", "error", "denied", "timeout", "unknown", "skipped", "running"]
    offset_ms: int
    duration_ms: int
    attributes: dict[str, Any] = {}


class TraceView(BaseModel):
    run_id: str
    trace_id: str
    spans: list[SpanView]


class AuditEvent(BaseModel):
    seq: int
    action: str = Field(examples=["policy.authorize"])
    actor: str
    resource: str
    policy_version: str
    outcome: Literal["allowed", "denied", "recorded", "flagged"]
    created_at: datetime


class ToolView(BaseModel):
    name: str
    description: str
    required_role: Role
    side_effect: bool
    requires_idempotency_key: bool


class ScenarioView(BaseModel):
    name: str
    description: str
    expected_reason: TerminationReason
    step_count: int


class OpsSummary(BaseModel):
    window: str
    runs_total: int
    runs_running: int
    by_reason: dict[str, int]
    latency_ms: dict[str, float]
    tool_calls: int
    tool_retries: int
    policy_denials: int
    injection_flags: int
    tokens_total: int
    estimated_cost_usd: float


class Proposal(BaseModel):
    """Shape of a model proposal. Unknown keys (including tenant_id, caller_id, role) are rejected."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["tool", "finish"]
    tool: str | None = Field(default=None, max_length=64)
    arguments: dict[str, Any] = {}
    answer: str | None = Field(default=None, max_length=1000)
    cites: list[str] = []


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: str


class SessionView(BaseModel):
    tenant_id: str
    caller_id: str
    role: Role
    provider: str
    fault_injection: bool
    policy_version: str
    api_version: str = API_VERSION


class CancelResponse(BaseModel):
    run_id: str
    cancel_requested: bool
    status: str
