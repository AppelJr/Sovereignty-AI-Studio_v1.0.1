import json
from pathlib import Path


def test_provider_policy_allows_sovereignty_ai_and_disallows_qwen():
    policy_path = Path(__file__).resolve().parents[1] / "mcp_policy.json"
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    allowed = policy["provider_policy"]["allow"]

    assert "sovereignty_ai" in allowed
    assert "qwen" not in allowed
    assert policy["provider_policy"]["unknown_provider"] == "DENY"


def test_primary_model_catalog_uses_stable_provider_aliases():
    from src.models.model_Definitions import (
        CORE_GROK_MODELS,
        DEVASSIST420_MODELS,
        GPT_MODELS,
        SOVEREIGNTY_AI_PROVIDER_MODELS,
    )

    assert CORE_GROK_MODELS[0].name == "xai"
    assert DEVASSIST420_MODELS[0].name == "devassist420"
    assert SOVEREIGNTY_AI_PROVIDER_MODELS[0].name == "sovereignty_ai"
    assert GPT_MODELS["OpenAI"][0].name == "openai"
