"""Compatibility judge entry point backed by provider-first model selection.

The provider adapter resolves the current model ID from its live catalog. No
Qwen or hard-coded release-version map is maintained in this module.
"""


def build_judge(**kwargs):
    from ai_core.model_selector import build_judge as build_provider

    return build_provider(**kwargs)
