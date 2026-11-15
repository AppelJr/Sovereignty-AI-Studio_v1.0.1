"""Assistant-side model activity watcher with mandatory SCAR.record integration.

The watcher records model identifiers, request correlation IDs, latency, and
sanitized error codes only. It never records prompts, responses, user identity,
or raw message payloads. The bridge adapter is the blocking pre-inference gate;
event-bus handlers are observational mirrors.
"""
from __future__ import annotations

import inspect
import logging
import math
import re
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from ai_core.model_registry import ModelRegistryDocument, RegistryValidationError
from sovereign.scar.ledger import EventClass

log = logging.getLogger("watchers.ai_model")
EVENT_CHANNELS = ("ai_chat", "ai_response", "model_error")
CACHE_MAX_AGE_SECONDS = 24 * 60 * 60
_ERROR_CODE = re.compile(r"^[A-Z0-9_.-]{1,64}$")

_PROVIDER_ALIASES = {
    # DevAssist420 is a model identity; Sovereignty AI is its provider lane.
    "devassist420": "sovereignty_ai",
    "local_gguf": "sovereignty_ai",
    "sovereignty_ai": "sovereignty_ai",
    "sovereign_api": "sovereignty_ai",
    "anthropic": "anthropic",
    "claude": "anthropic",
    "openai": "openai",
    "gpt": "openai",
    "xai": "xai",
    "grok": "xai",
}
_PROVIDER_LABELS = {
    "sovereignty_ai": "Sovereignty AI",
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "xai": "xAI",
}


