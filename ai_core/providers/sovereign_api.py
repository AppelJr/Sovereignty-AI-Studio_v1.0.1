"""
Sovereignty AI Studio — Sovereign API Provider
Calls a self-hosted sovereign API endpoint. JWT-authenticated.
No external SaaS calls — your own infrastructure only.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class SovereignAPIProvider:
    """
    HTTP client for a self-hosted sovereign AI API endpoint.

    The endpoint must accept POST requests with JSON body:
        {"messages": [...], "max_tokens": int, "stream": bool}

    Authentication is via Bearer JWT from the SOVEREIGN_API_JWT env var.
    """

    name = "sovereignty_ai"
    network_required = True
    provider_id = "sovereignty_ai"

    def __init__(
        self,
        api_url: Optional[str] = None,
        jwt_token: Optional[str] = None,
        timeout: int = 60,
    ):
        self._api_url = (
            api_url
            or os.getenv("SOVEREIGN_API_URL", "http://localhost:9898/api/ai")
        ).rstrip("/")
        self._validate_api_url(self._api_url)
        self._jwt = jwt_token or os.getenv("SOVEREIGN_API_JWT", "")
        self._timeout = timeout

    @staticmethod
    def _validate_api_url(value: str) -> None:
        """Restrict this adapter to loopback and named private stack services."""
        try:
            parsed = urlsplit(value)
            host = (parsed.hostname or "").lower().rstrip(".")
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
        except ValueError as exc:
            raise ValueError("Invalid sovereign API URL") from exc
        allowed_hosts = {"localhost", "127.0.0.1", "::1"}
        if os.getenv("SOVEREIGN_API_ALLOW_INTERNAL_SERVICES") == "1":
            allowed_hosts.update({"backend", "node-bridge", "gateway"})
        allowed_ports = {80, 443, 8002, 9001, 9898, 9899}
        if (
            parsed.scheme not in {"http", "https"}
            or host not in allowed_hosts
            or port not in allowed_ports
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Sovereign API must use an approved loopback or internal service URL")

    def list_models(self) -> List[Dict[str, Any]]:
        """Discover the live model catalog from the local Sovereignty API.

        Expected response: OpenAI-compatible {"data": [{"id": "..."}]} or
        {"models": [{"id": "...", "default": true}]}. The endpoint must
        explicitly identify a default when it advertises multiple models.
        """
        headers = {"Accept": "application/json"}
        if self._jwt_token:
            headers["Authorization"] = f"Bearer {self._jwt_token}"
        req = urllib.request.Request(
            f"{self._api_url}/models",
            headers=headers,
            method="GET",
        )
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                req, timeout=self._timeout
            ) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError) as exc:
            raise RuntimeError("Sovereignty AI model discovery failed") from exc

        if not isinstance(body, dict):
            raise RuntimeError("Sovereignty AI model catalog response must be an object")
        models = body.get("data", body.get("models"))
        default_model = body.get("default_model")
        if not isinstance(models, list):
            raise RuntimeError("Sovereignty AI model catalog is missing data/models list")

        result: List[Dict[str, Any]] = []
        seen = set()
        for item in models:
            if isinstance(item, str):
                model_id, is_default, capabilities = item, False, []
            elif isinstance(item, dict):
                model_id = item.get("id") or item.get("model_id")
                is_default = item.get("default") is True
                capabilities = item.get("capabilities", [])
            else:
                continue
            if (
                not isinstance(model_id, str)
                or not model_id.strip()
                or len(model_id) > 256
                or any(ord(char) < 32 for char in model_id)
                or model_id in seen
            ):
                continue
            seen.add(model_id)
            result.append({
                "id": model_id,
                "display_name": item.get("name", model_id) if isinstance(item, dict) else model_id,
                "default": is_default or model_id == default_model,
                "version": item.get("version") if isinstance(item, dict) else None,
                "fingerprint": item.get("fingerprint") if isinstance(item, dict) else None,
                "aliases": item.get("aliases", []) if isinstance(item, dict) else [],
                "capabilities": capabilities if isinstance(capabilities, list) else [],
                "status": "available",
            })
        if not result:
            raise RuntimeError("Sovereignty AI returned no usable model IDs")
        return result

    def chat(
        self,
        messages: List[Dict[str, str]],
        *,
        context: Optional[Dict[str, str]] = None,
        max_tokens: int = 1200,
        stream: bool = False,
    ) -> str:
        """Send a chat request to the self-hosted sovereign API."""
        endpoint = f"{self._api_url}/chat"
        payload = {
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": False,  # streaming requires SSE — handle separately
            "context": context or {},
        }
        data = json.dumps(payload).encode("utf-8")
        headers: Dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self._jwt:
            headers["Authorization"] = f"Bearer {self._jwt}"

        req = urllib.request.Request(
            endpoint,
            data=data,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=self._timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(
                f"Sovereign API HTTP {exc.code}: {exc.read().decode()}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Sovereign API connection error ({self._api_url}): {exc.reason}"
            ) from exc

        return self._extract_text(body)

    def health(self) -> Dict[str, Any]:
        """Ping the /health endpoint of the sovereign API."""
        try:
            req = urllib.request.Request(
                f"{self._api_url}/health",
                method="GET",
            )
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as resp:
                ok = resp.status == 200
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "provider": "sovereign_api", "error": str(exc)}
        return {"ok": ok, "provider": "sovereign_api", "url": self._api_url}

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_text(body: Dict[str, Any]) -> str:
        """Extract the response text from common API response formats."""
        # OpenAI-compatible format
        choices = body.get("choices")
        if choices and isinstance(choices, list):
            msg = choices[0].get("message") or {}
            return msg.get("content", "").strip()

        # Simple {text: "..."} format
        if "text" in body:
            return str(body["text"]).strip()

        # {response: "..."} format
        if "response" in body:
            return str(body["response"]).strip()

        raise RuntimeError(
            f"Unrecognized sovereign API response format: {list(body.keys())}"
        )
