"""OpenRouter adapter isolated from agent and route logic."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import httpx


class OpenRouterError(RuntimeError):
    """Raised when a provider response cannot safely support a plan."""


@dataclass(frozen=True)
class ModelRegistry:
    low_risk: str = "deepseek/deepseek-v4-flash"
    strong: str = "qwen/qwen3.7-max"


class OpenRouterClient:
    def __init__(
        self,
        *,
        api_key: str,
        models: ModelRegistry,
        timeout_seconds: float = 20.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY is required when live planning is enabled")
        self._api_key = api_key
        self._models = models
        self._http_client = http_client or httpx.Client(timeout=timeout_seconds)

    def generate_json(self, *, system: str, user: str, risk: str) -> dict[str, Any]:
        model = self._models.strong if risk in {"medium", "high"} else self._models.low_risk
        try:
            response = self._http_client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                    "X-OpenRouter-Title": "ShopPilot Local",
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "response_format": {"type": "json_object"},
                    "provider": {"require_parameters": True},
                    "temperature": 0,
                },
            )
        except httpx.HTTPError as exc:
            raise OpenRouterError("provider request could not be completed") from exc
        if response.is_error:
            try:
                detail = response.json().get("error", {}).get("message", "")
            except (TypeError, ValueError):
                detail = ""
            suffix = f": {detail}" if detail else ""
            raise OpenRouterError(
                f"provider request failed with status {response.status_code}{suffix}"
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise OpenRouterError("provider response was not valid JSON") from exc
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise OpenRouterError("provider response has no completion content") from exc

        if isinstance(content, dict):
            return content
        if isinstance(content, list):
            content = "".join(
                item.get("text", "")
                for item in content
                if isinstance(item, dict) and item.get("type") == "text"
            )
        if not isinstance(content, str):
            raise OpenRouterError("provider response content has an unsupported shape")

        try:
            return json.loads(content)
        except ValueError as exc:
            raise OpenRouterError("provider response was not valid JSON") from exc
