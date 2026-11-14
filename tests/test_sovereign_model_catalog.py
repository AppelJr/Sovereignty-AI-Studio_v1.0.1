from __future__ import annotations

import json

import pytest

from ai_core.providers import sovereign_api


class FakeResponse:
    status = 200

    def __init__(self, body):
        self._body = json.dumps(body).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self._body


class FakeOpener:
    def __init__(self, response):
        self.response = response
        self.request = None
        self.timeout = None

    def open(self, request, timeout):
        self.request = request
        self.timeout = timeout
        return self.response


def test_sovereignty_api_discovers_provider_advertised_models(monkeypatch):
    opener = FakeOpener(FakeResponse({
        "data": [
            {"id": "sovereign-chat-a", "capabilities": ["chat"]},
            {"id": "sovereign-judge-b", "capabilities": ["chat", "judge"]},
        ],
        "default_model": "sovereign-chat-a",
    }))
    monkeypatch.setattr(
        sovereign_api.urllib.request,
        "build_opener",
        lambda *_args, **_kwargs: opener,
    )

    provider = sovereign_api.SovereignAPIProvider(
        api_url="http://localhost:9898/api/ai",
        jwt_token="test-token",
    )
    models = provider.list_models()

    assert provider.provider_id == "sovereignty_ai"
    assert [item["id"] for item in models] == [
        "sovereign-chat-a",
        "sovereign-judge-b",
    ]
    assert models[0]["default"] is True
    assert models[1]["capabilities"] == ["chat", "judge"]
    assert opener.request.full_url == "http://localhost:9898/api/ai/models"
    assert opener.request.get_header("Authorization") == "Bearer test-token"
    assert opener.timeout == 60


def test_sovereignty_api_rejects_catalog_without_model_ids(monkeypatch):
    opener = FakeOpener(FakeResponse({"data": []}))
    monkeypatch.setattr(
        sovereign_api.urllib.request,
        "build_opener",
        lambda *_args, **_kwargs: opener,
    )
    provider = sovereign_api.SovereignAPIProvider(
        api_url="http://localhost:9898/api/ai",
        jwt_token="",
    )

    with pytest.raises(RuntimeError, match="no usable model IDs"):
        provider.list_models()
