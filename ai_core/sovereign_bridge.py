"""Sovereign inference bridge; all model routing is watcher-governed."""
from __future__ import annotations

import os
import time
import logging
from typing import Any, Dict, Generator, List, Optional

logger = logging.getLogger(__name__)
_DEFAULT_ORDER = os.getenv(
    "SOVEREIGN_PROVIDER_ORDER", "local_gguf,local_onnx,sovereign_api"
).split(",")


class ProviderError(RuntimeError):
    """Raised when governed provider routing cannot complete."""


class SovereignBridge:
    """Provider adapter; direct model selection and provider fallback are prohibited."""

    def __init__(
        self,
        provider_order: Optional[List[str]] = None,
        *,
        sovereign_model_path: Optional[str] = None,
        sovereign_onnx_path: Optional[str] = None,
        sovereign_api_url: Optional[str] = None,
        model_watcher: Any = None,
    ):
        self._order = [name.strip() for name in (provider_order or _DEFAULT_ORDER) if name.strip()]
        if not self._order:
            raise ValueError("at least one provider must be configured")
        self._cfg = {
            "model_path": sovereign_model_path or os.getenv("SOVEREIGN_MODEL_PATH"),
            "onnx_path": sovereign_onnx_path or os.getenv("SOVEREIGN_ONNX_PATH"),
            "api_url": sovereign_api_url or os.getenv(
                "SOVEREIGN_API_URL", "http://localhost:9898/api/ai"
            ),
        }
        self._providers: Dict[str, Any] = {}
        self._model_watcher = model_watcher

    def chat(
        self,
        messages: List[Dict[str, str]],
        *,
        context: Optional[Dict[str, str]] = None,
        max_tokens: int = 1200,
        stream: bool = False,
    ) -> str | Generator[str, None, None]:
        if self._model_watcher is None:
            raise ProviderError("MODEL_GOVERNANCE_NOT_CONFIGURED")
        governed_request = dict(context or {})
        try:
            model_id = self._model_watcher.select_model(governed_request)
            registry = self._model_watcher._registry
            advertisement = next(m for m in registry.models if m.model_id == model_id)
        except Exception as exc:
            raise ProviderError("MODEL_ROUTE_DENIED") from exc

        provider_name = advertisement.provider_id
        if provider_name not in self._order:
            raise ProviderError("ADVERTISED_PROVIDER_NOT_CONFIGURED")
        provider = self._get_provider(provider_name)
        governed_context = {
            **governed_request,
            "model_id": advertisement.model_id,
            "model_family": advertisement.family,
            "model_version": advertisement.version,
            "model_version_status": advertisement.version_status,
        }
        try:
            result = provider.chat(
                messages, context=governed_context, max_tokens=max_tokens, stream=stream
            )
        except Exception as exc:
            try:
                self._model_watcher._on_model_error({
                    "model_id": advertisement.model_id,
                    "error_code": type(exc).__name__,
                })
            except Exception as audit_exc:
                raise ProviderError("MODEL_FAILURE_AUDIT_FAILED") from audit_exc
            raise ProviderError("GOVERNED_PROVIDER_CALL_FAILED") from exc

        try:
            from sovereign.scar.ledger import EventClass
            self._model_watcher._append(
                "MODEL_INFERENCE_DISPATCHED",
                actor_id=advertisement.model_id,
                event_class=EventClass.AI_REQUEST,
                metadata={"model_id": advertisement.model_id, "provider_id": provider_name},
            )
        except Exception as exc:
            raise ProviderError("MODEL_DISPATCH_AUDIT_FAILED") from exc
        return result

    def health(self) -> Dict[str, Any]:
        status: Dict[str, Any] = {}
        for name in self._order:
            try:
                status[name] = self._get_provider(name).health()
            except Exception as exc:
                status[name] = {"ok": False, "error": type(exc).__name__}
        return status

    def _get_provider(self, name: str) -> Any:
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


def track_usage(
    user_id: str, org_id: str, tokens: int, provider: str,
    project_id: Optional[str] = None,
) -> None:
    try:
        from analytics.usage_tracker import record_usage
        record_usage(
            user_id=user_id, org_id=org_id, tokens=tokens, provider=provider,
            project_id=project_id, ts=time.time(),
        )
    except ImportError:
        logger.debug("analytics.usage_tracker not available; skipping usage record")
    except Exception as exc:
        logger.warning("Usage tracking failed: %s", exc)
