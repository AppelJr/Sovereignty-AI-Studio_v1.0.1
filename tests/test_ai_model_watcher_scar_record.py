from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from ai_core.model_registry import RegistryValidationError, ModelRegistryDocument
from bridge.watcher_adapter import WatcherAdapter
from sovereign.scar.ledger import EventClass, SCARActor, SCARLedger
from watchers.ai_model_watcher import AIModelWatcher, ModelRoutingDenied


class TestRoot:
    def sign(self, payload: bytes):
        return SimpleNamespace(signature=payload[:32])


class FakeScar:
    durable = True

    def __init__(self, fail_on: str | None = None):
        self._events = []
        self.calls = []
        self.fail_on = fail_on

    @property
    def events(self):
        return tuple(self._events)

    def verify_chain(self):
        return True

    def record(self, *, kind, actor, payload, event_class=EventClass.SYSTEM):
        self.calls.append((kind, actor, dict(payload)))
        if self.fail_on == kind:
            raise OSError("simulated SCAR write failure")
        event = SimpleNamespace(
            event_type=kind,
            timestamp=datetime.now(timezone.utc).isoformat(),
            metadata=dict(payload),
            event_hash=f"hash-{len(self._events)}",
        )
        self._events.append(event)
        return event


class FakeBus:
    def __init__(self):
        self.handlers = {}

    def subscribe(self, topic, handler):
        self.handlers.setdefault(topic, []).append(handler)

    def unsubscribe(self, topic, handler):
        self.handlers[topic].remove(handler)


def registry():
    return {
        "schema_version": "1.0",
        "registry_id": "unit-registry",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "models": [{
            "model_id": "unit-model-01",
            "family": "unit",
            "provider_id": "local_gguf",
            "version": "1.0.0",
            "status": "ready",
            "capabilities": ["chat"],
        }],
    }


def auth(request, model_id):
    return {
        "decision": "ALLOW",
        "approval_id": request["approval_id"],
        "actor_id": request["actor_id"],
        "scope": request["scope"],
    }


def review(_request, _model_id):
    def layer(reviewer):
        return {
            "reviewer_id": reviewer,
            "verdict": "ALLOW",
            "scope": "model-routing",
            "evidence_refs": [f"sha256:{reviewer}"],
            "findings": [],
        }
    return {"layer1": layer("reviewer-one"), "layer2": layer("reviewer-two")}


def make_watcher(scar=None):
    scar = scar or FakeScar()
    watcher = AIModelWatcher(
        FakeBus(), registry_provider=registry, scar=scar,
        authorization_verifier=auth, review_verifier=review,
    )
    asyncio.run(watcher.refresh_registry())
    return watcher, scar


def route_request():
    return {
        "model_id": "unit-model-01",
        "actor_id": "owner:test",
        "approval_id": "approval:test",
        "scope": "model-routing",
    }


def test_watcher_calls_real_scar_record_for_selection_and_review():
    watcher, scar = make_watcher()
    assert watcher.select_model(route_request()) == "unit-model-01"
    kinds = [call[0] for call in scar.calls]
    assert "MODEL_ROUTE_AUTHORIZATION" in kinds
    assert "REVIEW_LAYER1" in kinds
    assert "REVIEW_LAYER2" in kinds
    assert "MODEL_RESOLVED" in kinds
    assert "MODEL_SELECTED" in kinds
    assert all(call[2]["scope"] == "assistant-model-activity" for call in scar.calls)


def test_inference_lifecycle_is_recorded_without_message_content():
    watcher, scar = make_watcher()
    watcher.record_inference_started("unit-model-01", "req-1")
    watcher.record_response_completed("unit-model-01", "req-1", 12.5)
    watcher.record_model_error("unit-model-01", "req-2", "UPSTREAM_TIMEOUT")
    assert [item[0] for item in scar.calls[-3:]] == [
        "MODEL_INFERENCE_STARTED", "MODEL_RESPONSE_COMPLETED", "MODEL_ERROR"
    ]
    for _, _, payload in scar.calls:
        assert "prompt" not in payload
        assert "response" not in payload
        assert "user_id" not in payload
        assert "messages" not in payload


def test_scar_record_failure_blocks_selection():
    watcher, _ = make_watcher(FakeScar(fail_on="MODEL_SELECTED"))
    with pytest.raises(ModelRoutingDenied, match="SCAR.record failed"):
        watcher.select_model(route_request())


def test_non_durable_scar_blocks_routing():
    scar = FakeScar()
    scar.durable = False
    watcher, _ = make_watcher(scar)
    with pytest.raises(ModelRoutingDenied, match="not verified durable"):
        watcher.select_model(route_request())


def test_bridge_adapter_records_before_inference():
    watcher, scar = make_watcher()
    adapter = WatcherAdapter(watcher)
    route = adapter.select_route(route_request())
    adapter.before_inference(route["model_id"], "req-bridge")
    assert route == {"model_id": "unit-model-01", "provider_id": "local_gguf"}
    assert scar.calls[-1][0] == "MODEL_INFERENCE_STARTED"


def test_registry_rejects_duplicate_model_identity():
    document = registry()
    document["models"].append(dict(document["models"][0]))
    with pytest.raises(RegistryValidationError, match="duplicate"):
        ModelRegistryDocument.parse(document)


def test_canonical_scar_record_adapter_calls_append_event():
    ledger = SCARLedger("device:unit-test", TestRoot())
    event = ledger.record(
        kind="MODEL_SELECTED",
        actor="unit-model-01",
        payload={"model_id": "unit-model-01"},
        event_class=EventClass.ROUTING,
    )
    assert event.event_type == "MODEL_SELECTED"
    assert event.metadata["actor_id"] == "unit-model-01"
    assert ledger.verify_chain() is True
    assert ledger.durable is False


def test_bad_latency_is_rejected_before_recording():
    watcher, scar = make_watcher()
    count = len(scar.calls)
    with pytest.raises(ModelRoutingDenied, match="finite and non-negative"):
        watcher.record_response_completed("unit-model-01", "req-bad", float("nan"))
    assert len(scar.calls) == count
