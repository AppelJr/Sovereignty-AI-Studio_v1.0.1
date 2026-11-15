"""Blocking adapter between the sovereign bridge and assistant-side model watcher."""
from __future__ import annotations

from typing import Any, Mapping

from watchers.ai_model_watcher import AIModelWatcher


class WatcherAdapter:
    """Require a verified model route and SCAR receipt before inference begins."""

    def __init__(self, watcher: AIModelWatcher) -> None:
        if not isinstance(watcher, AIModelWatcher):
            raise TypeError("watcher must be an AIModelWatcher")
        self._watcher = watcher

    def select_route(self, request: Mapping[str, Any]) -> dict[str, str]:
        model_id = self._watcher.select_model(request)
        return {
            "model_id": model_id,
            "provider_id": self._watcher.get_model_provider(model_id),
        }

    def before_inference(self, model_id: str, request_id: str) -> None:
        self._watcher.record_inference_started(model_id, request_id)

    def after_response(self, model_id: str, request_id: str, latency_ms: float) -> None:
        self._watcher.record_response_completed(model_id, request_id, latency_ms)

    def on_error(self, model_id: str, request_id: str, error_code: str) -> None:
        self._watcher.record_model_error(model_id, request_id, error_code)
