from enum import Enum
from typing import Dict, List, Union

try:
    from src.models.model_Definitions import (
        ModelEntry,
        CORE_GROK_MODELS,
        MEDICAL_MODELS,
        SOVEREIGN_MODELS,
        SECURITY_MODELS,
        GPT_MODELS,
        DEVASSIST420_MODELS,
        SOVEREIGNTY_AI_PROVIDER_MODELS,
    )
except ImportError:
    from models.model_Definitions import (
        ModelEntry,
        CORE_GROK_MODELS,
        MEDICAL_MODELS,
        SOVEREIGN_MODELS,
        SECURITY_MODELS,
        GPT_MODELS,
        DEVASSIST420_MODELS,
        SOVEREIGNTY_AI_PROVIDER_MODELS,
    )

class ModelCategory(Enum):
    CORE_GROK = "Core Grok"
    MEDICAL = "Medical"
    SECURITY = "Security and Compliance"
    SOVEREIGN_AI = "Sovereign AI"
    EXPERIMENTAL = "Experimental"
    GPT = "GPT Series"
    DEVASSIST420 = "DevAssist420 Local Model"
    SOVEREIGNTY_AI_PROVIDER = "Sovereignty AI Provider"


CATEGORY_MODELS: Dict[ModelCategory, Union[List[ModelEntry], Dict[str, List[ModelEntry]]]] = {
    ModelCategory.CORE_GROK: CORE_GROK_MODELS,
    ModelCategory.MEDICAL: MEDICAL_MODELS,
    ModelCategory.SECURITY: SECURITY_MODELS,
    ModelCategory.SOVEREIGN_AI: SOVEREIGN_MODELS,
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