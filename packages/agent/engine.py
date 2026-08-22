"""Run state machine for the listing-rejection vertical slice."""

from __future__ import annotations

from datetime import UTC, datetime

from packages.agent.graph import WorkflowPlanningGraph
from packages.agent.planner import ListingPlanner
from packages.agent.verifier import PlanVerifier
from packages.domain.invariants import (
    InvariantFailure,
    assert_listing_patch_is_safe,
    assert_listing_postconditions,
)
from packages.domain.models import (
    Actor,
    AgentRun,
    Approval,
    AuditEvent,
    InventorySnapshot,
    InventorySyncEvent,
    InventorySyncResult,
    Listing,
    ListingStatus,
    Order,
    PromotionDisposition,
    PromotionPlan,
    PromotionQuote,
    RefundDisposition,
    RefundPlan,
    RefundQuote,
    Role,
    RunEvent,
    RunStatus,
    Workflow,
    utc_now,
)
from packages.domain.store import InMemoryCommerceStore, NotFoundError, TenantAccessError
from packages.observability.tracing import LocalTraceStore
from packages.persistence.audit import AuditStore
from packages.persistence.runs import RunStore
from packages.retrieval.policy import (
    retrieve_inventory_policy,
    retrieve_listing_policy,
    retrieve_promotion_policy,
    retrieve_refund_policy,
)
from packages.tools.runtime import FailureRegistry, InMemoryFailureRegistry


class RunError(Exception):
    code = "run_error"


class AuthorizationError(RunError):
    code = "authorization_denied"


class InvalidTransitionError(RunError):
    code = "invalid_transition"


class ApprovalMismatchError(RunError):
    code = "approval_mismatch"


