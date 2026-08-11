"""Planner only creates typed plans; it has no access to commerce tools."""

from __future__ import annotations

from packages.domain.models import (
    AgentPlan,
    Listing,
    ListingPatch,
    PlanStep,
    PolicyCitation,
    RiskLevel,
    Workflow,
)


class ListingPlanner:
    def plan(self, *, listing: Listing, citations: list[PolicyCitation]) -> AgentPlan:
        safe_description = (
            "Gentle daily facial cleanser formulated to remove makeup and surface oil. "
            "Use as directed and discontinue use if irritation occurs."
        )
        return AgentPlan(
            workflow=Workflow.LISTING_REJECTION,
            tenant_id=listing.tenant_id,
            risk=RiskLevel.MEDIUM,
            diagnosis=(
                "The listing was rejected because its current description makes a medical cure claim. "
                "The proposed patch removes that unsupported claim and keeps a factual use description."
            ),
            citations=citations,
            listing_patch=ListingPatch(description=safe_description),
            steps=[
                PlanStep(
                    step_id="read_listing_policy",
                    purpose="Confirm the rejection against the current Singapore listing policy.",
                    tool="get_listing_context",
                ),
                PlanStep(
                    step_id="update_listing",
                    purpose="Apply the reviewed listing patch after approval.",
                    tool="update_listing",
                    requires_approval=True,
                    postconditions=["listing_active", "no_unsupported_claims"],
                ),
                PlanStep(
                    step_id="verify_listing",
                    purpose="Verify the persisted listing and audit receipt.",
                    tool="verify_listing",
                    postconditions=["listing_active", "receipt_recorded"],
                ),
            ],
            risks=["The write changes a customer-facing listing and requires approval."],
            postconditions=["listing_active", "no_unsupported_claims", "receipt_recorded"],
        )
