"""
Anthropic provider adapter — routes requests through the Anthropic Messages API.
Uses httpx for async HTTP, no vendor SDK dependency.
"""
import time
import os
import httpx
from typing import Optional

ANTHROPIC_API_BASE = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2026-10-21"
DEFAULT_MODEL = None  # Resolved from the live provider catalog.
REQUEST_TIMEOUT = 60.0


class AnthropicProvider:
    """Wraps Anthropic Messages API."""

    name = "anthropic"
    network_required = True

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY is not configured")

    async def list_models(self) -> list[dict]:
        """Discover active Claude models; Anthropic orders newer releases first."""
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "Content-Type": "application/json",
        }
        models = []
        after_id = None
        for _page in range(20):
            params = {"limit": 1000, "lifecycle": "active"}
            if after_id:
                params["after_id"] = after_id
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                response = await client.get(
                    f"{ANTHROPIC_API_BASE}/models",
                    headers=headers,
                    params=params,
                )
                response.raise_for_status()
                payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
                raise RuntimeError("Anthropic model catalog response is malformed")
            for item in payload["data"]:
                if not isinstance(item, dict):
                    continue
                model_id = item.get("id")
                if not isinstance(model_id, str) or not model_id:
                    continue
                if item.get("lifecycle", "active") != "active":
                    continue
                models.append({
                    "id": model_id,
                    "display_name": item.get("display_name", model_id),
                    "created_at": item.get("created_at"),
                    "status": "available",
                    "capabilities": [
                        key for key, value in (item.get("capabilities") or {}).items()
                        if isinstance(value, dict) and value.get("supported") is True
                    ],
                })
            if payload.get("has_more") is not True:
                break
            after_id = payload.get("last_id")
            if not isinstance(after_id, str) or not after_id:
                raise RuntimeError("Anthropic pagination metadata is incomplete")
        if not models:
            raise RuntimeError("Anthropic returned no active Claude models")
        # The official API documents newest-first ordering; preserve that order.
        models[0]["default"] = True
        return models

    async def chat(
        self,
        prompt: str,
        system: str = "You are a helpful AI assistant.",
        model: Optional[str] = DEFAULT_MODEL,
        max_tokens: int = 1024,
        temperature: float = 0.7,
    ) -> dict:
        """Send a messages request. Returns normalized response dict."""
        start = time.monotonic()
        if not model:
            catalog = await self.list_models()
            model = next((item["id"] for item in catalog if item.get("default") is True), None)
            if not model:
                raise RuntimeError("Anthropic catalog has no current active Claude model")
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "Content-Type": "application/json",
        }
        body = {
            "model": actual_model,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            resp = await client.post(
                f"{ANTHROPIC_API_BASE}/messages",
                headers=headers,
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()

        latency_ms = (time.monotonic() - start) * 1000
        text = data["content"][0]["text"]
        actual_model = data.get("model") if isinstance(data.get("model"), str) else model
        usage = data.get("usage", {})
        return {
            "provider": self.name,
            "model": model,
            "text": text,
            "prompt_tokens": usage.get("input_tokens", 0),
            "completion_tokens": usage.get("output_tokens", 0),
            "total_tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
            "latency_ms": round(latency_ms, 2),
        }

    async def health_check(self) -> bool:
        return bool(self.api_key)
