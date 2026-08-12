from __future__ import annotations

from fastapi.testclient import TestClient
from packages.domain.models import AuditEvent, Role, RunStatus
from packages.persistence.audit import AuditStore
from services.api.tests.conftest import auth_headers


def test_sqlmodel_audit_store_is_append_only_and_tenant_scoped() -> None:
    store = AuditStore("sqlite://")
    event = AuditEvent(
        run_id="run_test",
        tenant_id="shop_lion",
        actor_id="operator",
        status=RunStatus.COMPLETED,
        event_type="test_event",
        detail="Synthetic persistence proof.",
    )
    store.record(event)
    store.record(event)

    assert [record.event_id for record in store.list_for_tenant(tenant_id="shop_lion")] == [
        event.event_id
    ]
    assert store.list_for_tenant(tenant_id="another_shop") == []


def test_audit_api_returns_only_current_tenant_events(client: TestClient, token_for) -> None:
    operator_token = token_for(Role.OPERATOR)
    headers = auth_headers(operator_token)
    run = client.post(
        "/v1/runs",
        headers=headers,
        json={
            "workflow": "listing_rejection",
            "request": "Prepare a safe synthetic repair.",
            "listing_id": "listing_gel_cleanser",
        },
    )
    assert run.status_code == 201

    audit = client.get("/v1/audit", headers=headers)
    assert audit.status_code == 200
    assert any(event["run_id"] == run.json()["run_id"] for event in audit.json())

    other_headers = auth_headers(token_for(Role.OPERATOR, tenant_id="another_shop"))
    other_audit = client.get("/v1/audit", headers=other_headers)
    assert other_audit.status_code == 200
    assert all(event["tenant_id"] == "another_shop" for event in other_audit.json())
