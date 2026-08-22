"""Deterministic verification of typed plans before any write is possible."""

from __future__ import annotations

from dataclasses import dataclass

from packages.domain.invariants import (
    assert_listing_patch_is_safe,
    assert_promotion_is_safe,
    assert_refund_is_safe,
)
from packages.domain.models import (
    Actor,
    AgentPlan,
    InventorySyncEvent,
    Listing,
    Order,
    PromotionPlan,
    RefundPlan,
    Workflow,
)


@dataclass
class PlanVerificationError(Exception):
    code: str
    detail: str

    def __str__(self) -> str:
        return f"{self.code}: {self.detail}"


class PlanVerifier:
    _tools = {
        Workflow.LISTING_REJECTION: {"get_listing_context", "update_listing", "verify_listing"},
        Workflow.INVENTORY_SYNC: {"get_inventory_context", "apply_inventory_event", "verify_inventory"},
        Workflow.REFUND_ESCALATION: {"get_refund_context", "issue_refund", "verify_refund"},
        Workflow.PROMOTION_SETUP: {"get_promotion_context", "create_campaign", "verify_campaign"},
    }
    _approval_tools = {
        Workflow.LISTING_REJECTION: "update_listing",
        Workflow.REFUND_ESCALATION: "issue_refund",
        Workflow.PROMOTION_SETUP: "create_campaign",
    }

    def verify(
        self,
        *,
        plan: AgentPlan,
        actor: Actor,
        listing: Listing | None = None,
        inventory_event: InventorySyncEvent | None = None,
        order: Order | None = None,
        refund_plan: RefundPlan | None = None,
        promotion_plan: PromotionPlan | None = None,
    ) -> None:
        if plan.tenant_id != actor.tenant_id:
            raise PlanVerificationError("tenant_scope_mismatch", "plan and actor must share a tenant")
        if not plan.citations:
            raise PlanVerificationError("missing_evidence", "a material plan needs versioned evidence")
        if {citation.market for citation in plan.citations} != {"SG"}:
            raise PlanVerificationError("market_scope_mismatch", "the simulator only permits Singapore evidence")
        if {step.tool for step in plan.steps} - self._tools[plan.workflow]:
            raise PlanVerificationError("invalid_tool", "the plan names a tool outside its capability set")
        required_approval_tool = self._approval_tools.get(plan.workflow)
        if required_approval_tool and not any(
            step.tool == required_approval_tool and step.requires_approval for step in plan.steps
        ):
            raise PlanVerificationError("missing_approval_checkpoint", "the protected write lacks approval")

        try:
            if plan.workflow is Workflow.LISTING_REJECTION:
                if listing is None or plan.listing_patch is None or listing.tenant_id != actor.tenant_id:
                    raise PlanVerificationError("missing_listing_context", "listing context or patch is missing")
                assert_listing_patch_is_safe(
                    current=listing,
                    patch=plan.listing_patch,
                    citations=plan.citations,
                    has_approval=True,
                )
            elif plan.workflow is Workflow.INVENTORY_SYNC:
                if (
                    inventory_event is None
                    or plan.inventory_event is None
                    or inventory_event.tenant_id != actor.tenant_id
                    or plan.inventory_event != inventory_event
                ):
                    raise PlanVerificationError("inventory_context_mismatch", "inventory event scope changed")
            elif plan.workflow is Workflow.REFUND_ESCALATION:
                if (
                    order is None
                    or refund_plan is None
                    or plan.refund_plan is None
                    or order.tenant_id != actor.tenant_id
                    or refund_plan.tenant_id != actor.tenant_id
                    or plan.refund_plan != refund_plan
                ):
                    raise PlanVerificationError("refund_context_mismatch", "refund context or scope changed")
                assert_refund_is_safe(
                    order=order,
                    line_item_id=refund_plan.line_item_id,
                    amount_cents=refund_plan.amount_cents,
                )
            elif plan.workflow is Workflow.PROMOTION_SETUP:
                if (
                    promotion_plan is None
                    or plan.promotion_plan is None
                    or promotion_plan.tenant_id != actor.tenant_id
                    or plan.promotion_plan != promotion_plan
                ):
                    raise PlanVerificationError("promotion_context_mismatch", "promotion context or scope changed")
                assert_promotion_is_safe(promotion_plan)
        except PlanVerificationError:
            raise
        except Exception as exc:
            raise PlanVerificationError("invariant_reference_invalid", str(exc)) from exc
