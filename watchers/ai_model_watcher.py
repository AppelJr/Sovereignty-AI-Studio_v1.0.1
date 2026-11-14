"""Provider-aware model watcher with live catalog discovery.

Model IDs are never guessed or hard-coded here. Provider adapters are the
source of truth: adapters expose list_models() and, when multiple models are
available, an explicit default_model (or default_model_for_task(task)).
Every selection and observed response reports both provider and exact model ID.

DevAssist420 is the device-local model participant. Sovereignty AI is the
sovereign API provider. Neither component is an authorization authority.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

log = logging.getLogger("watchers.ai_model")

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


class AIModelWatcher:
    """Observe model usage and select only models advertised by live adapters."""

    def __init__(
        self,
        bus,
        model_fixer=None,
        *,
        provider_adapters: Mapping[str, Any] | None = None,
        provider_order: tuple[str, ...] | None = None,
        judge_provider: str | None = None,
        network_authorizer: Callable[[str], Any] | None = None,
        latency_window: int = 100,
    ) -> None:
        self._bus = bus
        self._model_fixer = model_fixer
        self._network_authorizer = network_authorizer
        self._provider_adapters = {
            _normalise_provider(key): value
            for key, value in (provider_adapters or {}).items()
        }
        configured_order = provider_order or tuple(
            item.strip()
            for item in os.getenv(
                "SOVEREIGN_MODEL_PROVIDER_ORDER",
                "sovereignty_ai,xai,anthropic,openai",
            ).split(",")
            if item.strip()
        )
        self._provider_order = tuple(dict.fromkeys(
            _normalise_provider(item) for item in configured_order
        ))
        self._judge_provider = _normalise_provider(
            judge_provider or os.getenv("SOVEREIGN_JUDGE_PROVIDER", "sovereignty_ai")
        )
        if latency_window < 1 or latency_window > 1000:
            raise ValueError("latency_window must be between 1 and 1000")
        self._latency_window = latency_window

        self._model_usage: dict[str, int] = defaultdict(int)
        self._model_errors: dict[str, int] = defaultdict(int)
        self._model_latencies: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=self._latency_window)
        )
        self._catalog: dict[str, dict[str, Any]] = {}
        self._catalog_refreshed_at: str | None = None
        self._last_observed: dict[str, Any] | None = None
        self._last_selected: dict[str, Any] | None = None
        self._started = False

    @staticmethod
    def _key(provider: str, model_id: str) -> str:
        return f"{_normalise_provider(provider)}:{model_id}"

    async def start(self) -> None:
        """Subscribe once and refresh configured catalogs under provider policy."""
        if self._started:
            return
        self._bus.subscribe("ai_chat", self._on_ai_chat)
        self._bus.subscribe("ai_response", self._on_ai_response)
        self._bus.subscribe("model_error", self._on_model_error)
        self._bus.subscribe("model_catalog_updated", self._on_model_catalog_updated)
        self._started = True
        if self._provider_adapters:
            snapshot = await self.refresh_catalog()
            log.info(
                "AIModelWatcher catalog refreshed providers=%d errors=%d",
                len(snapshot["providers"]),
                len(snapshot["errors"]),
            )
        log.info("AIModelWatcher started; providers=%s", self._provider_order)

    async def stop(self) -> None:
        """Unsubscribe idempotently."""
        if not self._started:
            return
        self._bus.unsubscribe("ai_chat", self._on_ai_chat)
        self._bus.unsubscribe("ai_response", self._on_ai_response)
        self._bus.unsubscribe("model_error", self._on_model_error)
        self._bus.unsubscribe("model_catalog_updated", self._on_model_catalog_updated)
        self._started = False
        log.info("AIModelWatcher stopped")

    async def refresh_catalog(self) -> dict[str, Any]:
        """Refresh provider catalogs without guessing model IDs.

        Network-requiring adapters are skipped unless the injected Gate
        network_authorizer explicitly permits discovery for that provider.
        An adapter may expose async or synchronous list_models(). A provider
        with multiple models must explicitly advertise its default.
        """
        refreshed: dict[str, dict[str, Any]] = {}
        errors: dict[str, str] = {}
        for provider_id, adapter in self._provider_adapters.items():
            try:
                if getattr(adapter, "network_required", False) is True:
                    if self._network_authorizer is None:
                        errors[provider_id] = "network_not_authorized"
                        continue
                    authorized = self._network_authorizer(provider_id)
                    if asyncio.iscoroutine(authorized):
                        authorized = await authorized
                    if authorized is not True:
                        errors[provider_id] = "network_not_authorized"
                        continue

                listed = None
                list_method = getattr(adapter, "list_models", None)
                if callable(list_method):
                    listed = list_method()
                    if asyncio.iscoroutine(listed):
                        listed = await listed
                elif _valid_model_id(getattr(adapter, "model_id", None)):
                    listed = [{"id": adapter.model_id, "default": True}]

                default_model = getattr(adapter, "default_model", None)
                if callable(default_model):
                    default_model = default_model()
                    if asyncio.iscoroutine(default_model):
                        default_model = await default_model

                task_defaults = getattr(adapter, "default_model_for_task", None)
                models = self._normalise_catalog_items(listed)
                if not models:
                    raise ModelSelectionUnavailable("adapter advertised no models")

                if not _valid_model_id(default_model):
                    defaults = [item["id"] for item in models if item.get("default") is True]
                    if len(defaults) == 1:
                        default_model = defaults[0]
                    elif len(models) == 1:
                        default_model = models[0]["id"]
                    else:
                        default_model = None

                if default_model is not None and default_model not in {
                    item["id"] for item in models
                }:
                    raise ModelSelectionUnavailable(
                        "adapter default_model is not present in its advertised catalog"
                    )

                refreshed[provider_id] = {
                    "provider_id": provider_id,
                    "provider_name": _PROVIDER_LABELS.get(provider_id, provider_id),
                    "models": models,
                    "default_model": default_model,
                    "default_model_for_task": task_defaults if callable(task_defaults) else None,
                    "refreshed_at": _utc_now(),
                    "source": "provider_adapter",
                }
            except Exception as exc:
                errors[provider_id] = type(exc).__name__
                log.warning("Model catalog refresh failed provider=%s error=%s",
                            provider_id, type(exc).__name__)

        self._catalog = refreshed
        self._catalog_refreshed_at = _utc_now()
        return {
            "providers": {
                key: {
                    "provider_name": value["provider_name"],
                    "model_ids": [item["id"] for item in value["models"]],
                    "models": [dict(item) for item in value["models"]],
                    "default_model": value["default_model"],
                    "source": value["source"],
                }
                for key, value in refreshed.items()
            },
            "errors": errors,
            "refreshed_at": self._catalog_refreshed_at,
        }

    @staticmethod
    def _normalise_catalog_items(items: Any) -> list[dict[str, Any]]:
        if isinstance(items, Mapping):
            items = items.get("data", items.get("models"))
        if not isinstance(items, (list, tuple)):
            return []
        result = []
        seen = set()
        for item in items:
            record = {"id": item} if isinstance(item, str) else item
            if not isinstance(record, Mapping):
                continue
            model_id = record.get("id") or record.get("model_id")
            if not _valid_model_id(model_id) or model_id in seen:
                continue
            seen.add(model_id)
            capabilities = record.get("capabilities", [])
            aliases = record.get("aliases", [])
            item = {
                "id": model_id,
                "default": record.get("default") is True,
                "capabilities": list(capabilities) if isinstance(capabilities, (list, tuple)) else [],
                "status": str(record.get("status", "available")).lower(),
            }
            for field in ("display_name", "version", "created_at", "fingerprint", "shutdown_date"):
                value = record.get(field)
                if isinstance(value, str) and value:
                    item[field] = value
            created = record.get("created")
            if isinstance(created, int) and not isinstance(created, bool):
                item["created"] = created
            if isinstance(aliases, (list, tuple)):
                item["aliases"] = [alias for alias in aliases if isinstance(alias, str)]
            result.append(item)
        return [item for item in result if item["status"] in {"available", "active", "ready"}]

    async def _on_model_catalog_updated(self, event: dict) -> None:
        """Accept a provider-published catalog only when it contains explicit IDs."""
        provider = _normalise_provider(event.get("provider_id") or event.get("provider"))
        models = self._normalise_catalog_items(event.get("models"))
        if not provider or not models:
            log.warning("Ignoring malformed model_catalog_updated event")
            return
        default_model = event.get("default_model")
        if default_model is not None and default_model not in {m["id"] for m in models}:
            log.warning("Ignoring catalog with non-member default model provider=%s", provider)
            return
        self._catalog[provider] = {
            "provider_id": provider,
            "provider_name": _PROVIDER_LABELS.get(provider, provider),
            "models": models,
            "default_model": default_model,
            "default_model_for_task": None,
            "refreshed_at": _utc_now(),
            "source": "provider_event",
        }
        self._catalog_refreshed_at = _utc_now()

    def _event_identity(self, event: Mapping[str, Any]) -> tuple[str, str]:
        provider = _normalise_provider(
            event.get("provider_id") or event.get("provider") or event.get("connector")
        )
        model_id = event.get("model_id") or event.get("model")
        if not provider:
            # Legacy events may contain the stable provider label as agent.
            provider = _normalise_provider(event.get("agent"))
        if not _valid_model_id(model_id):
            model_id = "unreported"
        return provider or "unknown", model_id

    async def _on_ai_chat(self, event: dict) -> None:
        provider, model_id = self._event_identity(event)
        self._model_usage[self._key(provider, model_id)] += 1
        log.debug("AI request provider=%s model=%s", provider, model_id)

    async def _on_ai_response(self, event: dict) -> None:
        provider, model_id = self._event_identity(event)
        key = self._key(provider, model_id)
        latency = event.get("latency_ms")
        if isinstance(latency, (int, float)) and not isinstance(latency, bool):
            latency = float(latency)
            if math.isfinite(latency) and latency >= 0:
                self._model_latencies[key].append(latency)
        self._last_observed = {
            "provider_id": provider,
            "provider_name": _PROVIDER_LABELS.get(provider, provider),
            "model_id": model_id,
            "model_version": event.get("model_version") if isinstance(event.get("model_version"), str) else None,
            "model_fingerprint": event.get("model_fingerprint") if isinstance(event.get("model_fingerprint"), str) else None,
            "observed_at": _utc_now(),
            "source": "provider_response_event",
        }
        log.info("AI response provider=%s model=%s", provider, model_id)

    async def _on_model_error(self, event: dict) -> None:
        provider, model_id = self._event_identity(event)
        key = self._key(provider, model_id)
        self._model_errors[key] += 1
        log.warning("Model error provider=%s model=%s total=%d",
                    provider, model_id, self._model_errors[key])
        if self._model_fixer and model_id != "unreported":
            self._model_fixer.mark_model_failed(key)

    def select_route(self, request: Mapping[str, Any]) -> dict[str, Any]:
        """Return an explicit provider + provider-advertised model selection."""
        if not isinstance(request, Mapping):
            raise TypeError("request must be a mapping")
        use_judge = request.get("use_judge") is True
        requested_provider = _normalise_provider(
            request.get("provider_id") or request.get("provider")
        )
        requested_model = request.get("model_id") or request.get("model")

        if requested_model is not None and not _valid_model_id(requested_model):
            raise ValueError("requested model_id must be a non-empty string")

        provider_candidates = (
            [self._judge_provider] if use_judge else
            [requested_provider] if requested_provider else
            list(self._provider_order)
        )
        for provider_id in provider_candidates:
            entry = self._catalog.get(provider_id)
            if not entry:
                continue
            models = entry["models"]
            chosen = None
            if requested_model is not None:
                chosen = next((item for item in models if item["id"] == requested_model), None)
            elif use_judge:
                adapter = self._provider_adapters.get(provider_id)
                resolver = getattr(adapter, "default_model_for_task", None)
                if callable(resolver):
                    chosen_id = resolver("judge")
                    if asyncio.iscoroutine(chosen_id):
                        chosen_id.close()
                        raise ModelSelectionUnavailable(
                            "judge resolver must be synchronous; use advertised judge capabilities"
                        )
                    chosen = next((item for item in models if item["id"] == chosen_id), None)
                else:
                    chosen = next((item for item in models
                                   if "judge" in item["capabilities"]), None)
            else:
                default_id = entry.get("default_model")
                if default_id:
                    chosen = next((item for item in models if item["id"] == default_id), None)
                if chosen is None:
                    chosen = next((item for item in models if item["default"]), None)
                if chosen is None and len(models) == 1:
                    chosen = models[0]

            if chosen is None:
                continue
            if self._model_fixer and self._model_fixer.is_model_failed(self._key(provider_id, chosen["id"])):
                continue
            selected = {
                "provider_id": provider_id,
                "provider_name": entry["provider_name"],
                "model_id": chosen["id"],
                "model_metadata": {
                    key: value for key, value in chosen.items()
                    if key not in {"id", "default", "status"}
                },
                "model_source": entry["source"],
                "catalog_refreshed_at": entry["refreshed_at"],
                "selection_reason": "judge_policy" if use_judge else (
                    "explicit_request" if requested_model else "provider_default"
                ),
                "selected_at": _utc_now(),
            }
            self._last_selected = dict(selected)
            return selected
        raise ModelSelectionUnavailable(
            "No eligible provider-advertised model found; refresh provider catalogs or inspect provider policy"
        )

    async def select_route_async(self, request: Mapping[str, Any]) -> dict[str, Any]:
        """Refresh provider catalogs before selecting the currently advertised model."""
        await self.refresh_catalog()
        return self.select_route(request)

    def select_model(self, request: dict) -> str:
        """Backward-compatible model-only selector; prefer select_route() for provenance."""
        return self.select_route(request)["model_id"]

    def get_model_stats(self, model: str, provider: str | None = None) -> dict:
        """Return stats keyed by exact model ID and optional provider identity."""
        if provider is None:
            matches = [
                (key, value) for key, value in self._model_usage.items()
                if key.endswith(":" + model)
            ]
            usage = sum(value for _, value in matches)
            errors = sum(self._model_errors.get(key, 0) for key, _ in matches)
            latencies = [
                sample for key, samples in self._model_latencies.items()
                if key.endswith(":" + model) for sample in samples
            ]
        else:
            key = self._key(provider, model)
            usage = self._model_usage.get(key, 0)
            errors = self._model_errors.get(key, 0)
            latencies = list(self._model_latencies.get(key, ()))
        return {
            "usage_count": usage,
            "error_count": errors,
            "error_rate": errors / usage if usage else 0.0,
            "avg_latency_ms": sum(latencies) / len(latencies) if latencies else 0.0,
            "latency_samples": len(latencies),
        }

    def status(self) -> dict[str, Any]:
        """Expose exact provider/model identity and catalog provenance."""
        return {
            "providers": {
                key: {
                    "provider_name": entry["provider_name"],
                    "model_ids": [item["id"] for item in entry["models"]],
                    "models": [dict(item) for item in entry["models"]],
                    "default_model": entry["default_model"],
                    "source": entry["source"],
                    "refreshed_at": entry["refreshed_at"],
                }
                for key, entry in self._catalog.items()
            },
            "provider_order": list(self._provider_order),
            "judge_provider": self._judge_provider,
            "catalog_refreshed_at": self._catalog_refreshed_at,
            "last_selected": dict(self._last_selected) if self._last_selected else None,
            "last_observed": dict(self._last_observed) if self._last_observed else None,
            "model_usage": dict(self._model_usage),
            "model_errors": dict(self._model_errors),
            "total_requests": sum(self._model_usage.values()),
            "total_errors": sum(self._model_errors.values()),
        }
