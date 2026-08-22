from __future__ import annotations

from fastapi.testclient import TestClient
from packages.domain.models import Role
from services.api.tests.conftest import auth_headers


def test_promotion_requires_owner_approval_and_blocks_overlapping_campaigns(
    client: TestClient, token_for
) -> None:
    operator_headers = auth_headers(token_for(Role.OPERATOR))
    owner_headers = auth_headers(token_for(Role.OWNER))
    payload = {
        "sku": "sku_gel_cleanser",
        "discount_basis_points": 1500,
        "budget_cents": 12000,
        "starts_at": "2026-08-15T09:00:00+08:00",
        "ends_at": "2026-08-20T09:00:00+08:00",
        "reason": "Synthetic Singapore launch promotion.",
    }
    quote = client.post("/v1/promotions/quotes", headers=operator_headers, json=payload)
    assert quote.status_code == 201
    plan = quote.json()["plan"]
    assert quote.json()["agent_plan"]["workflow"] == "promotion_setup"
    assert quote.json()["agent_plan"]["citations"][0]["document_id"] == "sg-promotion-operations"

    owner = client.post(
        f"/v1/promotions/{plan['plan_id']}/approve",
        headers=owner_headers,
        json={"plan_hash": plan["plan_hash"]},
    )
    assert owner.status_code == 200
    assert owner.json()["receipt"]["postconditions"] == {
        "campaign_scheduled": True,
        "caps_enforced": True,
    }

    overlap = client.post("/v1/promotions/quotes", headers=operator_headers, json=payload)
    overlap_plan = overlap.json()["plan"]
    overlap_approval = client.post(
        f"/v1/promotions/{overlap_plan['plan_id']}/approve",
        headers=owner_headers,
        json={"plan_hash": overlap_plan["plan_hash"]},
    )
    assert overlap_approval.status_code == 409


def test_promotion_rejects_timezone_less_schedule(client: TestClient, token_for) -> None:
    response = client.post(
        "/v1/promotions/quotes",
        headers=auth_headers(token_for(Role.OPERATOR)),
        json={
            "sku": "sku_gel_cleanser",
            "discount_basis_points": 1000,
            "budget_cents": 1000,
            "starts_at": "2026-08-15T09:00:00",
            "ends_at": "2026-08-20T09:00:00",
            "reason": "Synthetic promotion.",
        },
    )
    assert response.status_code == 201
    assert response.json()["disposition"] == "denied"
