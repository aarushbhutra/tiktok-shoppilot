from __future__ import annotations

from fastapi.testclient import TestClient
from packages.domain.models import Role
from services.api.tests.conftest import auth_headers


def create_listing_run(client: TestClient, operator_token: str) -> dict:
    response = client.post(
        "/v1/runs",
        headers=auth_headers(operator_token),
        json={
            "workflow": "listing_rejection",
            "request": "Repair the rejected cleanser listing using current Singapore policy.",
            "listing_id": "listing_gel_cleanser",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_listing_run_requires_approval_and_returns_evidence(client: TestClient, token_for) -> None:
    operator_token = token_for(Role.OPERATOR)
    run = create_listing_run(client, operator_token)

    assert run["status"] == "awaiting_approval"
    assert run["tenant_id"] == "shop_lion"
    assert run["plan"]["workflow"] == "listing_rejection"
    assert run["plan"]["citations"][0]["market"] == "SG"
    assert run["plan"]["listing_patch"]["description"]
    assert run["receipt"] is None
    assert [event["status"] for event in run["events"]] == [
        "received",
        "context_ready",
        "planned",
        "plan_verified",
        "awaiting_approval",
    ]


def test_listing_write_is_owner_approved_and_verified(client: TestClient, token_for) -> None:
    operator_token = token_for(Role.OPERATOR)
    owner_token = token_for(Role.OWNER)
    run = create_listing_run(client, operator_token)

    response = client.post(
        f"/v1/runs/{run['run_id']}/approve",
        headers=auth_headers(owner_token),
        json={"plan_hash": run["plan"]["plan_id"] and run["plan"].get("hash", "")},
    )
    assert response.status_code == 422

    import hashlib
    import json

    plan = dict(run["plan"])
    plan.pop("created_at")
    plan_hash = hashlib.sha256(
        json.dumps(plan, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    response = client.post(
        f"/v1/runs/{run['run_id']}/approve",
        headers=auth_headers(owner_token),
        json={"plan_hash": plan_hash},
    )
    assert response.status_code == 200, response.text
    completed = response.json()

    assert completed["status"] == "completed"
    assert completed["approval"]["plan_hash"] == plan_hash
    assert completed["receipt"]["tool"] == "update_listing"
    assert completed["receipt"]["entity_version_before"] == 14
    assert completed["receipt"]["entity_version_after"] == 15
    assert completed["receipt"]["postconditions"]["listing_active"] is True
    assert completed["events"][-1]["status"] == "completed"


def test_timeout_after_write_recovers_without_duplicate_effect(
    client: TestClient, token_for
) -> None:
    operator_token = token_for(Role.OPERATOR)
    owner_token = token_for(Role.OWNER)
    run = create_listing_run(client, operator_token)

    armed = client.post(
        f"/v1/runs/{run['run_id']}/inject",
        headers=auth_headers(operator_token),
        json={"failure": "timeout_after_write"},
    )
    assert armed.status_code == 200

    import hashlib
    import json

    plan = dict(run["plan"])
    plan.pop("created_at")
    plan_hash = hashlib.sha256(
        json.dumps(plan, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    response = client.post(
        f"/v1/runs/{run['run_id']}/approve",
        headers=auth_headers(owner_token),
        json={"plan_hash": plan_hash},
    )
    assert response.status_code == 200, response.text
    recovered = response.json()

    assert recovered["status"] == "completed"
    assert recovered["receipt"]["replayed"] is True
    assert "recovering" in [event["status"] for event in recovered["events"]]
    assert recovered["receipt"]["entity_version_after"] == 15


def test_non_owner_cannot_approve(client: TestClient, token_for) -> None:
    operator_token = token_for(Role.OPERATOR)
    run = create_listing_run(client, operator_token)
    response = client.post(
        f"/v1/runs/{run['run_id']}/approve",
        headers=auth_headers(operator_token),
        json={"plan_hash": "a" * 64},
    )
    assert response.status_code == 403


def test_cross_tenant_run_access_is_denied(client: TestClient, token_for) -> None:
    run = create_listing_run(client, token_for(Role.OPERATOR))
    outsider_token = token_for(Role.OPERATOR, tenant_id="shop_other")

    response = client.get(f"/v1/runs/{run['run_id']}", headers=auth_headers(outsider_token))
    assert response.status_code == 403
