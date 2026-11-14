"""Devcontainer mirror of the provider-first model catalog."""
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Union


@dataclass(frozen=True)
class ModelEntry:
    name: str
    display_name: str


CORE_GROK_MODELS: List[ModelEntry] = [
    ModelEntry("xai", "xAI provider; model IDs discovered live"),
]
MEDICAL_MODELS: List[ModelEntry] = [
    ModelEntry("sovereignty_ai", "Sovereignty AI medical profile"),
]
REGIONAL_MODELS: List[ModelEntry] = [
    ModelEntry("sovereignty_ai", "Sovereignty AI regional profile"),
]
SECURITY_MODELS: Dict[str, List[ModelEntry]] = {
    "Compliance": [ModelEntry("sovereignty_ai", "Sovereignty AI security profile")],
    "Cryptography": [
        ModelEntry("Argon2id", "Password hashing and key derivation"),
        ModelEntry("SHA3-512", "Cryptographic hash"),
        ModelEntry("XChaCha20-Poly1305", "Authenticated encryption"),
        ModelEntry("ML-DSA", "Post-quantum digital signature"),
        ModelEntry("ML-KEM", "Post-quantum key encapsulation"),
    ],
}
GPT_MODELS: Dict[str, List[ModelEntry]] = {
    "OpenAI": [ModelEntry("openai", "OpenAI provider; model IDs discovered live")],
}
DEVASSIST420_MODELS: List[ModelEntry] = [
    ModelEntry("devassist420", "DevAssist420 local model"),
]
SOVEREIGNTY_AI_PROVIDER_MODELS: List[ModelEntry] = [
    ModelEntry("sovereignty_ai", "Sovereignty AI provider"),
]


class ModelCategory(Enum):
    CORE_GROK = "Core Grok"
    MEDICAL = "Medical"
    SECURITY = "Security and Compliance"
    REGIONAL = "Regional / Legal"
    GPT = "GPT Series"
    DEVASSIST420 = "DevAssist420 Local Model"
    SOVEREIGNTY_AI_PROVIDER = "Sovereignty AI Provider"


CATEGORY_MODELS: Dict[ModelCategory, Union[List[ModelEntry], Dict[str, List[ModelEntry]]]] = {
    ModelCategory.CORE_GROK: CORE_GROK_MODELS,
    ModelCategory.MEDICAL: MEDICAL_MODELS,
    ModelCategory.SECURITY: SECURITY_MODELS,
    ModelCategory.REGIONAL: REGIONAL_MODELS,
    ModelCategory.GPT: GPT_MODELS,
    ModelCategory.DEVASSIST420: DEVASSIST420_MODELS,
    ModelCategory.SOVEREIGNTY_AI_PROVIDER: SOVEREIGNTY_AI_PROVIDER_MODELS,
}


def flatten_category_models() -> List[ModelEntry]:
    flat: List[ModelEntry] = []
    for models in CATEGORY_MODELS.values():
        if isinstance(models, dict):
            for sublist in models.values():
                flat.extend(sublist)
        else:
            flat.extend(models)
    return flat
