from __future__ import annotations

import pytest

from backend.app.services.providers import (
    anthropic_provider,
    openai_provider,
    xai_provider,
)


class FakeResponse:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        return None

    def json(self):
        return self._body


class FakeAsyncClient:
    def __init__(self, *, response):
        self.response = response
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return FakeResponse(self.response)


@pytest.mark.asyncio
async def test_openai_catalog_uses_latest_provider_created_chat_model(monkeypatch):
    client = FakeAsyncClient(response={"data": [
        {"id": "gpt-model-old", "created": 100, "owned_by": "openai"},
        {"id": "gpt-model-current", "created": 200, "owned_by": "openai"},
        {"id": "gpt-embedding-new", "created": 300, "owned_by": "openai"},
    ]})
    monkeypatch.setattr(openai_provider.httpx, "AsyncClient", lambda **_kw: client)

    models = await openai_provider.OpenAIProvider(api_key="test-key").list_models()

    assert [item["id"] for item in models] == ["gpt-model-old", "gpt-model-current"]
    assert [item["id"] for item in models if item.get("default")] == ["gpt-model-current"]
    assert client.calls[0][0] == "https://api.openai.com/v1/models"


@pytest.mark.asyncio
async def test_anthropic_catalog_uses_provider_newest_first_active_model(monkeypatch):
    client = FakeAsyncClient(response={
        "data": [
            {"id": "claude-model-current", "lifecycle": "active", "created_at": "2026-11-01T00:00:00Z"},
            {"id": "claude-model-old", "lifecycle": "active", "created_at": "2026-08-01T00:00:00Z"},
            {"id": "claude-model-retired", "lifecycle": "retired", "created_at": "2026-01-01T00:00:00Z"},
        ],
        "has_more": False,
        "last_id": "claude-model-old",
    })
    monkeypatch.setattr(anthropic_provider.httpx, "AsyncClient", lambda **_kw: client)

    models = await anthropic_provider.AnthropicProvider(api_key="test-key").list_models()

    assert [item["id"] for item in models] == ["claude-model-current", "claude-model-old"]
    assert models[0]["default"] is True
    assert client.calls[0][1]["params"] == {"limit": 1000, "lifecycle": "active"}


@pytest.mark.asyncio
async def test_xai_catalog_selects_latest_text_capable_grok_model(monkeypatch):
    client = FakeAsyncClient(response={"data": [
        {"id": "grok-model-old", "created": 100, "input_modalities": ["text"], "output_modalities": ["text"]},
        {"id": "grok-model-current", "created": 200, "input_modalities": ["text", "image"], "output_modalities": ["text"]},
        {"id": "grok-image-only", "created": 300, "input_modalities": ["text"], "output_modalities": ["image"]},
    ]})
    monkeypatch.setattr(xai_provider.httpx, "AsyncClient", lambda **_kw: client)

    models = await xai_provider.XAIProvider(api_key="test-key").list_models()

    assert [item["id"] for item in models] == ["grok-model-old", "grok-model-current"]
    assert [item["id"] for item in models if item.get("default")] == ["grok-model-current"]
    assert client.calls[0][0] == "https://api.x.ai/v1/language-models"
