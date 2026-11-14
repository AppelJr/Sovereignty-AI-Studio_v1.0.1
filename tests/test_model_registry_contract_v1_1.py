from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from ai_core.model_registry import ModelRegistryDocument, RegistryValidationError
from watchers.ai_model_watcher import AIModelWatcher, ModelRoutingDenied


def registry():
    return {
        "schema_version": "1.0",
        "registry_id": "bridge-test",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "models": [{
            "model_id": "local-test-model-7",
            "family": "local-test-family",
            "provider_id": "local_gguf",
            "version": None,
            "status": "ready",
            "capabilities": ["chat"],
        }],
    }


def review_receipt():
    def layer(name):
        return {
            "reviewer_id": name, "verdict": "ALLOW", "scope": "model-routing",
            "evidence_refs": [f"sha256:{name}"], "findings": [],
        }
    return {"layer1": layer("reviewer-one"), "layer2": layer("reviewer-two")}


class FakeBus:
    def __init__(self):
        self.handlers = {}
    def subscribe(self, topic, handler):
        self.handlers.setdefault(topic, []).append(handler)
    def unsubscribe(self, topic, handler):
        self.handlers[topic].remove(handler)


class FakeScar:
    def __init__(self):
        self._events = []
    @property
    def events(self):
        return tuple(self._events)
    def append_event(self, event_type, **kwargs):
        event_hash = f"hash-{len(self._events)}"
        event = SimpleNamespace(
            event_type=event_type, timestamp=datetime.now(timezone.utc).isoformat(),
            metadata=kwargs.get("metadata", {}), event_hash=event_hash,
        )
        self._events.append(event)
        return event


def auth(request, model_id):
    return {
        "decision": "ALLOW", "approval_id": request["approval_id"],
        "actor_id": request["actor_id"], "scope": request["scope"],
    }


def watcher(*, model_fixer=None, review=review_receipt, authorization=auth):
    scar = FakeScar()
    obj = AIModelWatcher(
        FakeBus(), model_fixer, lambda: registry(), scar,
        authorization_verifier=authorization, review_verifier=review,
    )
    return obj, scar


def request():
    return {
        "model_id": "local-test-model-7",
        "actor_id": "owner:unit-test",
        "approval_id": "approval:unit-test",
        "scope": "model-routing",
    }


def test_schema_rejects_unknown_fields_and_duplicate_model_ids():
    doc = registry()
    doc["surprise"] = True
    with pytest.raises(RegistryValidationError):
        ModelRegistryDocument.parse(doc)
    doc = registry()
    doc["models"].append(dict(doc["models"][0]))
    with pytest.raises(RegistryValidationError, match="duplicate"):
        ModelRegistryDocument.parse(doc)


def test_schema_marks_missing_version_unverified():
    parsed = ModelRegistryDocument.parse(registry())
    assert parsed.models[0].version is None
    from ai_core.model_registry import ModelAdvertisement
    assert ModelAdvertisement.from_mapping(registry()["models"][0]).version_status == "UNVERIFIED"


def test_select_requires_authorization_and_independent_reviews():
    obj, scar = watcher()
    import asyncio
    asyncio.run(obj.refresh_registry())
    assert obj.select_model(request()) == "local-test-model-7"
    layer2 = next(e for e in scar.events if e.event_type == "REVIEW_LAYER2")
    layer1 = next(e for e in scar.events if e.event_type == "REVIEW_LAYER1")
    assert layer2.metadata["layer1_event_hash"] == layer1.event_hash
    assert any(e.event_type == "MODEL_SELECTED" for e in scar.events)


def test_missing_approval_is_denied():
    obj, _ = watcher()
    import asyncio
    asyncio.run(obj.refresh_registry())
    bad = request()
    bad.pop("approval_id")
    with pytest.raises(ModelRoutingDenied, match="approval_id"):
        obj.select_model(bad)


def test_same_reviewer_for_both_layers_is_denied():
    def same(_request, _model):
        receipt = review_receipt()
        receipt["layer2"] = dict(receipt["layer1"])
        return receipt
    obj, _ = watcher(review=same)
    import asyncio
    asyncio.run(obj.refresh_registry())
    with pytest.raises(ModelRoutingDenied, match="independent"):
        obj.select_model(request())


def test_failed_model_is_excluded_even_when_explicitly_requested():
    class Fixer:
        def is_model_failed(self, model_id):
            return model_id == "local-test-model-7"
    obj, _ = watcher(model_fixer=Fixer())
    import asyncio
    asyncio.run(obj.refresh_registry())
    with pytest.raises(ModelRoutingDenied, match="not eligible"):
        obj.select_model(request())


def test_missing_review_or_authority_verifier_fails_closed():
    obj, _ = watcher(review=None)
    import asyncio
    asyncio.run(obj.refresh_registry())
    with pytest.raises(ModelRoutingDenied, match="review"):
        obj.select_model(request())