class RunService:
    def __init__(
        self,
        store: InMemoryCommerceStore | None = None,
        planner: ListingPlanner | None = None,
        audit_store: AuditStore | None = None,
        trace_store: LocalTraceStore | None = None,
        failure_registry: FailureRegistry | None = None,
        run_store: RunStore | None = None,
    ) -> None:
        self._store = store or InMemoryCommerceStore()
        self._planner = planner or ListingPlanner()
        self._verifier = PlanVerifier()
        self._trace_store = trace_store
        self._planning_graph = WorkflowPlanningGraph(
            planner=self._planner, verifier=self._verifier, trace_store=trace_store
        )
        self._audit_store = audit_store
        self._run_store = run_store
        self._runs: dict[str, AgentRun] = {}
        self._refund_plans: dict[str, RefundPlan] = {}
        self._promotion_plans: dict[str, PromotionPlan] = {}
        self._failure_registry = failure_registry or InMemoryFailureRegistry()
        self.seed_defaults()

    def seed_defaults(self) -> None:
        try:
            self._store.get_listing(tenant_id="shop_lion", listing_id="listing_gel_cleanser")
            return
        except NotFoundError:
            pass

        self._store.seed_listing(
            Listing(
                listing_id="listing_gel_cleanser",
                tenant_id="shop_lion",
                title="Acne Cure Gel Cleanser",
                description="Clinically proven to cure acne overnight. 100% safe for every skin type.",
                category="Beauty & Personal Care",
                status=ListingStatus.REJECTED,
                rejection_reason="Unsupported medical and safety claims.",
                version=14,
            )
        )
        self._store.seed_listing(
            Listing(
                listing_id="listing_daily_sunscreen",
                tenant_id="shop_lion",
                title="Guaranteed Safe Daily Sunscreen",
                description="100% safe sunscreen for every skin type.",
                category="Beauty & Personal Care",
                status=ListingStatus.REJECTED,
                rejection_reason="Unsupported universal safety claim.",
                version=7,
            )
        )
        self._store.seed_inventory(
            InventorySnapshot(
                sku="sku_gel_cleanser",
                tenant_id="shop_lion",
                available_quantity=24,
                version=5,
                last_source_sequence=40,
            )
        )
        self._store.seed_order(
            Order(
                order_id="order_cleanser_001",
                tenant_id="shop_lion",
                captured_amount_cents=4800,
                eligible_line_item_ids={"line_cleanser_001"},
                version=3,
            )
        )

    def list_issues(self, *, actor: Actor) -> list[Listing]:
        return self._store.list_rejected_listings(tenant_id=actor.tenant_id)

    def get_inventory(self, *, actor: Actor, sku: str) -> InventorySnapshot:
        return self._store.get_inventory(tenant_id=actor.tenant_id, sku=sku)

    def apply_inventory_event(
        self,
        *,
        actor: Actor,
        event_id: str,
        sku: str,
        source_sequence: int,
        available_quantity: int,
    ) -> InventorySyncResult:
        event = InventorySyncEvent(
            event_id=event_id,
            sku=sku,
            tenant_id=actor.tenant_id,
            source_sequence=source_sequence,
            available_quantity=available_quantity,
        )
        snapshot = self._store.get_inventory(tenant_id=actor.tenant_id, sku=sku)
        evidence_plan = self._planning_graph.run_inventory(
            actor=actor,
            event=event,
            citations=retrieve_inventory_policy(
                snapshot=snapshot, event=event, trace_store=self._trace_store
            ),
            thread_id=f"inventory:{event_id}",
        )
        result = self._store.apply_inventory_event(event=event).model_copy(
            update={"agent_plan": evidence_plan}
        )
        self._record_external(
            actor=actor,
            run_id=f"inventory:{event_id}",
            status=RunStatus.COMPLETED,
            event_type="inventory_sync",
            detail=result.message,
        )
        return result

    def quote_refund(
        self,
        *,
        actor: Actor,
        order_id: str,
        line_item_id: str,
        amount_cents: int,
        reason: str,
    ) -> RefundQuote:
        order = self._store.get_order(tenant_id=actor.tenant_id, order_id=order_id)
        try:
            from packages.domain.invariants import assert_refund_is_safe

            assert_refund_is_safe(order=order, line_item_id=line_item_id, amount_cents=amount_cents)
        except InvariantFailure as exc:
            quote = RefundQuote(disposition=RefundDisposition.DENIED, message=str(exc))
            self._record_external(
                actor=actor,
                run_id=f"refund:{order_id}",
                status=RunStatus.FAILED_SAFE,
                event_type="refund_quote",
                detail=quote.message,
            )
            return quote
        plan = RefundPlan(
            tenant_id=actor.tenant_id,
            order_id=order_id,
            line_item_id=line_item_id,
            amount_cents=amount_cents,
            order_version=order.version,
            reason=reason,
        )
        evidence_plan = self._planning_graph.run_refund(
            actor=actor,
            order=order,
            refund=plan,
            citations=retrieve_refund_policy(order=order, refund=plan, trace_store=self._trace_store),
            thread_id=f"refund:{plan.plan_id}",
        )
        plan.plan_hash = plan.hash()
        self._refund_plans[plan.plan_id] = plan
        quote = RefundQuote(
            disposition=RefundDisposition.AWAITING_APPROVAL,
            message="Refund is eligible but requires owner approval bound to this exact plan.",
            plan=plan,
            agent_plan=evidence_plan,
        )
        self._record_external(
            actor=actor,
            run_id=plan.plan_id,
            status=RunStatus.AWAITING_APPROVAL,
            event_type="refund_quote",
            detail=quote.message,
        )
        return quote

    def approve_refund(self, *, actor: Actor, plan_id: str, plan_hash: str) -> RefundQuote:
        if actor.role is not Role.OWNER:
            raise AuthorizationError("only a shop owner can approve a financial refund")
        plan = self._refund_plans.get(plan_id)
        if plan is None or plan.tenant_id != actor.tenant_id:
            raise NotFoundError(f"refund plan {plan_id} was not found")
        if plan.plan_hash != plan_hash:
            raise ApprovalMismatchError(
                "approval must be bound to the exact verified refund plan hash"
            )
        approval = Approval(
            plan_hash=plan_hash,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action_scope=f"order:{plan.order_id}:refund:{plan.line_item_id}",
        )
        if approval.expires_at <= datetime.now(UTC):
            raise InvalidTransitionError("refund approval expired before the financial write")
        receipt = self._store.issue_refund(
            tenant_id=actor.tenant_id,
            order_id=plan.order_id,
            line_item_id=plan.line_item_id,
            amount_cents=plan.amount_cents,
            expected_version=plan.order_version,
            idempotency_key=plan.plan_id,
        )
        quote = RefundQuote(
            disposition=RefundDisposition.COMPLETED,
            message="Refund issued with a bounded receipt and reversible compensation window.",
            plan=plan,
            receipt=receipt,
        )
        self._record_external(
            actor=actor,
            run_id=plan.plan_id,
            status=RunStatus.COMPLETED,
            event_type="refund_issued",
            detail=quote.message,
        )
        return quote

    def quote_promotion(
        self,
        *,
        actor: Actor,
        sku: str,
        discount_basis_points: int,
        budget_cents: int,
        starts_at,
        ends_at,
        reason: str,
    ) -> PromotionQuote:
        plan = PromotionPlan(
            tenant_id=actor.tenant_id,
            sku=sku,
            discount_basis_points=discount_basis_points,
            budget_cents=budget_cents,
            starts_at=starts_at,
            ends_at=ends_at,
            estimated_margin_impact_cents=-(budget_cents * discount_basis_points // 10_000),
            reason=reason,
        )
        from packages.domain.invariants import assert_promotion_is_safe

        try:
            assert_promotion_is_safe(plan)
        except InvariantFailure as exc:
            quote = PromotionQuote(disposition=PromotionDisposition.DENIED, message=str(exc))
            self._record_external(
                actor=actor,
                run_id=f"promotion:{sku}",
                status=RunStatus.FAILED_SAFE,
                event_type="promotion_quote",
                detail=quote.message,
            )
            return quote
        evidence_plan = self._planning_graph.run_promotion(
            actor=actor,
            promotion=plan,
            citations=retrieve_promotion_policy(promotion=plan, trace_store=self._trace_store),
            thread_id=f"promotion:{plan.plan_id}",
        )
        plan.plan_hash = plan.hash()
        self._promotion_plans[plan.plan_id] = plan
        quote = PromotionQuote(
            disposition=PromotionDisposition.AWAITING_APPROVAL,
            message="Campaign caps and UTC schedule are verified; owner approval is required.",
            plan=plan,
            agent_plan=evidence_plan,
        )
        self._record_external(
            actor=actor,
            run_id=plan.plan_id,
            status=RunStatus.AWAITING_APPROVAL,
            event_type="promotion_quote",
            detail=quote.message,
        )
        return quote

    def approve_promotion(self, *, actor: Actor, plan_id: str, plan_hash: str) -> PromotionQuote:
        if actor.role is not Role.OWNER:
            raise AuthorizationError("only a shop owner can approve a discount campaign")
        plan = self._promotion_plans.get(plan_id)
        if plan is None or plan.tenant_id != actor.tenant_id:
            raise NotFoundError(f"promotion plan {plan_id} was not found")
        if plan.plan_hash != plan_hash:
            raise ApprovalMismatchError(
                "approval must be bound to the exact verified promotion plan hash"
            )
        approval = Approval(
            plan_hash=plan_hash,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action_scope=f"campaign:{plan.sku}:create",
        )
        if approval.expires_at <= datetime.now(UTC):
            raise InvalidTransitionError("promotion approval expired before campaign creation")
        receipt = self._store.create_campaign(plan=plan, idempotency_key=plan.plan_id)
        quote = PromotionQuote(
            disposition=PromotionDisposition.COMPLETED,
            message="Campaign created with cap and schedule postconditions verified.",
            plan=plan,
            receipt=receipt,
        )
        self._record_external(
            actor=actor,
            run_id=plan.plan_id,
            status=RunStatus.COMPLETED,
            event_type="campaign_created",
            detail=quote.message,
        )
        return quote

    def create_run(
        self,
        *,
        actor: Actor,
        workflow: Workflow,
        request: str,
        listing_id: str | None = None,
    ) -> AgentRun:
        if workflow is not Workflow.LISTING_REJECTION:
            raise RunError("only listing_rejection is available in the current vertical slice")
        if not request.strip():
            raise RunError("the operator request cannot be empty")

        run = AgentRun(
            tenant_id=actor.tenant_id,
            actor=actor,
            workflow=workflow,
            request=request,
            listing_id=listing_id,
        )
        self._record(run, RunStatus.RECEIVED, "Request accepted and tenant scope bound.")
        if listing_id is None:
            rejected_listings = self._store.list_rejected_listings(tenant_id=actor.tenant_id)
            if len(rejected_listings) != 1:
                self._record(
                    run,
                    RunStatus.ESCALATED,
                    "Multiple rejected listings match; select an issue before a plan can be created.",
                )
                self._runs[run.run_id] = run
                return self._copy(run)
            target_listing_id = rejected_listings[0].listing_id
        else:
            target_listing_id = listing_id
        listing = self._store.get_listing(tenant_id=actor.tenant_id, listing_id=target_listing_id)
        if listing.status is not ListingStatus.REJECTED:
            raise RunError("the listing-rejection workflow requires a rejected listing")

        run.listing_id = target_listing_id
        citations = retrieve_listing_policy(listing, trace_store=self._trace_store)
        self._record(run, RunStatus.CONTEXT_READY, "Retrieved versioned Singapore policy evidence.")
        plan = self._planning_graph.run(
            actor=actor, listing=listing, citations=citations, thread_id=run.run_id
        )
        run.plan = plan
        self._record(
            run, RunStatus.PLANNED, "Created a typed repair plan without calling commerce tools."
        )
        self._record(
            run,
            RunStatus.PLAN_VERIFIED,
            "Verified evidence, tool scope, approval class, and invariants.",
        )
        self._record(run, RunStatus.AWAITING_APPROVAL, "Listing patch is ready for owner approval.")
        self._runs[run.run_id] = run
        return self._copy(run)

    def get_run(self, *, actor: Actor, run_id: str) -> AgentRun:
        run = self._load_run(run_id=run_id)
        if run is None:
            raise NotFoundError(f"run {run_id} was not found")
        if run.tenant_id != actor.tenant_id:
            raise TenantAccessError("run belongs to another tenant")
        return self._copy(run)

    def approve_run(self, *, actor: Actor, run_id: str, plan_hash: str) -> AgentRun:
        run = self._run_for_actor(actor=actor, run_id=run_id)
        if actor.role is not Role.OWNER:
            raise AuthorizationError("only a shop owner can approve a material listing write")
        if (
            run.status is not RunStatus.AWAITING_APPROVAL
            or run.plan is None
            or run.listing_id is None
        ):
            raise InvalidTransitionError("this run is not waiting for approval")
        if run.plan.plan_hash != plan_hash:
            raise ApprovalMismatchError("approval must be bound to the exact verified plan hash")
        lock_token = self._failure_registry.acquire(run_id=run_id)
        if lock_token is None:
            raise InvalidTransitionError("this run is already executing")
        try:
            run.approval = Approval(
                plan_hash=plan_hash,
                tenant_id=actor.tenant_id,
                actor_id=actor.user_id,
                action_scope=f"listing:{run.listing_id}:update",
            )
            self._record(
                run, RunStatus.EXECUTING, "Owner approved the exact listing patch.", audit_actor=actor
            )
            self._execute_listing_update(run)
            return self._copy(run)
        finally:
            self._failure_registry.release(run_id=run_id, token=lock_token)

    def inject_failure(self, *, actor: Actor, run_id: str, failure: str) -> AgentRun:
        run = self._run_for_actor(actor=actor, run_id=run_id)
        if failure != "timeout_after_write":
            raise RunError("only timeout_after_write is supported in the first slice")
        if run.status is not RunStatus.AWAITING_APPROVAL:
            raise InvalidTransitionError("failure injection must happen before approval")
        self._failure_registry.arm(run_id=run_id, failure=failure)
        self._record(run, run.status, "Failure injection armed: timeout after the write response.")
        return self._copy(run)

    def cancel_run(self, *, actor: Actor, run_id: str) -> AgentRun:
        run = self._run_for_actor(actor=actor, run_id=run_id)
        if run.status not in {
            RunStatus.RECEIVED,
            RunStatus.CONTEXT_READY,
            RunStatus.PLANNED,
            RunStatus.PLAN_VERIFIED,
            RunStatus.AWAITING_APPROVAL,
        }:
            raise InvalidTransitionError("a run can only be cancelled before execution")
        self._record(
            run, RunStatus.CANCELLED, "Operator cancelled the run before a protected write."
        )
        return self._copy(run)

    def _execute_listing_update(self, run: AgentRun) -> None:
        assert run.plan is not None
        assert run.plan.listing_patch is not None
        assert run.listing_id is not None
        assert run.approval is not None

        if run.approval.expires_at <= datetime.now(UTC):
            self._record(
                run, RunStatus.FAILED_SAFE, "Approval expired before the write could begin."
            )
            return

        current = self._store.get_listing(tenant_id=run.tenant_id, listing_id=run.listing_id)
        try:
            assert_listing_patch_is_safe(
                current=current,
                patch=run.plan.listing_patch,
                citations=run.plan.citations,
                has_approval=True,
            )
        except InvariantFailure as exc:
            self._record(
                run, RunStatus.FAILED_SAFE, f"Pre-write invariant rejected the plan: {exc.code}"
            )
            return

        if self._trace_store is not None:
            with self._trace_store.span(
                "tool.update_listing", tenant=run.tenant_id, workflow=run.workflow.value
            ):
                receipt = self._store.update_listing(
                    tenant_id=run.tenant_id,
                    listing_id=run.listing_id,
                    patch=run.plan.listing_patch,
                    expected_version=current.version,
                    idempotency_key=run.run_id,
                )
        else:
            receipt = self._store.update_listing(
                tenant_id=run.tenant_id,
                listing_id=run.listing_id,
                patch=run.plan.listing_patch,
                expected_version=current.version,
                idempotency_key=run.run_id,
            )
        if self._failure_registry.consume(run_id=run.run_id) == "timeout_after_write":
            self._record(
                run,
                RunStatus.RECOVERING,
                "Write response timed out; reconciling with the idempotency key.",
            )
            receipt = self._store.update_listing(
                tenant_id=run.tenant_id,
                listing_id=run.listing_id,
                patch=run.plan.listing_patch,
                expected_version=current.version,
                idempotency_key=run.run_id,
            )

        self._record(
            run, RunStatus.VERIFYING, "Checking persisted listing postconditions and receipt."
        )
        updated = self._store.get_listing(tenant_id=run.tenant_id, listing_id=run.listing_id)
        try:
            assert_listing_postconditions(updated)
        except InvariantFailure as exc:
            self._record(run, RunStatus.ESCALATED, f"Post-write invariant failed: {exc.code}")
            return

        run.receipt = receipt
        run.completed_at = utc_now()
        self._record(
            run, RunStatus.COMPLETED, "Listing repaired, verified, and recorded in the audit trail."
        )

    def _run_for_actor(self, *, actor: Actor, run_id: str) -> AgentRun:
        run = self._load_run(run_id=run_id)
        if run is None:
            raise NotFoundError(f"run {run_id} was not found")
        if run.tenant_id != actor.tenant_id:
            raise TenantAccessError("run belongs to another tenant")
        return run

    def _record(
        self,
        run: AgentRun,
        status: RunStatus,
        message: str,
        audit_actor: Actor | None = None,
    ) -> None:
        run.status = status
        event = RunEvent(sequence=len(run.events) + 1, status=status, message=message)
        run.events.append(event)
        actor = audit_actor or run.actor
        audit_event = AuditEvent(
            run_id=run.run_id,
            tenant_id=run.tenant_id,
            actor_id=actor.user_id,
            status=status,
            event_type="state_transition",
            detail=message,
        )
        run.audit_events.append(audit_event)
        if self._run_store is not None:
            self._run_store.save(run)
        if self._audit_store is not None:
            self._audit_store.record(audit_event)

    def list_audit_events(self, *, actor: Actor, limit: int) -> list[AuditEvent]:
        if self._audit_store is None:
            return []
        return self._audit_store.list_for_tenant(tenant_id=actor.tenant_id, limit=limit)

    def _record_external(
        self,
        *,
        actor: Actor,
        run_id: str,
        status: RunStatus,
        event_type: str,
        detail: str,
    ) -> None:
        if self._audit_store is not None:
            self._audit_store.record(
                AuditEvent(
                    run_id=run_id,
                    tenant_id=actor.tenant_id,
                    actor_id=actor.user_id,
                    status=status,
                    event_type=event_type,
                    detail=detail,
                )
            )

    def _load_run(self, *, run_id: str) -> AgentRun | None:
        run = self._runs.get(run_id)
        if run is None and self._run_store is not None:
            run = self._run_store.get(run_id=run_id)
            if run is not None:
                self._runs[run_id] = run
        return run

    @staticmethod
    def _copy(run: AgentRun) -> AgentRun:
        return run.model_copy(deep=True)
