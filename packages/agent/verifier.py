"""Deterministic verification of typed plans before any write is possible."""

from __future__ import annotations

from dataclasses import dataclass

from packages.domain.invariants import assert_listing_patch_is_safe
from packages.domain.models import Actor, AgentPlan, Listing, Workflow


@dataclass(frozen=True)
class PlanVerificationError(Exception):
    code: str
    detail: str

    def __str__(self) -> str:
        return f"{self.code}: {self.detail}"


class PlanVerifier:
    _listing_tools = {"get_listing_context", "update_listing", "verify_listing"}

    def verify(self, *, plan: AgentPlan, actor: Actor, listing: Listing) -> None:
        if plan.workflow is not Workflow.LISTING_REJECTION:
            raise PlanVerificationError(
                "unsupported_workflow", "only listing plans are supported in this slice"
            )
        if plan.tenant_id != actor.tenant_id or listing.tenant_id != actor.tenant_id:
            raise PlanVerificationError(
                "tenant_scope_mismatch", "plan, actor, and listing must share a tenant"
            )
        if not plan.citations:
            raise PlanVerificationError(
                "missing_evidence", "a material plan needs at least one policy citation"
            )
        if plan.listing_patch is None:
            raise PlanVerificationError(
                "missing_listing_patch", "a listing plan requires a typed patch"
            )
        if {step.tool for step in plan.steps} - self._listing_tools:
            raise PlanVerificationError(
                "invalid_tool", "the plan names a tool outside the listing capability set"
            )
        if not any(step.tool == "update_listing" and step.requires_approval for step in plan.steps):
            raise PlanVerificationError(
                "missing_approval_checkpoint", "listing writes must have an approval step"
            )

        try:
            assert_listing_patch_is_safe(
                current=listing,
                patch=plan.listing_patch,
                citations=plan.citations,
                has_approval=True,
            )
        except Exception as exc:
            raise PlanVerificationError("invariant_reference_invalid", str(exc)) from exc
