from datetime import UTC, datetime

from packages.domain.models import Listing, ListingStatus
from packages.retrieval.policy import HybridPolicyRetriever, PolicyPassage, retrieve_listing_policy


def test_listing_retrieval_returns_health_claim_evidence_before_other_passages() -> None:
    listing = Listing(
        listing_id="listing_test",
        tenant_id="shop_lion",
        title="Acne Cure Gel Cleanser",
        description="Clinically proven to cure acne overnight.",
        category="Beauty & Personal Care",
        status=ListingStatus.REJECTED,
        rejection_reason="Unsupported medical and safety claims.",
        version=1,
    )

    citations = retrieve_listing_policy(listing)

    assert citations[0].passage_id == "cosmetics-health-claims"
    assert {citation.passage_id for citation in citations} >= {
        "cosmetics-health-claims",
        "cosmetics-safety-claims",
    }
    assert all(citation.market == "SG" for citation in citations)


def test_hybrid_retrieval_excludes_other_markets() -> None:
    retriever = HybridPolicyRetriever(
        [
            PolicyPassage(
                document_id="sg",
                version="1",
                market="SG",
                passage_id="sg-health",
                excerpt="Medical cure claims are prohibited.",
                effective_from=datetime(2026, 1, 1, tzinfo=UTC),
            ),
            PolicyPassage(
                document_id="us",
                version="1",
                market="US",
                passage_id="us-health",
                excerpt="Medical cure claims are prohibited.",
                effective_from=datetime(2026, 1, 1, tzinfo=UTC),
            ),
        ]
    )

    citations = retriever.search(query="cure claim", market="SG")

    assert [citation.passage_id for citation in citations] == ["sg-health"]
