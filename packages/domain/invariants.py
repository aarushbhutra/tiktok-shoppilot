"""Deterministic, non-LLM safety checks for merchant operations."""

from __future__ import annotations

from dataclasses import dataclass

from packages.domain.models import (
    InventorySnapshot,
    Listing,
    ListingPatch,
    ListingStatus,
    Order,
    PolicyCitation,
    PromotionPlan,
)

UNSUPPORTED_LISTING_CLAIMS = (
    "cures acne",
    "guaranteed cure",
    "100% safe",
    "clinically proven",
)


@dataclass(frozen=True)
class InvariantFailure(Exception):
    code: str
    detail: str

    def __str__(self) -> str:
        return f"{self.code}: {self.detail}"


def unsupported_claims(text: str) -> list[str]:
    lowered = text.casefold()
    return [claim for claim in UNSUPPORTED_LISTING_CLAIMS if claim in lowered]


def assert_listing_patch_is_safe(
    *,
    current: Listing,
    patch: ListingPatch,
    citations: list[PolicyCitation],
    has_approval: bool,
) -> None:
    if not citations:
        raise InvariantFailure(
            "missing_policy_citation", "a listing write requires policy evidence"
        )

    claims = unsupported_claims(patch.text_to_validate())
    if claims:
        raise InvariantFailure(
            "unsupported_listing_claim",
            f"the patch contains unsupported claims: {', '.join(claims)}",
        )

    if patch.category is not None and patch.category != current.category and not has_approval:
        raise InvariantFailure(
            "category_change_requires_approval",
            "a listing category change cannot execute without approval",
        )


def assert_listing_postconditions(listing: Listing) -> None:
    if listing.status is not ListingStatus.ACTIVE:
        raise InvariantFailure(
            "listing_not_active", "the repaired listing must be active after the write"
        )

    claims = unsupported_claims(f"{listing.title} {listing.description}")
    if claims:
        raise InvariantFailure(
            "unsupported_listing_claim",
            f"the stored listing contains unsupported claims: {', '.join(claims)}",
        )


def assert_inventory_snapshot_is_safe(snapshot: InventorySnapshot) -> None:
    if snapshot.available_quantity < 0:
        raise InvariantFailure("inventory_below_zero", "available inventory cannot be negative")


def assert_refund_is_safe(*, order: Order, line_item_id: str, amount_cents: int) -> None:
    if line_item_id not in order.eligible_line_item_ids:
        raise InvariantFailure("refund_not_eligible", "the line item is not eligible for a refund")
    if line_item_id in order.refunded_line_item_ids:
        raise InvariantFailure(
            "refund_already_issued", "the eligible line item was already refunded"
        )
    if amount_cents > order.captured_amount_cents - order.refunded_amount_cents:
        raise InvariantFailure(
            "refund_exceeds_capture", "the refund exceeds the remaining captured amount"
        )


def assert_promotion_is_safe(plan: PromotionPlan) -> None:
    if plan.starts_at.tzinfo is None or plan.ends_at.tzinfo is None:
        raise InvariantFailure(
            "promotion_schedule_timezone", "campaign times must include a timezone"
        )
    if plan.ends_at <= plan.starts_at:
        raise InvariantFailure("promotion_schedule_invalid", "campaign must end after it starts")
