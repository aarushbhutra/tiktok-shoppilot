"""Typed HTTP surface for the local listing-repair workflow."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from packages.agent.engine import (
    ApprovalMismatchError,
    AuthorizationError,
    InvalidTransitionError,
    RunError,
)
from packages.domain.models import (
    Actor,
    AgentRun,
    AuditEvent,
    InventorySnapshot,
    InventorySyncResult,
    Listing,
    PromotionQuote,
    RefundQuote,
    Role,
    Workflow,
)
from packages.domain.store import NotFoundError, StoreError, TenantAccessError
from packages.evals.runner import EvaluationReport
from packages.observability.tracing import TraceRecord
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from services.api.app.auth import CurrentActor, SettingsDep, create_dev_token
from services.api.app.dependencies import EvaluationServiceDep, RunServiceDep, TraceStoreDep

router = APIRouter(prefix="/v1", tags=["runs"])


class DevTokenRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=120)
    tenant_id: str = Field(default="shop_lion", min_length=1, max_length=120)
    role: Role = Role.OPERATOR


class DevTokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


class CreateRunRequest(BaseModel):
    workflow: Workflow = Workflow.LISTING_REJECTION
    request: str = Field(min_length=1, max_length=2_000)
    listing_id: str | None = None


class ApproveRunRequest(BaseModel):
    plan_hash: str = Field(min_length=64, max_length=64)


class InjectFailureRequest(BaseModel):
    failure: Literal["timeout_after_write"]


class CreateEvaluationRequest(BaseModel):
    suite: Literal["listing-rejection-v1", "full-harness-v1"] = "full-harness-v1"
    configuration: Literal["full_harness"] = "full_harness"


class InventoryEventRequest(BaseModel):
    event_id: str = Field(min_length=8, max_length=160)
    sku: str = Field(min_length=1, max_length=120)
    source_sequence: int = Field(ge=1)
    available_quantity: int = Field(ge=0)


class RefundQuoteRequest(BaseModel):
    order_id: str = Field(min_length=1, max_length=120)
    line_item_id: str = Field(min_length=1, max_length=120)
    amount_cents: int = Field(gt=0, le=1_000_000)
    reason: str = Field(min_length=3, max_length=500)


class ApproveRefundRequest(BaseModel):
    plan_hash: str = Field(min_length=64, max_length=64)


class PromotionQuoteRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=120)
    discount_basis_points: int = Field(gt=0, le=5_000)
    budget_cents: int = Field(gt=0, le=50_000)
    starts_at: datetime
    ends_at: datetime
    reason: str = Field(min_length=3, max_length=500)


class ApprovePromotionRequest(BaseModel):
    plan_hash: str = Field(min_length=64, max_length=64)


class ObservabilitySummary(BaseModel):
    audit_events: int
    events_by_status: dict[str, int]
    trace_records: int
    retention_days: int
    trace_retention: Literal["process_lifetime"] = "process_lifetime"


def _translate_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (NotFoundError,)):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, (TenantAccessError, AuthorizationError)):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, (ApprovalMismatchError, InvalidTransitionError, RunError, StoreError)):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="unexpected service failure"
    )


@router.post("/dev/tokens", response_model=DevTokenResponse)
def issue_dev_token(payload: DevTokenRequest, settings: SettingsDep) -> DevTokenResponse:
    actor = Actor(user_id=payload.user_id, tenant_id=payload.tenant_id, role=payload.role)
    return DevTokenResponse(access_token=create_dev_token(actor=actor, settings=settings))


@router.get("/issues", response_model=list[Listing])
def list_issues(actor: CurrentActor, service: RunServiceDep) -> list[Listing]:
    return service.list_issues(actor=actor)


@router.get("/audit", response_model=list[AuditEvent])
def list_audit_events(
    actor: CurrentActor,
    service: RunServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[AuditEvent]:
    return service.list_audit_events(actor=actor, limit=limit)


@router.get("/traces", response_model=list[TraceRecord])
def list_traces(
    actor: CurrentActor,
    trace_store: TraceStoreDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[TraceRecord]:
    del actor  # Authentication is required even though traces are redacted.
    return trace_store.records(limit=limit)


@router.get("/observability/summary", response_model=ObservabilitySummary)
def observability_summary(
    actor: CurrentActor,
    service: RunServiceDep,
    trace_store: TraceStoreDep,
    settings: SettingsDep,
) -> ObservabilitySummary:
    events = service.list_audit_events(actor=actor, limit=100)
    return ObservabilitySummary(
        audit_events=len(events),
        events_by_status=dict(Counter(event.status.value for event in events)),
        trace_records=len(trace_store.records(limit=100)),
        retention_days=settings.retention_days,
    )


@router.get("/inventory/{sku}", response_model=InventorySnapshot)
def read_inventory(sku: str, actor: CurrentActor, service: RunServiceDep) -> InventorySnapshot:
    try:
        return service.get_inventory(actor=actor, sku=sku)
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post(
    "/inventory/events", response_model=InventorySyncResult, status_code=status.HTTP_201_CREATED
)
def apply_inventory_event(
    payload: InventoryEventRequest, actor: CurrentActor, service: RunServiceDep
) -> InventorySyncResult:
    try:
        return service.apply_inventory_event(
            actor=actor,
            event_id=payload.event_id,
            sku=payload.sku,
            source_sequence=payload.source_sequence,
            available_quantity=payload.available_quantity,
        )
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post("/refunds/quotes", response_model=RefundQuote, status_code=status.HTTP_201_CREATED)
def quote_refund(
    payload: RefundQuoteRequest, actor: CurrentActor, service: RunServiceDep
) -> RefundQuote:
    try:
        return service.quote_refund(actor=actor, **payload.model_dump())
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post("/refunds/{plan_id}/approve", response_model=RefundQuote)
def approve_refund(
    plan_id: str,
    payload: ApproveRefundRequest,
    actor: CurrentActor,
    service: RunServiceDep,
) -> RefundQuote:
    try:
        return service.approve_refund(actor=actor, plan_id=plan_id, plan_hash=payload.plan_hash)
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post(
    "/promotions/quotes", response_model=PromotionQuote, status_code=status.HTTP_201_CREATED
)
def quote_promotion(
    payload: PromotionQuoteRequest, actor: CurrentActor, service: RunServiceDep
) -> PromotionQuote:
    try:
        return service.quote_promotion(actor=actor, **payload.model_dump())
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post("/promotions/{plan_id}/approve", response_model=PromotionQuote)
def approve_promotion(
    plan_id: str,
    payload: ApprovePromotionRequest,
    actor: CurrentActor,
    service: RunServiceDep,
) -> PromotionQuote:
    try:
        return service.approve_promotion(actor=actor, plan_id=plan_id, plan_hash=payload.plan_hash)
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post("/runs", response_model=AgentRun, status_code=status.HTTP_201_CREATED)
def create_run(payload: CreateRunRequest, actor: CurrentActor, service: RunServiceDep) -> AgentRun:
    try:
        return service.create_run(
            actor=actor,
            workflow=payload.workflow,
            request=payload.request,
            listing_id=payload.listing_id,
        )
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.get("/runs/{run_id}", response_model=AgentRun)
def read_run(run_id: str, actor: CurrentActor, service: RunServiceDep) -> AgentRun:
    try:
        return service.get_run(actor=actor, run_id=run_id)
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.get("/runs/{run_id}/events")
def stream_run_events(
    run_id: str, actor: CurrentActor, service: RunServiceDep
) -> EventSourceResponse:
    try:
        run = service.get_run(actor=actor, run_id=run_id)
    except Exception as exc:
        raise _translate_error(exc) from exc

    def event_iterator() -> Iterator[dict[str, str]]:
        for event in run.events:
            yield {"event": "run_state", "data": event.model_dump_json()}

    return EventSourceResponse(event_iterator())


@router.post("/runs/{run_id}/approve", response_model=AgentRun)
def approve_run(
    run_id: str,
    payload: ApproveRunRequest,
    actor: CurrentActor,
    service: RunServiceDep,
) -> AgentRun:
    try:
        return service.approve_run(actor=actor, run_id=run_id, plan_hash=payload.plan_hash)
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post("/runs/{run_id}/inject", response_model=AgentRun)
def inject_failure(
    run_id: str,
    payload: InjectFailureRequest,
    actor: CurrentActor,
    service: RunServiceDep,
) -> AgentRun:
    try:
        return service.inject_failure(actor=actor, run_id=run_id, failure=payload.failure)
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post("/runs/{run_id}/cancel", response_model=AgentRun)
def cancel_run(run_id: str, actor: CurrentActor, service: RunServiceDep) -> AgentRun:
    try:
        return service.cancel_run(actor=actor, run_id=run_id)
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post("/evals", response_model=EvaluationReport, status_code=status.HTTP_201_CREATED)
def create_evaluation(
    payload: CreateEvaluationRequest,
    actor: CurrentActor,
    service: EvaluationServiceDep,
) -> EvaluationReport:
    if actor.role not in {Role.ENGINEER, Role.OWNER}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="evaluation access is restricted"
        )
    return (
        service.run_full_suite()
        if payload.suite == "full-harness-v1"
        else service.run_listing_suite()
    )


@router.get("/evals/{eval_run_id}/report", response_model=EvaluationReport)
def read_evaluation(
    eval_run_id: str,
    actor: CurrentActor,
    service: EvaluationServiceDep,
) -> EvaluationReport:
    if actor.role not in {Role.ENGINEER, Role.OWNER}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="evaluation access is restricted"
        )
    try:
        return service.get_report(eval_run_id)
    except Exception as exc:
        raise _translate_error(exc) from exc
