"""Compatibility entry point for provider-first judge construction.

Model IDs are resolved by live provider catalogs. This module deliberately
contains no pinned model-version registry.
"""


def resolve_model_name(model: str) -> str:
    if not isinstance(model, str) or not model.strip():
        raise ValueError("model/provider alias must be a non-empty string")
    return model.strip()


def build_judge(**kwargs):
    from ai_core.model_selector import build_judge as build_provider

    model = kwargs.get("model")
    if model is not None:
        kwargs["model"] = resolve_model_name(model)
    return build_provider(**kwargs)
