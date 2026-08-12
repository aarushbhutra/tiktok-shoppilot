from packages.agent.graph import ListingPlanningGraph
from packages.agent.planner import ListingPlanner
from packages.agent.verifier import PlanVerificationError, PlanVerifier
from packages.domain.models import Actor, Listing, ListingStatus, Role
from packages.retrieval.policy import retrieve_listing_policy


def _listing() -> Listing:
    return Listing(
        listing_id="listing_test",
        tenant_id="shop_lion",
        title="Acne Cure Gel Cleanser",
        description="Clinically proven to cure acne overnight.",
        category="Beauty & Personal Care",
        status=ListingStatus.REJECTED,
        rejection_reason="Unsupported medical claim.",
        version=1,
    )


def test_typed_planning_graph_returns_verified_plan_without_commerce_store() -> None:
    listing = _listing()
    graph = ListingPlanningGraph(planner=ListingPlanner(), verifier=PlanVerifier())

    plan = graph.run(
        actor=Actor(user_id="operator_lee", tenant_id="shop_lion", role=Role.OPERATOR),
        listing=listing,
        citations=retrieve_listing_policy(listing),
        thread_id="graph-test-safe",
    )

    assert plan.tenant_id == listing.tenant_id
    assert plan.listing_patch is not None
    assert any(step.requires_approval for step in plan.steps)
    assert graph.checkpoint_count(thread_id="graph-test-safe") >= 3


def test_typed_planning_graph_stops_before_a_plan_with_wrong_tenant_can_escape() -> None:
    listing = _listing()
    graph = ListingPlanningGraph(planner=ListingPlanner(), verifier=PlanVerifier())

    try:
        graph.run(
            actor=Actor(user_id="operator_lee", tenant_id="shop_other", role=Role.OPERATOR),
            listing=listing,
            citations=retrieve_listing_policy(listing),
            thread_id="graph-test-cross-tenant",
        )
    except PlanVerificationError as error:
        assert error.code == "tenant_scope_mismatch"
    else:
        raise AssertionError("a cross-tenant plan must not leave the graph")
