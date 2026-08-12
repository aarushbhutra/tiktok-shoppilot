from fastapi.testclient import TestClient
from services.api.app.main import app


def test_listing_run_emits_correlated_redacted_local_spans() -> None:
    with TestClient(app) as client:
        token = client.post(
            "/v1/dev/tokens",
            json={"user_id": "operator_lee", "tenant_id": "shop_lion", "role": "operator"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        response = client.post(
            "/v1/runs",
            headers=headers,
            json={
                "workflow": "listing_rejection",
                "request": "Repair the rejected cleanser listing using policy evidence.",
                "listing_id": "listing_gel_cleanser",
            },
        )
        assert response.status_code == 201
        traces = client.get("/v1/traces", headers=headers).json()

    names = {trace["name"] for trace in traces}
    assert {"http.request", "retrieval.policy_search", "agent.plan", "agent.verify"} <= names
    assert all("description" not in trace["attributes"] for trace in traces)
