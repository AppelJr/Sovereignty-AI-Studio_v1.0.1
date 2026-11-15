"""
Sovereignty AI Studio — Sovereign Bridge (Python side)
Routes all AI requests through self-hosted providers only.
No external SaaS. No data leaves the infrastructure.
"""

from __future__ import annotations

import os
import time
import logging
from uuid import uuid4
from typing import Any, Dict, Generator, List, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Provider registry. Default order is local-only; API transport requires explicit configuration.
# ---------------------------------------------------------------------------
_DEFAULT_ORDER = os.getenv(
    "SOVEREIGN_PROVIDER_ORDER", "local_gguf"
).split(",")


class ProviderError(RuntimeError):
    """Raised when all providers fail."""


class SovereignBridge:
    """
    Abstract provider interface that routes AI requests to self-hosted models.

    Instantiate once per application and reuse across requests:

        bridge = SovereignBridge()
        response = bridge.chat([{"role": "user", "content": "Hello"}],
                               context={"userId": "u1", "orgId": "o1"})
    """

    def __init__(
        self,
        provider_order: Optional[List[str]] = None,
        *,
        sovereign_model_path: Optional[str] = None,
        sovereign_onnx_path: Optional[str] = None,
        sovereign_api_url: Optional[str] = None,
        watcher_adapter: Optional[Any] = None,
    ):
        self._order = provider_order or _DEFAULT_ORDER
        self._cfg = {
            "model_path": sovereign_model_path or os.getenv("SOVEREIGN_MODEL_PATH"),
            "onnx_path": sovereign_onnx_path or os.getenv("SOVEREIGN_ONNX_PATH"),
            "api_url": sovereign_api_url or os.getenv(
                "SOVEREIGN_API_URL", "http://localhost:9898/api/ai"
            ),
        }
        self._providers: Dict[str, Any] = {}
        self._watcher_adapter = watcher_adapter

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def chat(
        self,
        messages: List[Dict[str, str]],
        *,
        context: Optional[Dict[str, str]] = None,
        max_tokens: int = 1200,
        stream: bool = False,
    ) -> str | Generator[str, None, None]:
        """Execute one exact, watcher-authorized provider route; never fall through."""
        if self._watcher_adapter is None:
            raise ProviderError("MODEL_WATCHER_NOT_CONFIGURED")

        context = context or {}
        request_id = context.get("request_id") or uuid4().hex
        route_request: Dict[str, Any] = {
            key: context[key]
            for key in ("model_id", "judge_model_id", "actor_id", "approval_id", "scope")
            if key in context
        }
        route_request["use_judge"] = context.get("use_judge") == "true"
        route = self._watcher_adapter.select_route(route_request)
        model_id, provider_id = route["model_id"], route["provider_id"]
        self._watcher_adapter.before_inference(model_id, request_id)
        started = time.monotonic()

        try:
            provider = self._get_provider(provider_id)
            logger.info("Governed inference start provider_id=%s request_id=%s", provider_id, request_id)
            result = provider.chat(
                messages,
                context=context,
                max_tokens=max_tokens,
                stream=stream,
            )
        except Exception as exc:  # noqa: BLE001
            self._watcher_adapter.on_error(model_id, request_id, type(exc).__name__.upper())
            raise ProviderError("Governed provider inference failed; no fallback attempted") from exc

        if stream and hasattr(result, "__iter__") and not isinstance(result, (str, bytes)):
            return self._tracked_stream(result, model_id, request_id, started)

        self._watcher_adapter.after_response(
            model_id, request_id, (time.monotonic() - started) * 1000.0
        )
        return result

    def _tracked_stream(
        self, chunks: Generator[str, None, None], model_id: str,
        request_id: str, started: float,
    ) -> Generator[str, None, None]:
        """Record stream completion or a sanitized failure without storing chunks."""
        buffered: List[str] = []
        try:
            for chunk in chunks:
                buffered.append(chunk)
        except Exception as exc:  # noqa: BLE001
            self._watcher_adapter.on_error(model_id, request_id, type(exc).__name__.upper())
            raise
        # Do not release streamed output until the completion receipt is recorded.
        self._watcher_adapter.after_response(
            model_id, request_id, (time.monotonic() - started) * 1000.0
        )
        yield from buffered

    def health(self) -> Dict[str, Any]:
        """Return health status for all configured providers."""
        status: Dict[str, Any] = {}
        for name in self._order:
            name = name.strip()
            try:
                provider = self._get_provider(name)
                status[name] = provider.health()
            except Exception as exc:  # noqa: BLE001
                status[name] = {"ok": False, "error": str(exc)}
        return status

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_provider(self, name: str) -> Any:
        """Lazy-load and cache provider instances."""
        if name not in self._providers:
            self._providers[name] = self._load_provider(name)
        return self._providers[name]

    def _load_provider(self, name: str) -> Any:
        if name == "local_gguf":
            from ai_core.providers.local_inference import GGUFProvider

            return GGUFProvider(self._cfg["model_path"])
        if name == "local_onnx":
            from ai_core.providers.local_inference import ONNXProvider

            return ONNXProvider(self._cfg["onnx_path"])
        if name == "sovereign_api":
            from ai_core.providers.sovereign_api import SovereignAPIProvider

            return SovereignAPIProvider(self._cfg["api_url"])
        raise ValueError(f"Unknown sovereign provider: {name!r}")


# ---------------------------------------------------------------------------
# Usage tracking helper (thin wrapper — analytics module does the heavy lift)
# ---------------------------------------------------------------------------

def track_usage(
    user_id: str,
    org_id: str,
    tokens: int,
    provider: str,
    project_id: Optional[str] = None,
) -> None:
    """Record token usage — delegates to analytics.usage_tracker."""
    try:
        from analytics.usage_tracker import record_usage

        record_usage(
            user_id=user_id,
            org_id=org_id,
            tokens=tokens,
            provider=provider,
            project_id=project_id,
            ts=time.time(),
        )
    except ImportError:
        logger.debug("analytics.usage_tracker not available; skipping usage record")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Usage tracking failed: %s", exc)
