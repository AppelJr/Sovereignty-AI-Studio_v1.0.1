"""
xAI / Grok provider adapter — routes requests through the xAI API.
The xAI API is OpenAI-compatible; we target the /v1/chat/completions endpoint.
"""
import time
import os
import httpx
from typing import Optional

XAI_API_BASE = "https://api.x.ai/v1"
DEFAULT_MODEL = None  # Resolved from the live provider catalog.
REQUEST_TIMEOUT = 60.0


class XAIProvider:
    """Wraps xAI (Grok) Chat Completions API."""

    name = "xai"
    network_required = True

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("XAI_API_KEY", "")
        if not self.api_key:
            raise ValueError("XAI_API_KEY is not configured")

    async def list_models(self) -> list[dict]:
        """Discover text-capable Grok models from xAI's language-model catalog."""
        headers = {"Authorization": f"Bearer {self.api_key}"}
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            response = await client.get(
                f"{XAI_API_BASE}/language-models",
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()

        raw_models = payload.get("data", payload.get("models")) if isinstance(payload, dict) else None
        if not isinstance(raw_models, list):
            raise RuntimeError("xAI language-model catalog response is malformed")

        models = []
        for item in raw_models:
            if not isinstance(item, dict):
                continue
            model_id = item.get("id")
            inputs = item.get("input_modalities", [])
            outputs = item.get("output_modalities", [])
            if not isinstance(model_id, str) or not model_id.startswith("grok-"):
                continue
            if "text" not in inputs or "text" not in outputs:
                continue
            created = item.get("created")
            if not isinstance(created, int) or isinstance(created, bool):
                continue
            models.append({
                "id": model_id,
                "display_name": item.get("name", model_id),
                "created": created,
                "version": item.get("version"),
                "fingerprint": item.get("fingerprint"),
                "aliases": item.get("aliases", []),
                "status": "available",
                "capabilities": ["text"],
            })

        if not models:
            raise RuntimeError("xAI returned no active text-capable Grok models")
        newest = max(item["created"] for item in models)
        newest_items = [item for item in models if item["created"] == newest]
        if len(newest_items) == 1:
            newest_items[0]["default"] = True
        return models

    async def chat(
        self,
        prompt: str,
        system: str = "You are a helpful AI assistant.",
        model: Optional[str] = DEFAULT_MODEL,
        max_tokens: int = 1024,
        temperature: float = 0.7,
    ) -> dict:
        """Send a chat completion request via xAI-compatible API."""
        start = time.monotonic()
        if not model:
            catalog = await self.list_models()
            model = next((item["id"] for item in catalog if item.get("default") is True), None)
            if not model:
                raise RuntimeError("xAI catalog has no unambiguous current text model")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": actual_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            resp = await client.post(
                f"{XAI_API_BASE}/chat/completions",
                headers=headers,
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()

        latency_ms = (time.monotonic() - start) * 1000
        choice = data["choices"][0]["message"]["content"]
        actual_model = data.get("model") if isinstance(data.get("model"), str) else model
        usage = data.get("usage", {})
        return {
            "provider": self.name,
            "model": model,
            "text": choice,
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0),
            "total_tokens": usage.get("total_tokens", 0),
            "latency_ms": round(latency_ms, 2),
        }

    async def health_check(self) -> bool:
        return bool(self.api_key)
