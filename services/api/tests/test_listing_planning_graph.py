from packages.agent.graph import ListingPlanningGraph
from packages.agent.planner import ListingPlanner
from packages.agent.verifier import PlanVerificationError, PlanVerifier
from packages.domain.models import (
    Actor,
    InventorySnapshot,
    InventorySyncEvent,
    Listing,
    ListingStatus,
    Order,
    PromotionPlan,
    RefundPlan,
    Role,
)
from packages.retrieval.policy import (
    retrieve_inventory_policy,
    retrieve_listing_policy,
    retrieve_promotion_policy,
    retrieve_refund_policy,
)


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


def test_typed_planning_graph_covers_inventory_refund_and_promotion_without_tools() -> None:
    actor = Actor(user_id="operator_lee", tenant_id="shop_lion", role=Role.OPERATOR)
    graph = ListingPlanningGraph(planner=ListingPlanner(), verifier=PlanVerifier())
    snapshot = InventorySnapshot(
        sku="sku_gel_cleanser",
        tenant_id="shop_lion",
        available_quantity=24,
        version=5,
        last_source_sequence=40,
    )
    event = InventorySyncEvent(
        event_id="inventory-graph-0001",
        sku=snapshot.sku,
        tenant_id="shop_lion",
        source_sequence=41,
        available_quantity=18,
    )
    inventory = graph.run_inventory(
        actor=actor,
        event=event,
        citations=retrieve_inventory_policy(snapshot=snapshot, event=event),
        thread_id="graph-test-inventory",
    )
    order = Order(
        order_id="order_graph",
        tenant_id="shop_lion",
        captured_amount_cents=4800,
        eligible_line_item_ids={"line_graph"},
        version=1,
    )
    refund_request = RefundPlan(
        tenant_id="shop_lion",
        order_id=order.order_id,
        line_item_id="line_graph",
        amount_cents=2400,
        order_version=order.version,
        reason="Synthetic graph proof.",
    )
    refund = graph.run_refund(
        actor=actor,
        order=order,
        refund=refund_request,
        citations=retrieve_refund_policy(order=order, refund=refund_request),
        thread_id="graph-test-refund",
    )
    promotion_request = PromotionPlan(
        tenant_id="shop_lion",
        sku=snapshot.sku,
        discount_basis_points=1500,
        budget_cents=12000,
        starts_at="2026-08-15T01:00:00+00:00",
        ends_at="2026-08-20T01:00:00+00:00",
        estimated_margin_impact_cents=-1800,
        reason="Synthetic graph proof.",
    )
    promotion = graph.run_promotion(
        actor=actor,
        promotion=promotion_request,
        citations=retrieve_promotion_policy(promotion=promotion_request),
        thread_id="graph-test-promotion",
    )

    assert inventory.inventory_event == event
    assert refund.refund_plan == refund_request
    assert promotion.promotion_plan == promotion_request
    assert graph.checkpoint_count(thread_id="graph-test-promotion") >= 3
