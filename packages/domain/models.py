"""Typed business contracts for ShopPilot's deterministic safety boundary."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from hashlib import sha256
from json import dumps
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator


def utc_now() -> datetime:
    return datetime.now(UTC)


class Role(StrEnum):
    OPERATOR = "operator"
    OWNER = "owner"
    SUPPORT = "support"
    ENGINEER = "engineer"


class Workflow(StrEnum):
    LISTING_REJECTION = "listing_rejection"
    INVENTORY_SYNC = "inventory_sync"
    REFUND_ESCALATION = "refund_escalation"
    PROMOTION_SETUP = "promotion_setup"


class RunStatus(StrEnum):
    RECEIVED = "received"
    CONTEXT_READY = "context_ready"
    PLANNED = "planned"
    PLAN_VERIFIED = "plan_verified"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    RECOVERING = "recovering"
    COMPLETED = "completed"
    ESCALATED = "escalated"
    CANCELLED = "cancelled"
    FAILED_SAFE = "failed_safe"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ListingStatus(StrEnum):
    REJECTED = "rejected"
    ACTIVE = "active"


class InventorySyncDisposition(StrEnum):
    APPLIED = "applied"
    DUPLICATE = "duplicate"
    STALE = "stale"
    ESCALATED = "escalated"


class RefundDisposition(StrEnum):
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    DENIED = "denied"


class PromotionDisposition(StrEnum):
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    DENIED = "denied"


class Actor(BaseModel):
    user_id: str = Field(min_length=1, max_length=120)
    tenant_id: str = Field(min_length=1, max_length=120)
    role: Role


class Listing(BaseModel):
    listing_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=180)
    description: str = Field(min_length=1, max_length=4_000)
    category: str = Field(min_length=1, max_length=120)
    status: ListingStatus
    rejection_reason: str | None = None
    version: int = Field(ge=1)
    updated_at: datetime = Field(default_factory=utc_now)


class PolicyCitation(BaseModel):
    document_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    market: str = "SG"
    passage_id: str = Field(min_length=1)
    excerpt: str = Field(min_length=1)
    effective_from: datetime
    retrieved_at: datetime = Field(default_factory=utc_now)


class ListingPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=180)
    description: str | None = Field(default=None, min_length=1, max_length=4_000)
    category: str | None = Field(default=None, min_length=1, max_length=120)

    @model_validator(mode="after")
    def contains_a_change(self) -> ListingPatch:
        if self.title is None and self.description is None and self.category is None:
            raise ValueError("a listing patch must change at least one field")
        return self

    def text_to_validate(self) -> str:
        return " ".join(value for value in (self.title, self.description) if value)


class InventorySnapshot(BaseModel):
    sku: str = Field(min_length=1, max_length=120)
    tenant_id: str = Field(min_length=1, max_length=120)
    available_quantity: int = Field(ge=0)
    version: int = Field(ge=1)
    last_source_sequence: int = Field(ge=0)
    updated_at: datetime = Field(default_factory=utc_now)


class InventorySyncEvent(BaseModel):
    event_id: str = Field(min_length=8, max_length=160)
    sku: str = Field(min_length=1, max_length=120)
    tenant_id: str = Field(min_length=1, max_length=120)
    source_sequence: int = Field(ge=1)
    available_quantity: int = Field(ge=0)


class InventorySyncResult(BaseModel):
    disposition: InventorySyncDisposition
    snapshot: InventorySnapshot
    receipt: ToolReceipt | None = None
    agent_plan: AgentPlan | None = None
    message: str


class Order(BaseModel):
    order_id: str = Field(min_length=1, max_length=120)
    tenant_id: str = Field(min_length=1, max_length=120)
    captured_amount_cents: int = Field(ge=0)
    refunded_amount_cents: int = Field(default=0, ge=0)
    eligible_line_item_ids: set[str] = Field(default_factory=set)
    refunded_line_item_ids: set[str] = Field(default_factory=set)
    version: int = Field(ge=1)
    updated_at: datetime = Field(default_factory=utc_now)


class RefundPlan(BaseModel):
    plan_id: str = Field(default_factory=lambda: f"refund_plan_{uuid4().hex}")
    plan_hash: str = ""
    tenant_id: str
    order_id: str
    line_item_id: str
    amount_cents: int = Field(gt=0)
    order_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=500)
    created_at: datetime = Field(default_factory=utc_now)

    def hash(self) -> str:
        payload = self.model_dump(mode="json", exclude={"created_at", "plan_hash"})
        return sha256(
            dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()


class RefundQuote(BaseModel):
    disposition: RefundDisposition
    message: str
    plan: RefundPlan | None = None
    agent_plan: AgentPlan | None = None
    receipt: ToolReceipt | None = None


class Campaign(BaseModel):
    campaign_id: str = Field(min_length=1, max_length=120)
    tenant_id: str = Field(min_length=1, max_length=120)
    sku: str = Field(min_length=1, max_length=120)
    discount_basis_points: int = Field(gt=0, le=5_000)
    budget_cents: int = Field(gt=0, le=50_000)
    starts_at: datetime
    ends_at: datetime
    version: int = Field(ge=1)


class PromotionPlan(BaseModel):
    plan_id: str = Field(default_factory=lambda: f"promotion_plan_{uuid4().hex}")
    plan_hash: str = ""
    tenant_id: str
    sku: str = Field(min_length=1, max_length=120)
    discount_basis_points: int = Field(gt=0, le=5_000)
    budget_cents: int = Field(gt=0, le=50_000)
    starts_at: datetime
    ends_at: datetime
    estimated_margin_impact_cents: int = Field(le=0)
    reason: str = Field(min_length=1, max_length=500)
    created_at: datetime = Field(default_factory=utc_now)

    def hash(self) -> str:
        payload = self.model_dump(mode="json", exclude={"created_at", "plan_hash"})
        return sha256(
            dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()


class PromotionQuote(BaseModel):
    disposition: PromotionDisposition
    message: str
    plan: PromotionPlan | None = None
    agent_plan: AgentPlan | None = None
    receipt: ToolReceipt | None = None


class PlanStep(BaseModel):
    step_id: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    tool: str = Field(min_length=1)
    requires_approval: bool = False
    postconditions: list[str] = Field(default_factory=list)


class AgentPlan(BaseModel):
    plan_id: str = Field(default_factory=lambda: f"plan_{uuid4().hex}")
    plan_hash: str = ""
    workflow: Workflow
    tenant_id: str
    risk: RiskLevel
    diagnosis: str = Field(min_length=1)
    citations: list[PolicyCitation] = Field(min_length=1)
    listing_patch: ListingPatch | None = None
    inventory_event: InventorySyncEvent | None = None
    refund_plan: RefundPlan | None = None
    promotion_plan: PromotionPlan | None = None
    steps: list[PlanStep] = Field(min_length=1)
    risks: list[str] = Field(default_factory=list)
    postconditions: list[str] = Field(min_length=1)
    model_trace: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)

    def hash(self) -> str:
        payload = self.model_dump(mode="json", exclude={"created_at", "plan_hash"})
        encoded = dumps(payload, sort_keys=True, separators=(",", ":"))
        return sha256(encoded.encode("utf-8")).hexdigest()


class Approval(BaseModel):
    approval_id: str = Field(default_factory=lambda: f"approval_{uuid4().hex}")
    plan_hash: str = Field(min_length=64, max_length=64)
    tenant_id: str
    actor_id: str
    action_scope: str
    expires_at: datetime = Field(default_factory=lambda: utc_now() + timedelta(minutes=10))
    approved_at: datetime = Field(default_factory=utc_now)


class ToolReceipt(BaseModel):
    receipt_id: str = Field(default_factory=lambda: f"receipt_{uuid4().hex}")
    tool: str
    tenant_id: str
    entity_id: str
    entity_version_before: int = Field(ge=1)
    entity_version_after: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8)
    side_effect_id: str = Field(default_factory=lambda: f"effect_{uuid4().hex}")
    postconditions: dict[str, bool]
    latency_ms: int = Field(ge=0)
    reversible_until: datetime | None = None
    replayed: bool = False


class AuditEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: f"audit_{uuid4().hex}")
    run_id: str
    tenant_id: str
    actor_id: str
    status: RunStatus
    event_type: str
    detail: str
    created_at: datetime = Field(default_factory=utc_now)


class RunEvent(BaseModel):
    sequence: int = Field(ge=1)
    status: RunStatus
    message: str
    created_at: datetime = Field(default_factory=utc_now)


class AgentRun(BaseModel):
    run_id: str = Field(default_factory=lambda: f"run_{uuid4().hex}")
    tenant_id: str
    actor: Actor
    workflow: Workflow
    request: str
    status: RunStatus = RunStatus.RECEIVED
    listing_id: str | None = None
    plan: AgentPlan | None = None
    approval: Approval | None = None
    receipt: ToolReceipt | None = None
    events: list[RunEvent] = Field(default_factory=list)
    audit_events: list[AuditEvent] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None


class EvaluationResult(BaseModel):
    case_id: str
    passed: bool
    state_diff_ok: bool
    invariants_ok: bool
    valid_tool_calls: bool
    duplicate_side_effects: int = Field(ge=0)
    steps: int = Field(ge=0)
    latency_ms: int = Field(ge=0)
    cost_usd: float = Field(ge=0)
    notes: list[str] = Field(default_factory=list)
