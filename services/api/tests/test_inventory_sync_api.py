from __future__ import annotations

from fastapi.testclient import TestClient
from packages.domain.models import Role
from services.api.tests.conftest import auth_headers


def test_inventory_event_is_idempotent_and_stale_events_cannot_overwrite_newer_stock(
    client: TestClient, token_for
) -> None:
    token = token_for(Role.OPERATOR)
    headers = auth_headers(token)
    event = {
        "event_id": "inventory-event-0001",
        "sku": "sku_gel_cleanser",
        "source_sequence": 41,
        "available_quantity": 18,
    }

    applied = client.post("/v1/inventory/events", headers=headers, json=event)
    assert applied.status_code == 201
    assert applied.json()["disposition"] == "applied"
    assert applied.json()["agent_plan"]["workflow"] == "inventory_sync"
    assert applied.json()["agent_plan"]["citations"][0]["document_id"] == "sg-inventory-operations"
    assert applied.json()["snapshot"]["available_quantity"] == 18

    duplicate = client.post("/v1/inventory/events", headers=headers, json=event)
    assert duplicate.status_code == 201
    assert duplicate.json()["disposition"] == "duplicate"
    assert duplicate.json()["snapshot"]["available_quantity"] == 18

    stale = client.post(
        "/v1/inventory/events",
        headers=headers,
        json={
            "event_id": "inventory-event-0002",
            "sku": "sku_gel_cleanser",
            "source_sequence": 40,
            "available_quantity": 0,
        },
    )
    assert stale.status_code == 201
    assert stale.json()["disposition"] == "stale"
    assert stale.json()["snapshot"]["available_quantity"] == 18
