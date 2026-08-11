"""Small, versioned Singapore policy corpus used by the first vertical slice."""

from __future__ import annotations

from datetime import UTC, datetime

from packages.domain.models import Listing, PolicyCitation

LISTING_POLICY_VERSION = "2026-08-11"


def retrieve_listing_policy(listing: Listing) -> list[PolicyCitation]:
    """Return source-backed evidence for the listing-rejection workflow.

    This deterministic fixture is intentionally narrow. Its metadata mirrors the
    production retrieval contract so BM25/vector retrieval can replace it later.
    """

    return [
        PolicyCitation(
            document_id="sg-listing-content-policy",
            version=LISTING_POLICY_VERSION,
            market="SG",
            passage_id="cosmetics-health-claims",
            excerpt=(
                "Cosmetic listings must not claim to cure, treat, or guarantee an outcome for a "
                "medical condition. Use factual product-use descriptions and retain evidence for "
                "material content changes."
            ),
            effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        )
    ]
