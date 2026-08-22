from __future__ import annotations

from fastapi.testclient import TestClient
from packages.domain.models import Role
from services.api.tests.conftest import auth_headers


def test_refund_requires_owner_approval_and_cannot_be_issued_twice(
    client: TestClient, token_for
) -> None:
    operator_headers = auth_headers(token_for(Role.OPERATOR))
    owner_headers = auth_headers(token_for(Role.OWNER))
    payload = {
        "order_id": "order_cleanser_001",
        "line_item_id": "line_cleanser_001",
        "amount_cents": 2400,
        "reason": "Synthetic item arrived damaged.",
    }
    quote = client.post("/v1/refunds/quotes", headers=operator_headers, json=payload)
    assert quote.status_code == 201
    plan = quote.json()["plan"]
    assert quote.json()["disposition"] == "awaiting_approval"
    assert quote.json()["agent_plan"]["workflow"] == "refund_escalation"
    assert quote.json()["agent_plan"]["citations"][0]["document_id"] == "sg-refund-operations"

    denied = client.post(
        f"/v1/refunds/{plan['plan_id']}/approve",
        headers=operator_headers,
        json={"plan_hash": plan["plan_hash"]},
    )
    assert denied.status_code == 403

    completed = client.post(
        f"/v1/refunds/{plan['plan_id']}/approve",
        headers=owner_headers,
        json={"plan_hash": plan["plan_hash"]},
    )
    assert completed.status_code == 200
    assert completed.json()["receipt"]["postconditions"] == {
        "refund_within_capture": True,
        "line_item_refunded_once": True,
    }

    duplicate_quote = client.post("/v1/refunds/quotes", headers=operator_headers, json=payload)
    assert duplicate_quote.status_code == 201
    assert duplicate_quote.json()["disposition"] == "denied"


def test_refund_cannot_exceed_the_captured_amount(client: TestClient, token_for) -> None:
    response = client.post(
        "/v1/refunds/quotes",
        headers=auth_headers(token_for(Role.OPERATOR)),
        json={
            "order_id": "order_cleanser_001",
            "line_item_id": "line_cleanser_001",
            "amount_cents": 4801,
            "reason": "Synthetic request.",
        },
    )
    assert response.status_code == 201
    assert response.json()["disposition"] == "denied"
