from __future__ import annotations

from packages.agent.planner import ListingPlanner
from packages.domain.models import Listing, ListingStatus
from packages.observability.tracing import LocalTraceStore
from packages.retrieval.policy import retrieve_listing_policy


class StubModelClient:
    def __init__(self, responses: list[dict[str, str]]) -> None:
        self.responses = responses
        self.risks: list[str] = []

    def generate_json(self, *, system: str, user: str, risk: str) -> dict[str, str]:
        del system, user
        self.risks.append(risk)
        return self.responses.pop(0)


def _listing() -> Listing:
    return Listing(
        listing_id="listing_test",
        tenant_id="shop_lion",
        title="Acne Cure Gel Cleanser",
        description="Clinically proven to cure acne overnight. 100% safe for every skin type.",
        category="Beauty & Personal Care",
        status=ListingStatus.REJECTED,
        rejection_reason="Unsupported medical and safety claims.",
        version=1,
    )


def test_live_planner_uses_both_configured_model_tiers_inside_safe_boundary() -> None:
    listing = _listing()
    model = StubModelClient(
        [
            {
                "diagnosis": "The policy evidence disallows the medical cure and universal safety claims."
            },
            {
                "description": "A gentle daily cleanser that removes surface oil and makeup. Use as directed."
            },
        ]
    )

    traces = LocalTraceStore()
    plan = ListingPlanner(model_client=model, trace_store=traces).plan(
        listing=listing, citations=retrieve_listing_policy(listing)
    )

    assert model.risks == ["low", "medium"]
    assert plan.listing_patch is not None
    assert "cure acne" not in plan.listing_patch.description.casefold()
    assert plan.model_trace == [
        "deepseek/deepseek-v4-flash: diagnosis",
        "qwen/qwen3.7-max: candidate patch",
    ]
    assert [record.attributes["risk"] for record in traces.records() if record.name == "model.generate"] == [
        "medium",
        "low",
    ]


def test_live_planner_rejects_an_unsafe_model_patch_and_uses_deterministic_fallback() -> None:
    listing = _listing()
    model = StubModelClient(
        [
            {
                "diagnosis": "The policy evidence disallows the medical cure and universal safety claims."
            },
            {"description": "Clinically proven to cure acne overnight and 100% safe."},
        ]
    )

    plan = ListingPlanner(model_client=model).plan(
        listing=listing, citations=retrieve_listing_policy(listing)
    )

    assert plan.listing_patch is not None
    assert "cure acne" not in plan.listing_patch.description.casefold()
    assert plan.model_trace == ["model draft rejected; deterministic safe fallback used"]
