"""Contract v1.1 AI model watcher: registry-bound, SCAR-backed, fail-closed."""
from __future__ import annotations

import inspect
import logging
import math
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from ai_core.model_registry import ModelRegistryDocument, RegistryValidationError
from sovereign.scar.ledger import EventClass, SCARActor

log = logging.getLogger("watchers.ai_model")
EVENT_CHANNELS = ("ai_chat", "ai_response", "model_error")
CACHE_MAX_AGE_SECONDS = 24 * 60 * 60


class ModelRoutingDenied(RuntimeError):
    """Raised when model routing cannot be proven compliant."""


class AIModelWatcher:
    """Select only runtime-advertised models and record every material decision."""

    def __init__(
        self, bus: Any, model_fixer: Any = None,
        registry_provider: Callable[[], Any] | None = None, scar: Any = None, *,
        authorization_verifier: Callable[[Mapping[str, Any], str], Mapping[str, Any]] | None = None,
        review_verifier: Callable[[Mapping[str, Any], str], Mapping[str, Any]] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if bus is None or registry_provider is None or scar is None:
            raise ValueError("bus, registry_provider, and verified durable SCAR are required")
        if not callable(getattr(scar, "append_event", None)) or not hasattr(scar, "events"):
            raise ValueError("SCAR must expose append_event() and verified events")
        self._bus, self._model_fixer = bus, model_fixer
        self._registry_provider, self._scar = registry_provider, scar
        self._authorization_verifier = authorization_verifier
        self._review_verifier = review_verifier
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

    def _append(self, event_type: str, *, actor_id: str, event_class: EventClass,
                metadata: Mapping[str, Any]) -> Any:
        if not isinstance(actor_id, str) or not actor_id.strip():
            raise ModelRoutingDenied("empty actor_id")
        payload = dict(metadata)
        payload["actor_id"] = actor_id
        payload["scope"] = "model-routing"
        try:
            return self._scar.append_event(
                event_type, actor=SCARActor.DEVICE, event_class=event_class, metadata=payload,
            )
        except Exception as exc:
            raise ModelRoutingDenied(f"SCAR append failed for {event_type}") from exc

    @staticmethod
    def _plain(value: Any) -> Any:
        if isinstance(value, Mapping):
            return {key: AIModelWatcher._plain(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [AIModelWatcher._plain(item) for item in value]
        return value

    def _load_verified_cache(self) -> None:
        try:
            events = self._scar.events
        except Exception as exc:
            raise ModelRoutingDenied("SCAR history cannot be verified") from exc
        for event in reversed(events):
            if event.event_type == "MODEL_REGISTRY_REFRESH":
                try:
                    self._registry = ModelRegistryDocument.parse(self._plain(event.metadata.get("registry_document")) )
                    recorded = datetime.fromisoformat(event.timestamp.replace("Z", "+00:00"))
                    if recorded.tzinfo is None:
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
                raise RegistryValidationError("registry generated_at is outside the 24-hour freshness window")
            self._append(
                "MODEL_REGISTRY_REFRESH", actor_id=f"registry:{registry.registry_id}",
                event_class=EventClass.MODEL_REGISTRY,
                metadata={"registry_document": registry.as_dict()},
            )
            self._registry, self._registry_verified_at = registry, self._now()
            return True
        except RegistryValidationError as exc:
            self._append(
                "MODEL_REGISTRY_REFRESH_FAILED", actor_id="registry-provider",
                event_class=EventClass.SECURITY,
                metadata={"failure_class": "SCHEMA_INVALID", "reason": str(exc)},
            )
            raise
        except ModelRoutingDenied:
            raise
        except Exception as exc:
            self._append(
                "MODEL_REGISTRY_REFRESH_FAILED", actor_id="registry-provider",
                event_class=EventClass.SECURITY,
                metadata={"failure_class": type(exc).__name__},
            )
            log.warning("Live registry unavailable: %s", type(exc).__name__)
            if self._cache_is_fresh():
                return False
            raise ModelRoutingDenied("no live registry and no fresh verified SCAR cache") from exc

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
            raise ModelRoutingDenied("model_fixer health state is unavailable") from exc

    def _resolve(self, model_id: str) -> Any:
        if not self._cache_is_fresh() or self._registry is None:
            raise ModelRoutingDenied("model registry missing or older than 24 hours")
        for model in self._registry.models:
            if model.model_id == model_id:
                if model.status != "ready" or self._model_failed(model.model_id):
                    raise ModelRoutingDenied(f"model {model_id!r} is not eligible")
                return model
        raise ModelRoutingDenied(f"model_id {model_id!r} is not advertised")

    def _authorize(self, request: Mapping[str, Any], model_id: str) -> None:
        if self._authorization_verifier is None:
            raise ModelRoutingDenied("Sovereignty-AI-Gate authorization verifier is not configured")
        actor_id, approval_id, scope = (
            request.get("actor_id"), request.get("approval_id"), request.get("scope")
        )
        if any(not isinstance(value, str) or not value.strip()
               for value in (actor_id, approval_id, scope)):
            raise ModelRoutingDenied("actor_id, approval_id, and scope are mandatory")
        if scope != "model-routing":
            raise ModelRoutingDenied("request scope mismatch")
        try:
            decision = self._authorization_verifier(request, model_id)
        except Exception as exc:
            raise ModelRoutingDenied("Sovereignty-AI-Gate verification failed") from exc
        if not isinstance(decision, Mapping) or set(decision) != {"decision", "approval_id", "actor_id", "scope"}:
            raise ModelRoutingDenied("authorization receipt schema invalid")
        if (decision["decision"] != "ALLOW" or decision["approval_id"] != approval_id
                or decision["actor_id"] != actor_id or decision["scope"] != scope):
            raise ModelRoutingDenied("authorization receipt mismatch")
        self._append(
            "MODEL_ROUTE_AUTHORIZATION", actor_id=actor_id,
            event_class=EventClass.POLICY,
            metadata={"approval_id": approval_id, "scope": scope,
                      "model_id": model_id, "decision": "ALLOW"},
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
        first, second = receipt["layer1"], receipt["layer2"]
        for label, layer in (("layer1", first), ("layer2", second)):
            if not isinstance(layer, Mapping) or set(layer) != required:
                raise ModelRoutingDenied(f"{label} review schema invalid")
            if any(not isinstance(layer.get(k), str) or not layer[k].strip()
                   for k in ("reviewer_id", "verdict", "scope")):
                raise ModelRoutingDenied(f"{label} reviewer identity/verdict/scope invalid")
            if layer["scope"] != "model-routing" or layer["verdict"] != "ALLOW":
                raise ModelRoutingDenied(f"{label} review did not authorize this route")
            refs = layer["evidence_refs"]
            if not isinstance(refs, list) or not refs or any(
                not isinstance(ref, str) or not ref.strip() for ref in refs
            ) or not isinstance(layer["findings"], list):
                raise ModelRoutingDenied(f"{label} evidence/findings malformed")
        if first["reviewer_id"] == second["reviewer_id"]:
            raise ModelRoutingDenied("Layer 1 and Layer 2 reviewers must be independent")
        first_event = self._append(
            "REVIEW_LAYER1", actor_id=first["reviewer_id"], event_class=EventClass.AUDIT,
            metadata={"model_id": model_id, "verdict": first["verdict"],
                      "findings": first["findings"], "evidence_refs": first["evidence_refs"]},
        )
        first_hash = getattr(first_event, "event_hash", None)
        if not isinstance(first_hash, str) or not first_hash:
            raise ModelRoutingDenied("Layer 1 SCAR event hash unavailable")
        self._append(
            "REVIEW_LAYER2", actor_id=second["reviewer_id"], event_class=EventClass.AUDIT,
            metadata={"model_id": model_id, "verdict": second["verdict"],
                      "findings": second["findings"], "evidence_refs": second["evidence_refs"],
                      "layer1_event_hash": first_hash},
        )

    def select_model(self, request: Mapping[str, Any]) -> str:
        if not isinstance(request, Mapping):
            raise ModelRoutingDenied("request must be an object")
        if not self._cache_is_fresh() or self._registry is None:
            raise ModelRoutingDenied("no fresh verified model registry")
        requested = request.get("model_id")
        if requested is None and request.get("use_judge") is True:
            requested = request.get("judge_model_id")
        if requested is None:
            eligible = [
                model for model in self._registry.models
                if model.status == "ready" and not self._model_failed(model.model_id)
            ]
            if not eligible:
                raise ModelRoutingDenied("no eligible advertised model")
            def score(model: Any) -> tuple[float, str]:
                samples = list(self._model_latencies.get(model.model_id, ()))
                usage, errors = self._model_usage.get(model.model_id, 0), self._model_errors.get(model.model_id, 0)
                return (1.0 - (errors / usage if usage else 0.0)
                        - (sum(samples) / len(samples) if samples else 0.0) / 10000.0,
                        model.model_id)
            requested = max(eligible, key=score).model_id
        if not isinstance(requested, str) or not requested:
            raise ModelRoutingDenied("requested model_id is invalid")
        model = self._resolve(requested)
        self._authorize(request, model.model_id)
        self._review(request, model.model_id)
        self._append(
            "MODEL_RESOLVED", actor_id=model.model_id, event_class=EventClass.MODEL_REGISTRY,
            metadata={"model_id": model.model_id, "family": model.family,
                      "provider_id": model.provider_id, "version": model.version,
                      "version_status": model.version_status, "registry_id": self._registry.registry_id},
        )
        self._append(
            "MODEL_SELECTED", actor_id=model.model_id, event_class=EventClass.ROUTING,
            metadata={"model_id": model.model_id, "provider_id": model.provider_id,
                      "version": model.version, "version_status": model.version_status},
        )
        return model.model_id

    async def _on_ai_chat(self, event: dict) -> None:
        model_id = event.get("model_id")
        if isinstance(model_id, str) and model_id:
            self._model_usage[model_id] = self._model_usage.get(model_id, 0) + 1

    async def _on_ai_response(self, event: dict) -> None:
        model_id, latency = event.get("model_id"), event.get("latency_ms")
        if isinstance(model_id, str) and model_id and isinstance(latency, (int, float)):
            if math.isfinite(latency) and latency >= 0:
                self._model_latencies.setdefault(model_id, deque(maxlen=100)).append(float(latency))

    async def _on_model_error(self, event: dict) -> None:
        model_id = event.get("model_id")
        if not isinstance(model_id, str) or not model_id:
            raise ModelRoutingDenied("model_error requires exact model_id")
        self._model_errors[model_id] = self._model_errors.get(model_id, 0) + 1
        self._append(
            "MODEL_ERROR", actor_id=model_id, event_class=EventClass.SECURITY,
            metadata={"model_id": model_id, "error_code": str(event.get("error_code", "UNSPECIFIED"))},
        )
        if self._model_fixer is not None:
            try:
                self._model_fixer.mark_model_failed(model_id)
            except Exception as exc:
                raise ModelRoutingDenied("failed-model quarantine could not be recorded") from exc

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
            "contract_id": "SOVEREIGNTY-ONE:CONTRACT:AI-MODEL-WATCHER-REVIEW-OF-REVIEW:v1.1",
            "registry_available": self._registry is not None, "registry_fresh": fresh,
            "registry_id": self._registry.registry_id if self._registry else None,
            "registry_verified_at": self._registry_verified_at.isoformat() if self._registry_verified_at else None,
            "model_ids": [m.model_id for m in self._registry.models] if fresh and self._registry else [],
            "model_usage": dict(self._model_usage), "model_errors": dict(self._model_errors),
            "total_requests": sum(self._model_usage.values()),
            "total_errors": sum(self._model_errors.values()),
            "subscribed_channels": list(EVENT_CHANNELS) if self._started else [],
            "timestamp_utc": self._now().isoformat(),
        }
