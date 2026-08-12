from __future__ import annotations

from packages.agent.engine import RunService
from packages.domain.models import Actor, Role, Workflow
from packages.persistence.commerce import SqlCommerceStore


def test_sql_commerce_store_supports_all_protected_workflows() -> None:
    service = RunService(store=SqlCommerceStore("sqlite://"))
    operator = Actor(user_id="operator", tenant_id="shop_lion", role=Role.OPERATOR)
    owner = Actor(user_id="owner", tenant_id="shop_lion", role=Role.OWNER)

    run = service.create_run(
        actor=operator,
        workflow=Workflow.LISTING_REJECTION,
        request="Repair the synthetic listing.",
        listing_id="listing_gel_cleanser",
    )
    assert run.plan is not None
    assert service.approve_run(actor=owner, run_id=run.run_id, plan_hash=run.plan.plan_hash).receipt

    inventory = service.apply_inventory_event(
        actor=operator,
        event_id="sql-inventory-0001",
        sku="sku_gel_cleanser",
        source_sequence=41,
        available_quantity=18,
    )
    assert inventory.snapshot.available_quantity == 18

    refund = service.quote_refund(
        actor=operator,
        order_id="order_cleanser_001",
        line_item_id="line_cleanser_001",
        amount_cents=2400,
        reason="Synthetic damaged-item scenario.",
    )
    assert refund.plan is not None
    assert service.approve_refund(
        actor=owner, plan_id=refund.plan.plan_id, plan_hash=refund.plan.plan_hash
    ).receipt

    promotion = service.quote_promotion(
        actor=operator,
        sku="sku_gel_cleanser",
        discount_basis_points=1500,
        budget_cents=12000,
        starts_at="2026-08-15T01:00:00+00:00",
        ends_at="2026-08-20T01:00:00+00:00",
        reason="Synthetic campaign.",
    )
    assert promotion.plan is not None
    assert service.approve_promotion(
        actor=owner, plan_id=promotion.plan.plan_id, plan_hash=promotion.plan.plan_hash
    ).receipt
