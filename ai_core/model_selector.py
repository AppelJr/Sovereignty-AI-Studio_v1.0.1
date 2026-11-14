"""Provider-first model selector.

This module stores stable provider/model aliases only. Concrete model IDs and
current defaults are discovered from provider adapters at runtime; no release
version is pinned here.
"""
from __future__ import annotations

import logging
from enum import Enum
from typing import Dict, List, Tuple

log = logging.getLogger(__name__)


class ModelCategory(Enum):
    """Provider lanes and policy profiles; not a pinned model-version list."""

    JUDGE = "Judge Provider"
    CORE_GROK = "xAI / Grok Provider"
    MEDICAL = "Sovereignty AI Medical Profile"
    SECURITY = "Sovereignty AI Security Profile"
    REGIONAL = "Sovereignty AI Regional Profile"
    EXPERIMENTAL = "Sovereignty AI Experimental Profile"
    GPT4 = "OpenAI / GPT Provider"
    GPT42 = "OpenAI / Codex Provider"
    GPT55 = "OpenAI / Advanced GPT Provider"
    CLAUDE = "Anthropic / Claude Provider"
    DEVASSIST420 = "DevAssist420 Local Model"
    SOVEREIGNTY_AI_PROVIDER = "Sovereignty AI Provider"


# Each entry is (display name, stable provider/model alias).
# Actual model IDs are supplied by the provider catalog at runtime.
CATEGORY_MODELS: Dict[ModelCategory, List[Tuple[str, str]]] = {
    ModelCategory.JUDGE: [
        ("Sovereignty AI Judge", "sovereignty_ai"),
    ],
    ModelCategory.CORE_GROK: [
        ("xAI / Grok Provider", "xai"),
    ],
    ModelCategory.MEDICAL: [
        ("Sovereignty AI Medical Profile", "sovereignty_ai"),
    ],
    ModelCategory.SECURITY: [
        ("Sovereignty AI Security Profile", "sovereignty_ai"),
    ],
    ModelCategory.REGIONAL: [
        ("Sovereignty AI Regional Profile", "sovereignty_ai"),
    ],
    ModelCategory.EXPERIMENTAL: [
        ("Sovereignty AI Experimental Profile", "sovereignty_ai"),
    ],
    ModelCategory.GPT4: [
        ("OpenAI / GPT Provider", "openai"),
    ],
    ModelCategory.GPT42: [
        ("OpenAI / Codex Provider", "openai"),
    ],
    ModelCategory.GPT55: [
        ("OpenAI / Advanced GPT Provider", "openai"),
    ],
    ModelCategory.CLAUDE: [
        ("Anthropic / Claude Provider", "anthropic"),
    ],
    ModelCategory.DEVASSIST420: [
        ("DevAssist420", "devassist420"),
    ],
    ModelCategory.SOVEREIGNTY_AI_PROVIDER: [
        ("Sovereignty AI Provider", "sovereignty_ai"),
    ],
}


def generate_model_map() -> Dict[str, str]:
    """Return stable aliases to provider IDs, never pinned model versions."""
    model_map = {
        display_name: alias
        for entries in CATEGORY_MODELS.values()
        for display_name, alias in entries
    }
    # Compatibility aliases resolve to a provider, not an obsolete model ID.
    model_map.update({
        "claude-opus": "anthropic",
        "claude-sonnet": "anthropic",
        "claude-haiku": "anthropic",
        "gpt": "openai",
        "gpt-codex": "openai",
        "super-grok-heavy-4-2": "xai",
        "super-grok-heavy-4-3": "xai",
    })
    return model_map


def get_category_for_model(model_id: str) -> ModelCategory | None:
    """Classify stable provider aliases or actual provider-returned model IDs."""
    if not isinstance(model_id, str) or not model_id.strip():
        return None
    value = model_id.strip().lower().replace("-", "_")
    if value in {"devassist420", "local_gguf"}:
        return ModelCategory.DEVASSIST420
    if value in {"sovereignty_ai", "sovereign_api"}:
        return ModelCategory.SOVEREIGNTY_AI_PROVIDER
    if value in {"anthropic", "claude"} or value.startswith("claude_"):
        return ModelCategory.CLAUDE
    if value in {"openai", "gpt"} or value.startswith("gpt_"):
        return ModelCategory.GPT4
    if value in {"xai", "grok"} or value.startswith("grok_"):
        return ModelCategory.CORE_GROK
    return None


def get_models_summary() -> Dict[str, List[str]]:
    """Return provider/profile aliases grouped by category."""
    return {
        category.value: [display_name for display_name, _alias in entries]
        for category, entries in CATEGORY_MODELS.items()
    }


def build_judge(**kwargs):
    """Build a provider adapter; live catalog selection chooses the model ID."""
    model = kwargs.pop("model", None)
    kwargs.pop("nproc", None)
    if not isinstance(model, str) or not model.strip():
        raise ValueError("model must be specified")

    model_map = generate_model_map()
    provider_id = model_map.get(model)
    if provider_id is None:
        category = get_category_for_model(model)
        if category is None:
            raise ValueError(f"Model/provider alias not found: {model}")
        provider_id = {
            ModelCategory.DEVASSIST420: "devassist420",
            ModelCategory.SOVEREIGNTY_AI_PROVIDER: "sovereignty_ai",
            ModelCategory.JUDGE: "sovereignty_ai",
            ModelCategory.CORE_GROK: "xai",
            ModelCategory.CLAUDE: "anthropic",
            ModelCategory.GPT4: "openai",
            ModelCategory.GPT42: "openai",
            ModelCategory.GPT55: "openai",
            ModelCategory.MEDICAL: "sovereignty_ai",
            ModelCategory.SECURITY: "sovereignty_ai",
            ModelCategory.REGIONAL: "sovereignty_ai",
            ModelCategory.EXPERIMENTAL: "sovereignty_ai",
        }[category]

    if provider_id == "devassist420":
        from ai_core.providers.devassist420_model import DevAssist420ModelAdapter
        model_path = kwargs.pop("model_path", None)
        if kwargs:
            raise TypeError("DevAssist420 adapter accepts model_path only")
        return DevAssist420ModelAdapter(model_path=model_path)

    if provider_id == "sovereignty_ai":
        from ai_core.providers.sovereign_api import SovereignAPIProvider
        return SovereignAPIProvider(**kwargs)

    if provider_id == "xai":
        from backend.app.services.providers.xai_provider import XAIProvider
        return XAIProvider(**kwargs)

    if provider_id == "anthropic":
        from backend.app.services.providers.anthropic_provider import AnthropicProvider
        return AnthropicProvider(**kwargs)

    if provider_id == "openai":
        from backend.app.services.providers.openai_provider import OpenAIProvider
        return OpenAIProvider(**kwargs)

    raise ValueError(f"Unsupported provider alias: {provider_id}")
