"""AI Router Agent — governed dispatch adapter.

All provider execution is delegated to the canonical AIRouter. This agent owns
only task admission/resource locking; it never calls provider HTTP endpoints.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

PROVIDER_OPENAI = "openai"
PROVIDER_ANTHROPIC = "anthropic"
PROVIDER_XAI = "xai"

_TASK_PROVIDER_MAP: Dict[str, str] = {
    "code": PROVIDER_OPENAI,
    "analysis": PROVIDER_ANTHROPIC,
    "search": PROVIDER_XAI,
    "creative": PROVIDER_ANTHROPIC,
    "reasoning": PROVIDER_XAI,
}
_DEFAULT_PROVIDER_ORDER = [PROVIDER_OPENAI, PROVIDER_ANTHROPIC, PROVIDER_XAI]


def _key_available(provider: str) -> bool:
    env_map = {
        PROVIDER_OPENAI: "OPENAI_API_KEY",
        PROVIDER_ANTHROPIC: "ANTHROPIC_API_KEY",
        PROVIDER_XAI: "XAI_API_KEY",
    }
    key = os.getenv(env_map.get(provider, ""), "")
    return bool(key)


def _select_provider(task_type: str) -> Optional[str]:
    """Choose a preferred configured provider; execution remains Gate-bound."""
    preferred = _TASK_PROVIDER_MAP.get(task_type)
    candidates = (
        [preferred] + [p for p in _DEFAULT_PROVIDER_ORDER if p != preferred]
        if preferred else _DEFAULT_PROVIDER_ORDER
    )
    for provider in candidates:
        if _key_available(provider):
            return provider
    return None


class AIRouterAgent:
    """Resource-lock adapter over the canonical Gate + SCAR governed router."""

    AGENT_ID = "ai_router"

    def __init__(self, judge: Any, governed_router: Any = None) -> None:
        self._judge = judge
        if governed_router is None:
            from app.services.ai_router import ai_router
            governed_router = ai_router
        if not callable(getattr(governed_router, "chat", None)):
            raise TypeError("canonical governed AIRouter.chat is required")
        self._router = governed_router

    @property
    def ready(self) -> bool:
        return bool(
            self._router.available_providers
            and getattr(self._router, "governance_ready", False)
        )

    async def route(self, task: Dict[str, Any]) -> Tuple[bool, Any]:
        """Execute only with a task-bound Gate proof through the canonical router."""
        if not isinstance(task, dict):
            return False, "Invalid task envelope"
        prompt = task.get("prompt")
        task_id = task.get("task_id")
        authorization_proof = task.get("authorization_proof")
        if not isinstance(prompt, str) or not prompt.strip():
            return False, "A non-empty prompt is required"
        if not isinstance(task_id, str) or not task_id.strip():
            return False, "Gate task_id is required; provider dispatch not attempted"
        if not isinstance(authorization_proof, str) or not authorization_proof.strip():
            return False, "Gate authorization_proof is required; provider dispatch not attempted"

        provider = task.get("preferred_provider") or _select_provider(str(task.get("task_type", "")))
        if not isinstance(provider, str) or provider not in self._router.available_providers:
            return False, "No configured provider lane is available"
        if not getattr(self._router, "governance_ready", False):
            return False, "Owner Gate, Council, Judge, and SCAR runtime are not bound"

        judge_task = {
            "task_id": task_id,
            "resource": provider,
            "action": "provider.generate",
        }
        approved, reason = await self._judge.approve_task(self.AGENT_ID, judge_task)
        if not approved:
            return False, f"Judge rejected task: {reason}"

        try:
            result = await self._router.chat(
                prompt=prompt,
                system=task.get("system", "You are a helpful sovereign AI assistant."),
                preferred_provider=provider,
                model=task.get("model"),
                max_tokens=task.get("max_tokens", 1024),
                temperature=task.get("temperature", 0.7),
                context=task.get("context", "general"),
                authorization_proof=authorization_proof,
                task_id=task_id,
            )
            return True, result
        except Exception as exc:
            logger.warning("Governed AI dispatch withheld: %s", type(exc).__name__)
            return False, f"Governed provider dispatch withheld: {type(exc).__name__}"
        finally:
            await self._judge.release_task(self.AGENT_ID, provider)
