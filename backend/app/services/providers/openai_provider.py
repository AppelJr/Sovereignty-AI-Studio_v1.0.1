"""
OpenAI provider adapter — routes requests through the OpenAI API.
Uses httpx for async HTTP, no vendor SDK dependency.
"""
import time
import os
import httpx
from typing import Optional

OPENAI_API_BASE = "https://api.openai.com/v1"
DEFAULT_MODEL = None  # Resolved from the live provider catalog.
REQUEST_TIMEOUT = 60.0


class OpenAIProvider:
    """Wraps OpenAI Chat Completions API."""

    name = "openai"
    network_required = True

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is not configured")

    async def list_models(self) -> list[dict]:
        """Discover active chat-capable GPT models from OpenAI's model catalog.

        The newest unique provider creation timestamp is the default. No model
        version is pinned in this adapter; ambiguous newest timestamps fail closed.
        """
        headers = {"Authorization": f"Bearer {self.api_key}"}
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            response = await client.get(f"{OPENAI_API_BASE}/models", headers=headers)
            response.raise_for_status()
            payload = response.json()

        raw_models = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(raw_models, list):
            raise RuntimeError("OpenAI model catalog response is malformed")

        excluded = ("embedding", "audio", "transcribe", "tts", "realtime",
                    "moderation", "search", "image", "whisper")
        models = []
        for item in raw_models:
            if not isinstance(item, dict):
                continue
            model_id = item.get("id")
            if not isinstance(model_id, str) or not model_id.startswith("gpt-"):
                continue
            if any(token in model_id.lower() for token in excluded):
                continue
            if item.get("shutdown_date"):
                continue
            created = item.get("created")
            if not isinstance(created, int) or isinstance(created, bool):
                continue
            models.append({"id": model_id, "created": created, "status": "available"})

        if not models:
            raise RuntimeError("OpenAI returned no active chat-capable GPT models")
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
        """Send a chat completion request. Returns normalized response dict."""
        start = time.monotonic()
        if not model:
            catalog = await self.list_models()
            model = next((item["id"] for item in catalog if item.get("default") is True), None)
            if not model:
                raise RuntimeError("OpenAI catalog has no unambiguous current chat model")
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
                f"{OPENAI_API_BASE}/chat/completions",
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
        """Lightweight check — verifies the API key is configured."""
        return bool(self.api_key)