class ModelSelectionUnavailable(RuntimeError):
    """No provider-advertised model is eligible for the requested route."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalise_provider(value: Any) -> str:
    raw = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return _PROVIDER_ALIASES.get(raw, raw)


def _valid_model_id(value: Any) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= 256
        and not any(ord(char) < 32 for char in value)
    )

class ModelRoutingDenied(RuntimeError):
    """Raised when model routing or evidence recording cannot be proven safe."""


class AIModelWatcher:
    """Observe assistant model activity and gate routing on verified evidence."""

    def __init__(
        self,
        bus: Any,
        model_fixer: Any = None,
        registry_provider: Callable[[], Any] | None = None,
        scar: Any = None,
        *,
        authorization_verifier: Callable[[Mapping[str, Any], str], Mapping[str, Any]] | None = None,
        review_verifier: Callable[[Mapping[str, Any], str], Mapping[str, Any]] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if bus is None or registry_provider is None or scar is None:
            raise ValueError("bus, registry_provider, and SCAR recorder are required")
        if not callable(getattr(scar, "record", None)):
            raise ValueError("SCAR must expose scar.record(kind=, actor=, payload=)")
        if not hasattr(scar, "events") or not callable(getattr(scar, "verify_chain", None)):
            raise ValueError("SCAR must expose events and verify_chain()")
        self._bus, self._model_fixer = bus, model_fixer
        self._registry_provider, self._scar = registry_provider, scar
        self._authorization_verifier, self._review_verifier = authorization_verifier, review_verifier
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._started = False
        self._model_usage: dict[str, int] = {}
        self._model_errors: dict[str, int] = {}
        self._model_latencies: dict[str, deque[float]] = {}
        self._registry: ModelRegistryDocument | None = None
        self._registry_verified_at: datetime | None = None
        self._load_verified_cache()

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ModelRoutingDenied("clock must return timezone-aware datetime")
        return value.astimezone(timezone.utc)

    @staticmethod
    def _plain(value: Any) -> Any:
        if isinstance(value, Mapping):
            return {key: AIModelWatcher._plain(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [AIModelWatcher._plain(item) for item in value]
        return value

    def _append(
        self, kind: str, *, actor: str, event_class: EventClass, payload: Mapping[str, Any]
    ) -> Any:
        if not isinstance(actor, str) or not actor.strip():
            raise ModelRoutingDenied("SCAR actor is missing")
        safe_payload = dict(payload)
        safe_payload["scope"] = "assistant-model-activity"
        try:
            # This is the required public integration point. SCAR.record delegates
            # to the canonical ledger append implementation and returns its receipt.
            receipt = self._scar.record(
                kind=kind, actor=actor, payload=safe_payload, event_class=event_class,
            )
        except Exception as exc:
            raise ModelRoutingDenied(f"SCAR.record failed for {kind}") from exc
        if not isinstance(getattr(receipt, "event_hash", None), str) or not receipt.event_hash:
            raise ModelRoutingDenied(f"SCAR.record returned no integrity receipt for {kind}")
        try:
            valid = self._scar.verify_chain()
        except Exception as exc:
            raise ModelRoutingDenied("SCAR chain verification raised an error") from exc
        if valid is not True:
            raise ModelRoutingDenied("SCAR chain verification failed")
        return receipt

    def _load_verified_cache(self) -> None:
        try:
            if self._scar.verify_chain() is not True:
                raise ModelRoutingDenied("SCAR chain verification failed at watcher startup")
            events = self._scar.events
        except ModelRoutingDenied:
            raise
        except Exception as exc:
            raise ModelRoutingDenied("SCAR history cannot be verified") from exc
        for event in reversed(events):
            if event.event_type != "MODEL_REGISTRY_REFRESH":
                continue
            try:
                self._registry = ModelRegistryDocument.parse(
                    self._plain(event.metadata.get("registry_document"))
                )
                recorded = datetime.fromisoformat(event.timestamp.replace("Z", "+00:00"))
                if recorded.tzinfo is None or recorded.utcoffset() is None:
                    raise ValueError("SCAR timestamp lacks timezone")
                self._registry_verified_at = recorded.astimezone(timezone.utc)
            except Exception as exc:
                raise ModelRoutingDenied("last SCAR registry advertisement is malformed") from exc
            return

    def _cache_is_fresh(self) -> bool:
        if self._registry is None or self._registry_verified_at is None:
            return False
        age = (self._now() - self._registry_verified_at).total_seconds()
        return 0 <= age <= CACHE_MAX_AGE_SECONDS

    async def _call_registry(self) -> Any:
        result = self._registry_provider()
        return await result if inspect.isawaitable(result) else result

    async def refresh_registry(self) -> bool:
        try:
            registry = ModelRegistryDocument.parse(await self._call_registry())
            age = (self._now() - registry.generated_at).total_seconds()
            if age < 0 or age > CACHE_MAX_AGE_SECONDS:
                raise RegistryValidationError("registry generated_at is outside the freshness window")
            self._append(
                "MODEL_REGISTRY_REFRESH", actor=f"registry:{registry.registry_id}",
                event_class=EventClass.MODEL_REGISTRY,
                payload={"registry_document": registry.as_dict(), "registry_id": registry.registry_id},
            )
            self._registry, self._registry_verified_at = registry, self._now()
            return True
        except ModelRoutingDenied:
            raise
        except Exception as exc:
            self._append(
                "MODEL_REGISTRY_REFRESH_FAILED", actor="registry-provider",
                event_class=EventClass.SECURITY,
                payload={"failure_class": type(exc).__name__},
            )
            log.warning("Live model registry unavailable or invalid: %s", type(exc).__name__)
            return False

    async def start(self) -> None:
        if self._started:
            return
        for channel, handler in (
            ("ai_chat", self._on_ai_chat), ("ai_response", self._on_ai_response),
            ("model_error", self._on_model_error),
        ):
            self._bus.subscribe(channel, handler)
        try:
            await self.refresh_registry()
        except Exception:
            for channel, handler in (
                ("ai_chat", self._on_ai_chat), ("ai_response", self._on_ai_response),
                ("model_error", self._on_model_error),
            ):
                self._bus.unsubscribe(channel, handler)
            raise
        self._started = True

    async def stop(self) -> None:
        if not self._started:
            return
        for channel, handler in (
            ("ai_chat", self._on_ai_chat), ("ai_response", self._on_ai_response),
            ("model_error", self._on_model_error),
        ):
            self._bus.unsubscribe(channel, handler)
        self._started = False

    def _model_failed(self, model_id: str) -> bool:
        if self._model_fixer is None:
            return False
        try:
            return bool(self._model_fixer.is_model_failed(model_id))
        except Exception as exc:
            raise ModelRoutingDenied("model health state is unavailable") from exc

    def _resolve(self, model_id: str) -> Any:
        if not self._cache_is_fresh() or self._registry is None:
            raise ModelRoutingDenied("model registry missing or older than 24 hours")
        for model in self._registry.models:
            if model.model_id == model_id:
                if model.status != "ready" or self._model_failed(model.model_id):
                    raise ModelRoutingDenied(f"model {model_id!r} is not eligible")
                return model
        raise ModelRoutingDenied(f"exact model_id {model_id!r} is not advertised")

    def get_model_provider(self, model_id: str) -> str:
        """Return the exact advertised provider ID for a selected model."""
        return self._resolve(model_id).provider_id

    def _require_durable_scar(self) -> None:
        # The repository SCARLedger is currently process-memory-only. It may
        # collect development evidence, but it cannot authorize production routes.
        if getattr(self._scar, "durable", False) is not True:
            raise ModelRoutingDenied("SCAR persistence is not verified durable; routing denied")

    def _authorize(self, request: Mapping[str, Any], model_id: str) -> None:
        if self._authorization_verifier is None:
            raise ModelRoutingDenied("Sovereignty-AI-Gate authorization verifier is not configured")
        actor_id, approval_id, scope = (
            request.get("actor_id"), request.get("approval_id"), request.get("scope")
        )
        if any(not isinstance(v, str) or not v.strip() for v in (actor_id, approval_id, scope)):
            raise ModelRoutingDenied("actor_id, approval_id, and scope are mandatory")
        if scope != "model-routing":
            raise ModelRoutingDenied("request scope mismatch")
        try:
            decision = self._authorization_verifier(request, model_id)
        except Exception as exc:
            raise ModelRoutingDenied("Sovereignty-AI-Gate verification failed") from exc
        required = {"decision", "approval_id", "actor_id", "scope"}
        if not isinstance(decision, Mapping) or set(decision) != required:
            raise ModelRoutingDenied("authorization receipt schema invalid")
        if (decision["decision"] != "ALLOW" or decision["approval_id"] != approval_id
                or decision["actor_id"] != actor_id or decision["scope"] != scope):
            raise ModelRoutingDenied("authorization receipt mismatch")
        self._append(
            "MODEL_ROUTE_AUTHORIZATION", actor=actor_id, event_class=EventClass.POLICY,
            payload={"approval_id": approval_id, "scope": scope, "model_id": model_id,
                     "decision": "ALLOW"},
        )

    def _review(self, request: Mapping[str, Any], model_id: str) -> None:
        if self._review_verifier is None:
            raise ModelRoutingDenied("independent review-of-review verifier is not configured")
        try:
            receipt = self._review_verifier(request, model_id)
        except Exception as exc:
            raise ModelRoutingDenied("review-of-review verification failed") from exc
        if not isinstance(receipt, Mapping) or set(receipt) != {"layer1", "layer2"}:
            raise ModelRoutingDenied("review receipt schema invalid")
        required = {"reviewer_id", "verdict", "scope", "evidence_refs", "findings"}
        layers = (("layer1", receipt["layer1"]), ("layer2", receipt["layer2"]))
        for label, layer in layers:
            if not isinstance(layer, Mapping) or set(layer) != required:
                raise ModelRoutingDenied(f"{label} review schema invalid")
            if any(not isinstance(layer.get(k), str) or not layer[k].strip()
                   for k in ("reviewer_id", "verdict", "scope")):
                raise ModelRoutingDenied(f"{label} reviewer identity/verdict/scope invalid")
            if layer["scope"] != "model-routing" or layer["verdict"] != "ALLOW":
                raise ModelRoutingDenied(f"{label} review did not allow this route")
            refs = layer["evidence_refs"]
            if not isinstance(refs, list) or not refs or any(
                not isinstance(ref, str) or not ref.strip() for ref in refs
            ) or not isinstance(layer["findings"], list):
                raise ModelRoutingDenied(f"{label} evidence/findings malformed")
        first, second = receipt["layer1"], receipt["layer2"]
        if first["reviewer_id"] == second["reviewer_id"]:
            raise ModelRoutingDenied("Layer 1 and Layer 2 reviewers must be independent")
        first_event = self._append(
            "REVIEW_LAYER1", actor=first["reviewer_id"], event_class=EventClass.AUDIT,
            payload={"model_id": model_id, "verdict": first["verdict"],
                     "evidence_refs": first["evidence_refs"],
                     "findings_count": len(first["findings"])},
        )
        first_hash = first_event.event_hash
        self._append(
            "REVIEW_LAYER2", actor=second["reviewer_id"], event_class=EventClass.AUDIT,
            payload={"model_id": model_id, "verdict": second["verdict"],
                     "evidence_refs": second["evidence_refs"],
                     "findings_count": len(second["findings"]),
                     "layer1_event_hash": first_hash},
        )

    def select_model(self, request: Mapping[str, Any]) -> str:
        if not isinstance(request, Mapping):
            raise ModelRoutingDenied("request must be an object")
        self._require_durable_scar()
        if not self._cache_is_fresh() or self._registry is None:
            raise ModelRoutingDenied("no fresh verified model registry")
        requested = request.get("model_id")
        if requested is None and request.get("use_judge") is True:
            requested = request.get("judge_model_id")
        if requested is None:
            eligible = [
                item for item in self._registry.models
                if item.status == "ready" and not self._model_failed(item.model_id)
            ]
            if not eligible:
                raise ModelRoutingDenied("no eligible advertised model")
            requested = min(item.model_id for item in eligible)
        if not isinstance(requested, str) or not requested or requested.strip() != requested:
            raise ModelRoutingDenied("requested model_id is invalid")
        model = self._resolve(requested)
        self._authorize(request, model.model_id)
        self._review(request, model.model_id)
        self._append(
            "MODEL_RESOLVED", actor=model.model_id, event_class=EventClass.MODEL_REGISTRY,
            payload={"model_id": model.model_id, "family": model.family,
                     "provider_id": model.provider_id, "version": model.version,
                     "version_status": model.version_status, "registry_id": self._registry.registry_id},
        )
        self._append(
            "MODEL_SELECTED", actor=model.model_id, event_class=EventClass.ROUTING,
            payload={"model_id": model.model_id, "provider_id": model.provider_id,
                     "version": model.version, "version_status": model.version_status},
        )
        return model.model_id

    def record_inference_started(self, model_id: str, request_id: str) -> None:
        if not model_id or not request_id:
            raise ModelRoutingDenied("model_id and request_id are required for inference start")
        self._require_durable_scar()
        self._append(
            "MODEL_INFERENCE_STARTED", actor=model_id, event_class=EventClass.AI_REQUEST,
            payload={"model_id": model_id, "request_id": request_id},
        )
        self._model_usage[model_id] = self._model_usage.get(model_id, 0) + 1

    def record_response_completed(self, model_id: str, request_id: str, latency_ms: float) -> None:
        if not model_id or not request_id or not isinstance(latency_ms, (int, float)):
            raise ModelRoutingDenied("response completion fields are invalid")
        if not math.isfinite(latency_ms) or latency_ms < 0:
            raise ModelRoutingDenied("latency_ms must be finite and non-negative")
        self._require_durable_scar()
        self._append(
            "MODEL_RESPONSE_COMPLETED", actor=model_id, event_class=EventClass.AI_REQUEST,
            payload={"model_id": model_id, "request_id": request_id,
                     "latency_ms": float(latency_ms)},
        )
        self._model_latencies.setdefault(model_id, deque(maxlen=100)).append(float(latency_ms))

    def record_model_error(self, model_id: str, request_id: str, error_code: str) -> None:
        if not model_id or not request_id:
            raise ModelRoutingDenied("model_id and request_id are required for model error")
        code = error_code if isinstance(error_code, str) and _ERROR_CODE.fullmatch(error_code) else "UNSPECIFIED"
        self._require_durable_scar()
        self._append(
            "MODEL_ERROR", actor=model_id, event_class=EventClass.SECURITY,
            payload={"model_id": model_id, "request_id": request_id, "error_code": code},
        )
        self._model_errors[model_id] = self._model_errors.get(model_id, 0) + 1
        if self._model_fixer is not None:
            try:
                self._model_fixer.mark_model_failed(model_id)
            except Exception as exc:
                raise ModelRoutingDenied("failed-model quarantine could not be recorded") from exc

    async def _on_ai_chat(self, event: dict) -> None:
        self.record_inference_started(event.get("model_id"), event.get("request_id"))

    async def _on_ai_response(self, event: dict) -> None:
        self.record_response_completed(
            event.get("model_id"), event.get("request_id"), event.get("latency_ms")
        )

    async def _on_model_error(self, event: dict) -> None:
        self.record_model_error(
            event.get("model_id"), event.get("request_id"), event.get("error_code", "UNSPECIFIED")
        )

    def get_model_stats(self, model_id: str) -> dict[str, Any]:
        samples = list(self._model_latencies.get(model_id, ()))
        usage, errors = self._model_usage.get(model_id, 0), self._model_errors.get(model_id, 0)
        return {
            "usage_count": usage, "error_count": errors,
            "error_rate": errors / usage if usage else 0.0,
            "avg_latency_ms": sum(samples) / len(samples) if samples else 0.0,
            "latency_samples": len(samples),
        }

    def status(self) -> dict[str, Any]:
        fresh = self._cache_is_fresh()
        return {
            "contract_id": "SOVEREIGNTY-ONE:CONTRACT:AI-MODEL-WATCHER-REVIEW-OF-REVIEW:v1.2",
            "watcher_scope": "assistant_side_model_activity",
            "user_surveillance": False,
            "scar_record_method": "record",
            "scar_durable": getattr(self._scar, "durable", False) is True,
            "registry_available": self._registry is not None,
            "registry_fresh": fresh,
            "registry_id": self._registry.registry_id if self._registry else None,
            "registry_verified_at": self._registry_verified_at.isoformat() if self._registry_verified_at else None,
            "model_ids": [m.model_id for m in self._registry.models] if fresh and self._registry else [],
            "model_usage": dict(self._model_usage), "model_errors": dict(self._model_errors),
            "total_requests": sum(self._model_usage.values()),
            "total_errors": sum(self._model_errors.values()),
            "subscribed_channels": list(EVENT_CHANNELS) if self._started else [],
            "timestamp_utc": self._now().isoformat(),
        }
