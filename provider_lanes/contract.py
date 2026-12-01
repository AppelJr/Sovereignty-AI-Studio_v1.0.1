"""Federated provider-lane contract for Sovereignty AI.

Provider configuration is data, never authority. Every lane has a unique
provider identity, connector identity, credential reference, policy scope,
and capability boundary. Admission requires independent GateOne and policy
decisions plus durable, verifiable SCAR evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Callable, Mapping, Protocol

from sovereign.scar.ledger import EventClass


SCHEMA_VERSION = "1.0"
_PROVIDER_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
_CONNECTOR_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{1,95}$")
_SECRET_REF = re.compile(r"^(device-keychain|sovereign-secret)://[A-Za-z0-9._/-]{1,240}$")
_REQUIRED_DOCUMENT_KEYS = {"schema_version", "providers"}
_REQUIRED_LANE_KEYS = {
    "provider_id", "display_name", "connector_id", "identity_id",
    "credential_ref", "policy_scope", "jurisdiction", "capabilities",
    "resource_scopes", "model_ids", "enabled", "custom",
}


class ProviderLaneError(RuntimeError):
    """Base error for provider lane admission and contract failures."""


class ProviderLaneConfigurationError(ProviderLaneError, ValueError):
    """Raised when provider configuration is ambiguous or unsafe."""


class ProviderLaneDenied(ProviderLaneError):
    """Raised when a provider lane cannot be admitted safely."""


def _canonical_string(value: Any, field: str, pattern: re.Pattern[str] | None = None) -> str:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ProviderLaneConfigurationError(f"{field} must be a non-empty canonical string")
    if pattern is not None and pattern.fullmatch(value) is None:
        raise ProviderLaneConfigurationError(f"{field} has an invalid format")
    return value


def _string_list(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ProviderLaneConfigurationError(f"{field} must be an array")
    result = tuple(_canonical_string(item, field) for item in value)
    if len(result) != len(set(result)):
        raise ProviderLaneConfigurationError(f"{field} must not contain duplicates")
    return result


@dataclass(frozen=True)
class ProviderLane:
    provider_id: str
    display_name: str
    connector_id: str
    identity_id: str
    credential_ref: str
    policy_scope: str
    jurisdiction: str
    capabilities: tuple[str, ...]
    resource_scopes: tuple[str, ...]
    model_ids: tuple[str, ...]
    enabled: bool
    custom: bool

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ProviderLane":
        if not isinstance(value, Mapping):
            raise ProviderLaneConfigurationError("each provider lane must be an object")
        unknown = set(value) - _REQUIRED_LANE_KEYS
        missing = _REQUIRED_LANE_KEYS - set(value)
        if unknown or missing:
            raise ProviderLaneConfigurationError(
                f"provider lane fields invalid; missing={sorted(missing)}, unknown={sorted(unknown)}"
            )

        provider_id = _canonical_string(value["provider_id"], "provider_id", _PROVIDER_ID)
        connector_id = _canonical_string(value["connector_id"], "connector_id", _CONNECTOR_ID)
        identity_id = _canonical_string(value["identity_id"], "identity_id")
        credential_ref = _canonical_string(value["credential_ref"], "credential_ref", _SECRET_REF)
        policy_scope = _canonical_string(value["policy_scope"], "policy_scope")
        if not policy_scope.startswith(f"provider:{provider_id}:"):
            raise ProviderLaneConfigurationError("policy_scope must be namespaced to its provider_id")
        if not isinstance(value["enabled"], bool) or not isinstance(value["custom"], bool):
            raise ProviderLaneConfigurationError("enabled and custom must be booleans")
        if value["custom"] and not provider_id.startswith("custom-"):
            raise ProviderLaneConfigurationError("custom provider IDs must use the custom- prefix")
        if not value["custom"] and provider_id.startswith("custom-"):
            raise ProviderLaneConfigurationError("custom- provider IDs must set custom=true")

        return cls(
            provider_id=provider_id,
            display_name=_canonical_string(value["display_name"], "display_name"),
            connector_id=connector_id,
            identity_id=identity_id,
            credential_ref=credential_ref,
            policy_scope=policy_scope,
            jurisdiction=_canonical_string(value["jurisdiction"], "jurisdiction"),
            capabilities=_string_list(value["capabilities"], "capabilities"),
            resource_scopes=_string_list(value["resource_scopes"], "resource_scopes"),
            model_ids=_string_list(value["model_ids"], "model_ids"),
            enabled=value["enabled"],
            custom=value["custom"],
        )


class ProviderLaneRegistry:
    """Immutable, provider-neutral registry with no implicit default lane."""

    def __init__(self, lanes: tuple[ProviderLane, ...]) -> None:
        if not lanes:
            raise ProviderLaneConfigurationError("at least one provider lane must be configured")
        self._lanes = {lane.provider_id: lane for lane in lanes}
        if len(self._lanes) != len(lanes):
            raise ProviderLaneConfigurationError("duplicate provider_id values are forbidden")
        self._assert_unique("connector_id", (lane.connector_id for lane in lanes))
        self._assert_unique("identity_id", (lane.identity_id for lane in lanes))
        self._assert_unique("credential_ref", (lane.credential_ref for lane in lanes))

    @staticmethod
    def _assert_unique(field: str, values: Any) -> None:
        items = tuple(values)
        if len(items) != len(set(items)):
            raise ProviderLaneConfigurationError(f"provider lanes must not share {field}")

    @classmethod
    def parse(cls, document: Mapping[str, Any]) -> "ProviderLaneRegistry":
        if not isinstance(document, Mapping):
            raise ProviderLaneConfigurationError("provider registry must be an object")
        unknown = set(document) - _REQUIRED_DOCUMENT_KEYS
        missing = _REQUIRED_DOCUMENT_KEYS - set(document)
        if unknown or missing:
            raise ProviderLaneConfigurationError(
                f"registry fields invalid; missing={sorted(missing)}, unknown={sorted(unknown)}"
            )
        if document["schema_version"] != SCHEMA_VERSION:
            raise ProviderLaneConfigurationError("unsupported provider registry schema_version")
        raw_lanes = document["providers"]
        if not isinstance(raw_lanes, list) or not raw_lanes:
            raise ProviderLaneConfigurationError("providers must be a non-empty array")
        return cls(tuple(ProviderLane.from_mapping(item) for item in raw_lanes))

    def get(self, provider_id: str) -> ProviderLane:
        try:
            return self._lanes[provider_id]
        except KeyError as exc:
            raise ProviderLaneDenied("requested provider lane is not registered") from exc

    def enabled_provider_ids(self) -> tuple[str, ...]:
        return tuple(sorted(lane.provider_id for lane in self._lanes.values() if lane.enabled))

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "providers": [
                {
                    "provider_id": lane.provider_id,
                    "display_name": lane.display_name,
                    "connector_id": lane.connector_id,
                    "identity_id": lane.identity_id,
                    "credential_ref": lane.credential_ref,
                    "policy_scope": lane.policy_scope,
                    "jurisdiction": lane.jurisdiction,
                    "capabilities": list(lane.capabilities),
                    "resource_scopes": list(lane.resource_scopes),
                    "model_ids": list(lane.model_ids),
                    "enabled": lane.enabled,
                    "custom": lane.custom,
                }
                for lane in sorted(self._lanes.values(), key=lambda item: item.provider_id)
            ],
        }


class DurableSCAR(Protocol):
    durable: bool

    def record(self, *, kind: str, actor: str, payload: Mapping[str, Any],
               event_class: EventClass) -> Any: ...

    def verify_chain(self) -> bool: ...


AuthorizationVerifier = Callable[[Mapping[str, Any], ProviderLane, str], Mapping[str, Any]]
PolicyEvaluator = Callable[[Mapping[str, Any], ProviderLane, str], Mapping[str, Any]]


@dataclass(frozen=True)
class ProviderRouteAdmission:
    provider_id: str
    connector_id: str
    identity_id: str
    credential_ref: str
    model_id: str
    policy_id: str
    approval_id: str
    resource_scope: str


class ProviderLaneRouter:
    """Admit one explicitly selected provider lane; never silently fail over."""

    def __init__(
        self,
        registry: ProviderLaneRegistry,
        scar: DurableSCAR,
        authorization_verifier: AuthorizationVerifier,
        policy_evaluator: PolicyEvaluator,
    ) -> None:
        if registry is None or scar is None:
            raise ValueError("registry and SCAR are required")
        if not callable(authorization_verifier) or not callable(policy_evaluator):
            raise ValueError("GateOne authorization and policy evaluators are required")
        self._registry = registry
        self._scar = scar
        self._authorization_verifier = authorization_verifier
        self._policy_evaluator = policy_evaluator

    def admit(
        self,
        *,
        provider_id: str,
        model_id: str,
        resource_scope: str,
        request: Mapping[str, Any],
    ) -> ProviderRouteAdmission:
        if not isinstance(request, Mapping):
            raise ProviderLaneDenied("request envelope must be a mapping")
        lane = self._registry.get(provider_id)
        if not lane.enabled:
            raise ProviderLaneDenied("provider lane is disabled")
        if model_id not in lane.model_ids:
            raise ProviderLaneDenied("model is not explicitly assigned to this provider lane")
        if resource_scope not in lane.resource_scopes:
            raise ProviderLaneDenied("resource scope is outside this provider lane")
        actor_id, approval_id = request.get("actor_id"), request.get("approval_id")
        if any(not isinstance(item, str) or not item.strip() for item in (actor_id, approval_id)):
            raise ProviderLaneDenied("actor_id and approval_id are mandatory")
        if request.get("scope") != "provider-routing":
            raise ProviderLaneDenied("request scope must be provider-routing")
        if getattr(self._scar, "durable", False) is not True:
            raise ProviderLaneDenied("durable SCAR is not available; provider routing denied")
        try:
            if self._scar.verify_chain() is not True:
                raise ProviderLaneDenied("SCAR chain verification failed")
        except ProviderLaneDenied:
            raise
        except Exception as exc:
            raise ProviderLaneDenied("SCAR chain verification raised an error") from exc

        try:
            authorization = self._authorization_verifier(request, lane, model_id)
        except Exception as exc:
            raise ProviderLaneDenied("GateOne authorization verification failed") from exc
        auth_keys = {"decision", "approval_id", "actor_id", "scope", "provider_id", "model_id"}
        if not isinstance(authorization, Mapping) or set(authorization) != auth_keys:
            raise ProviderLaneDenied("GateOne authorization receipt schema invalid")
        if (
            authorization["decision"] != "ALLOW"
            or authorization["approval_id"] != approval_id
            or authorization["actor_id"] != actor_id
            or authorization["scope"] != "provider-routing"
            or authorization["provider_id"] != lane.provider_id
            or authorization["model_id"] != model_id
        ):
            raise ProviderLaneDenied("GateOne authorization does not bind this exact provider route")

        try:
            policy = self._policy_evaluator(request, lane, model_id)
        except Exception as exc:
            raise ProviderLaneDenied("provider policy evaluation failed") from exc
        policy_keys = {"decision", "policy_id", "provider_id", "policy_scope", "jurisdiction"}
        if not isinstance(policy, Mapping) or set(policy) != policy_keys:
            raise ProviderLaneDenied("policy decision schema invalid")
        if (
            policy["decision"] != "ALLOW"
            or not isinstance(policy["policy_id"], str) or not policy["policy_id"].strip()
            or policy["provider_id"] != lane.provider_id
            or policy["policy_scope"] != lane.policy_scope
            or policy["jurisdiction"] != lane.jurisdiction
        ):
            raise ProviderLaneDenied("policy decision does not bind this provider lane")

        payload = {
            "provider_id": lane.provider_id,
            "connector_id": lane.connector_id,
            "identity_id": lane.identity_id,
            "model_id": model_id,
            "policy_id": policy["policy_id"],
            "approval_id": approval_id,
            "resource_scope": resource_scope,
            "decision": "ALLOW",
        }
        try:
            receipt = self._scar.record(
                kind="PROVIDER_LANE_ROUTE_ADMITTED",
                actor=actor_id,
                payload=payload,
                event_class=EventClass.POLICY,
            )
            if not isinstance(getattr(receipt, "event_hash", None), str) or not receipt.event_hash:
                raise ProviderLaneDenied("SCAR returned no event integrity receipt")
            if self._scar.verify_chain() is not True:
                raise ProviderLaneDenied("SCAR chain verification failed after route admission")
        except ProviderLaneDenied:
            raise
        except Exception as exc:
            raise ProviderLaneDenied("SCAR could not durably record provider route admission") from exc

        return ProviderRouteAdmission(
            provider_id=lane.provider_id,
            connector_id=lane.connector_id,
            identity_id=lane.identity_id,
            credential_ref=lane.credential_ref,
            model_id=model_id,
            policy_id=policy["policy_id"],
            approval_id=approval_id,
            resource_scope=resource_scope,
        )
