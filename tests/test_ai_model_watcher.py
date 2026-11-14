from __future__ import annotations

import asyncio

import pytest

from watchers.ai_model_watcher import AIModelWatcher, ModelSelectionUnavailable


class FakeBus:
    def __init__(self):
        self.subscribers = {}

    def subscribe(self, topic, handler):
        self.subscribers.setdefault(topic, []).append(handler)

    def unsubscribe(self, topic, handler):
        if topic in self.subscribers and handler in self.subscribers[topic]:
            self.subscribers[topic].remove(handler)

    async def emit(self, topic, payload):
        for handler in list(self.subscribers.get(topic, [])):
            await handler(payload)


class FakeDevAssist:
    model_id = "devassist420"

    def list_models(self):
        return [{"id": self.model_id, "default": True, "capabilities": ["text"]}]


class FakeSovereignty:
    def __init__(self, model_ids):
        self.model_ids = model_ids

    def list_models(self):
        return [
            {"id": model_id, "default": model_id == self.model_ids[-1]}
            for model_id in self.model_ids
        ]


def test_catalog_uses_provider_advertised_model_ids_and_defaults():
    bus = FakeBus()
    watcher = AIModelWatcher(
        bus,
        provider_adapters={
            "devassist420": FakeDevAssist(),
            "sovereignty_ai": FakeSovereignty(["sovereignty-chat-2026-10", "sovereignty-chat-2026-11"]),
        },
    )

    snapshot = asyncio.run(watcher.refresh_catalog())

    assert snapshot["providers"]["devassist420"]["default_model"] == "devassist420"
    assert snapshot["providers"]["sovereignty_ai"]["default_model"] == "sovereignty-chat-2026-11"
    assert watcher.select_route({})["provider_id"] == "devassist420"
    assert watcher.select_route({})["model_id"] == "devassist420"
    assert watcher.select_route({"provider": "sovereignty_ai"})["model_id"] == "sovereignty-chat-2026-11"


def test_model_update_is_discovered_without_code_or_version_change():
    bus = FakeBus()
    provider = FakeSovereignty(["sovereignty-chat-2026-11"])
    watcher = AIModelWatcher(bus, provider_adapters={"sovereignty_ai": provider})

    asyncio.run(watcher.refresh_catalog())
    assert watcher.select_model({"provider": "sovereignty_ai"}) == "sovereignty-chat-2026-11"

    provider.model_ids = ["sovereignty-chat-2026-12"]
    asyncio.run(watcher.refresh_catalog())
    assert watcher.select_model({"provider": "sovereignty_ai"}) == "sovereignty-chat-2026-12"


def test_multiple_models_without_explicit_default_fail_closed():
    class AmbiguousProvider:
        def list_models(self):
            return [{"id": "model-a"}, {"id": "model-b"}]

    watcher = AIModelWatcher(
        FakeBus(),
        provider_adapters={"sovereignty_ai": AmbiguousProvider()},
    )
    asyncio.run(watcher.refresh_catalog())

    with pytest.raises(ModelSelectionUnavailable):
        watcher.select_route({"provider": "sovereignty_ai"})


def test_qwen_is_not_a_builtin_provider_or_fallback():
    watcher = AIModelWatcher(FakeBus(), provider_adapters={"devassist420": FakeDevAssist()})
    asyncio.run(watcher.refresh_catalog())

    with pytest.raises(ModelSelectionUnavailable):
        watcher.select_route({"provider": "qwen", "model": "qwen-72b"})


def test_response_event_records_exact_provider_and_model_identity():
    bus = FakeBus()
    watcher = AIModelWatcher(bus)

    async def scenario():
        await watcher.start()
        await bus.emit("ai_response", {
            "provider_id": "sovereign_api",
            "model_id": "sovereignty-chat-2026-11",
            "latency_ms": 125.5,
        })
        await watcher.stop()

    asyncio.run(scenario())
    status = watcher.status()
    assert status["last_observed"]["provider_id"] == "sovereignty_ai"
    assert status["last_observed"]["provider_name"] == "Sovereignty AI"
    assert status["last_observed"]["model_id"] == "sovereignty-chat-2026-11"
    assert status["total_requests"] == 0
    assert status["total_errors"] == 0


def test_error_event_marks_exact_model_failed():
    class FakeFixer:
        def __init__(self):
            self.failed = []

        def mark_model_failed(self, model):
            self.failed.append(model)

    fixer = FakeFixer()
    watcher = AIModelWatcher(FakeBus(), fixer)

    asyncio.run(watcher._on_model_error({
        "provider_id": "devassist420",
        "model_id": "devassist420",
    }))

    assert fixer.failed == ["devassist420:devassist420"]
    assert watcher.get_model_stats("devassist420", "devassist420")["error_count"] == 1


def test_latency_samples_are_bounded_and_reject_invalid_values():
    bus = FakeBus()
    watcher = AIModelWatcher(bus, latency_window=2)

    async def scenario():
        await watcher._on_ai_response({"provider_id": "devassist420", "model_id": "devassist420", "latency_ms": 10})
        await watcher._on_ai_response({"provider_id": "devassist420", "model_id": "devassist420", "latency_ms": -1})
        await watcher._on_ai_response({"provider_id": "devassist420", "model_id": "devassist420", "latency_ms": 20})
        await watcher._on_ai_response({"provider_id": "devassist420", "model_id": "devassist420", "latency_ms": 30})

    asyncio.run(scenario())
    stats = watcher.get_model_stats("devassist420", "devassist420")
    assert stats["latency_samples"] == 2
    assert stats["avg_latency_ms"] == 25

def test_model_selector_registry_exposes_sovereign_providers_not_qwen():
    from ai_core.model_selector import CATEGORY_MODELS, ModelCategory

    assert ModelCategory.DEVASSIST420 in CATEGORY_MODELS
    assert ModelCategory.SOVEREIGNTY_AI in CATEGORY_MODELS
    assert not hasattr(ModelCategory, "QWEN")

def test_start_and_async_selection_refresh_live_catalog():
    bus = FakeBus()
    provider = FakeSovereignty(["sovereignty-chat-current"])
    watcher = AIModelWatcher(bus, provider_adapters={"sovereignty_ai": provider})

    async def scenario():
        await watcher.start()
        route = await watcher.select_route_async({"provider": "Sovereignty AI"})
        await watcher.stop()
        return route

    route = asyncio.run(scenario())
    assert route["provider_id"] == "sovereignty_ai"
    assert route["model_id"] == "sovereignty-chat-current"
    assert watcher.status()["last_selected"]["model_id"] == "sovereignty-chat-current"
