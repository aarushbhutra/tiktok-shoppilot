from __future__ import annotations

import pytest
from packages.domain.invariants import InvariantFailure, assert_listing_patch_is_safe
from packages.domain.models import Listing, ListingPatch, ListingStatus
from packages.retrieval.policy import retrieve_listing_policy


def rejected_listing() -> Listing:
    return Listing(
        listing_id="listing_1",
        tenant_id="shop_lion",
        title="Cleanser",
        description="Old rejected content",
        category="Beauty",
        status=ListingStatus.REJECTED,
        version=1,
    )


def test_invariant_rejects_unsupported_claim() -> None:
    listing = rejected_listing()
    with pytest.raises(InvariantFailure, match="unsupported_listing_claim"):
        assert_listing_patch_is_safe(
            current=listing,
            patch=ListingPatch(description="Clinically proven to cure acne overnight."),
            citations=retrieve_listing_policy(listing),
            has_approval=True,
        )


def test_category_change_needs_approval() -> None:
    listing = rejected_listing()
    with pytest.raises(InvariantFailure, match="category_change_requires_approval"):
        assert_listing_patch_is_safe(
            current=listing,
            patch=ListingPatch(category="Health"),
            citations=retrieve_listing_policy(listing),
            has_approval=False,
        )
