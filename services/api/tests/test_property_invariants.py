import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from packages.agent.engine import RunService
from packages.domain.invariants import InvariantFailure, assert_refund_is_safe
from packages.domain.models import Actor, Order, Role


@settings(max_examples=40)
@given(amount_cents=st.integers(min_value=0, max_value=10_000))
def test_refund_never_exceeds_remaining_capture(amount_cents: int) -> None:
    order = Order(
        order_id="order_test",
        tenant_id="shop_lion",
        captured_amount_cents=4_800,
        refunded_amount_cents=1_200,
        eligible_line_item_ids={"line_test"},
        version=1,
    )
    if amount_cents <= 3_600:
        assert_refund_is_safe(order=order, line_item_id="line_test", amount_cents=amount_cents)
    else:
        with pytest.raises(InvariantFailure, match="refund_exceeds_capture"):
            assert_refund_is_safe(order=order, line_item_id="line_test", amount_cents=amount_cents)


@settings(max_examples=30)
@given(quantity=st.integers(min_value=0, max_value=100_000))
def test_duplicate_inventory_event_never_applies_a_second_write(quantity: int) -> None:
    service = RunService()
    actor = Actor(user_id="operator_test", tenant_id="shop_lion", role=Role.OPERATOR)
    event_id = f"event-{quantity}-unique"

    first = service.apply_inventory_event(
        actor=actor,
        event_id=event_id,
        sku="sku_gel_cleanser",
        source_sequence=41,
        available_quantity=quantity,
    )
    replay = service.apply_inventory_event(
        actor=actor,
        event_id=event_id,
        sku="sku_gel_cleanser",
        source_sequence=41,
        available_quantity=quantity,
    )

    assert first.snapshot.available_quantity == quantity
    assert replay.disposition.value == "duplicate"
    assert replay.snapshot.version == first.snapshot.version
