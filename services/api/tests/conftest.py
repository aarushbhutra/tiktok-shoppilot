from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from packages.domain.models import Role
from services.api.app.main import app


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def token_for(client: TestClient) -> Callable[[Role, str], str]:
    def create(role: Role, tenant_id: str = "shop_lion") -> str:
        response = client.post(
            "/v1/dev/tokens",
            json={"user_id": f"{role.value}_local", "tenant_id": tenant_id, "role": role.value},
        )
        assert response.status_code == 200
        return response.json()["access_token"]

    return create


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
