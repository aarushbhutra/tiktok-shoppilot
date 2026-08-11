"""Deterministic, non-LLM safety checks for merchant operations."""

from __future__ import annotations

from dataclasses import dataclass

from packages.domain.models import (
    InventorySnapshot,
    Listing,
    ListingPatch,
    ListingStatus,
    PolicyCitation,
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
