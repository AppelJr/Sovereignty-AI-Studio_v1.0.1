"""Provider-first model definitions.

This file intentionally contains provider aliases and policy profiles, not
version-pinned model IDs. Runtime model IDs come from provider catalogs.
"""
from dataclasses import dataclass
from typing import Dict, List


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

SOVEREIGN_MODELS: List[ModelEntry] = [
    ModelEntry("sovereignty_ai", "Sovereignty AI regional profile"),
]

SECURITY_MODELS: Dict[str, List[ModelEntry]] = {
    "Compliance": [
        ModelEntry("sovereignty_ai", "Sovereignty AI security profile"),
    ],
    "Cryptography": [
        ModelEntry("Argon2id", "Password hashing and key derivation"),
        ModelEntry("SHA3-512", "Cryptographic hash"),
        ModelEntry("XChaCha20-Poly1305", "Authenticated encryption"),
        ModelEntry("ML-DSA", "Post-quantum digital signature"),
        ModelEntry("ML-KEM", "Post-quantum key encapsulation"),
    ],
}

GPT_MODELS: Dict[str, List[ModelEntry]] = {
    "OpenAI": [
        ModelEntry("openai", "OpenAI provider; model IDs discovered live"),
    ],
}

DEVASSIST420_MODELS: List[ModelEntry] = [
    ModelEntry("devassist420", "DevAssist420 local model"),
]

SOVEREIGNTY_AI_PROVIDER_MODELS: List[ModelEntry] = [
    ModelEntry("sovereignty_ai", "Sovereignty AI provider"),
]
