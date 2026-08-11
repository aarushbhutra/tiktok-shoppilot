from __future__ import annotations

import json

import httpx
import pytest
from packages.agent.openrouter import ModelRegistry, OpenRouterClient, OpenRouterError


def test_openrouter_adapter_uses_strong_model_for_material_plan() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = dict(request.headers)
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            request=request,
            json={"choices": [{"message": {"content": '{"diagnosis":"grounded"}'}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = OpenRouterClient(
        api_key="test-key",
        models=ModelRegistry(low_risk="cheap-model", strong="strong-model"),
        http_client=client,
    )

    result = adapter.generate_json(system="Return JSON.", user="Repair listing.", risk="medium")

    assert result == {"diagnosis": "grounded"}
    assert captured["payload"] == {
        "model": "strong-model",
        "messages": [
            {"role": "system", "content": "Return JSON."},
            {"role": "user", "content": "Repair listing."},
        ],
        "response_format": {"type": "json_object"},
        "provider": {"require_parameters": True},
        "temperature": 0,
    }


def test_openrouter_adapter_wraps_network_errors_without_exposing_credentials() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network unavailable", request=request)

    adapter = OpenRouterClient(
        api_key="test-key",
        models=ModelRegistry(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(OpenRouterError, match="could not be completed"):
        adapter.generate_json(system="Return JSON.", user="Repair listing.", risk="low")
