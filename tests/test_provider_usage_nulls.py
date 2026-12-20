from __future__ import annotations

import asyncio

import pytest

from app.services.providers import anthropic_provider, openai_provider, xai_provider


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeClient:
    def __init__(self, payload, **kwargs):
        self.payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, *args, **kwargs):
        return FakeResponse(self.payload)


@pytest.mark.parametrize(
    ("module", "provider_type", "payload"),
    [
        (
            openai_provider,
            openai_provider.OpenAIProvider,
            {"choices": [{"message": {"content": "ok"}}]},
        ),
        (
            anthropic_provider,
            anthropic_provider.AnthropicProvider,
            {"content": [{"text": "ok"}]},
        ),
        (
            xai_provider,
            xai_provider.XAIProvider,
            {"choices": [{"message": {"content": "ok"}}]},
        ),
    ],
)
def test_missing_usage_is_null_not_zero(monkeypatch, module, provider_type, payload):
    monkeypatch.setattr(
        module.httpx,
        "AsyncClient",
        lambda **kwargs: FakeClient(payload, **kwargs),
    )
    provider = provider_type(api_key="test-only")
    result = asyncio.run(provider.chat("prompt"))
    assert result["text"] == "ok"
    assert result["prompt_tokens"] is None
    assert result["completion_tokens"] is None
    assert result["total_tokens"] is None


def test_partial_usage_does_not_invent_missing_output_tokens(monkeypatch):
    payload = {
        "choices": [{"message": {"content": "ok"}}],
        "usage": {"prompt_tokens": 5},
    }
    monkeypatch.setattr(
        openai_provider.httpx,
        "AsyncClient",
        lambda **kwargs: FakeClient(payload, **kwargs),
    )
    result = asyncio.run(openai_provider.OpenAIProvider(api_key="test-only").chat("prompt"))
    assert result["prompt_tokens"] == 5
    assert result["completion_tokens"] is None
    assert result["total_tokens"] is None
