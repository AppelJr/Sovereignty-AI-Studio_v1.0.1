"""Tests for independent federated provider lane admission."""
from __future__ import annotations

import unittest

from provider_lanes import (
    ProviderLaneConfigurationError,
    ProviderLaneDenied,
    ProviderLaneRegistry,
    ProviderLaneRouter,
)


def lane(provider_id: str = "openai", *, custom: bool = False) -> dict:
    return {
        "provider_id": provider_id,
        "display_name": provider_id.title(),
        "connector_id": f"{provider_id}.connector",
        "identity_id": f"identity:{provider_id}",
        "credential_ref": f"device-keychain://providers/{provider_id}/api-key",
        "policy_scope": f"provider:{provider_id}:inference",
        "jurisdiction": "US",
        "capabilities": ["chat"],
        "resource_scopes": ["inference:chat"],
        "model_ids": [f"{provider_id}-model-1"],
        "enabled": True,
        "custom": custom,
    }


class Receipt:
    event_hash = "test-receipt-hash"


class DurableSCAR:
    durable = True

    def __init__(self) -> None:
        self.events: list[dict] = []

    def verify_chain(self) -> bool:
        return True

    def record(self, *, kind: str, actor: str, payload: dict, event_class: object) -> Receipt:
        self.events.append({"kind": kind, "actor": actor, "payload": payload})
        return Receipt()


class ProviderLaneTests(unittest.TestCase):
    def setUp(self) -> None:
        self.document = {"schema_version": "1.0", "providers": [lane()]}
        self.registry = ProviderLaneRegistry.parse(self.document)
        self.scar = DurableSCAR()
        self.router = ProviderLaneRouter(
            self.registry,
            self.scar,
            lambda request, selected, model: {
                "decision": "ALLOW",
                "approval_id": request["approval_id"],
                "actor_id": request["actor_id"],
                "scope": "provider-routing",
                "provider_id": selected.provider_id,
                "model_id": model,
            },
            lambda request, selected, model: {
                "decision": "ALLOW",
                "policy_id": "policy:openai:inference:v1",
                "provider_id": selected.provider_id,
                "policy_scope": selected.policy_scope,
                "jurisdiction": selected.jurisdiction,
            },
        )
        self.request = {
            "actor_id": "owner:local",
            "approval_id": "approval:123",
            "scope": "provider-routing",
        }

    def test_admits_exact_authorized_route_and_records_scar(self) -> None:
        admitted = self.router.admit(
            provider_id="openai",
            model_id="openai-model-1",
            resource_scope="inference:chat",
            request=self.request,
        )
        self.assertEqual(admitted.provider_id, "openai")
        self.assertEqual(admitted.credential_ref, "device-keychain://providers/openai/api-key")
        self.assertEqual(len(self.scar.events), 1)
        self.assertEqual(self.scar.events[0]["kind"], "PROVIDER_LANE_ROUTE_ADMITTED")

    def test_rejects_shared_identity_connector_or_credential(self) -> None:
        second = lane("anthropic")
        second["identity_id"] = lane()["identity_id"]
        with self.assertRaises(ProviderLaneConfigurationError):
            ProviderLaneRegistry.parse({"schema_version": "1.0", "providers": [lane(), second]})

        second = lane("anthropic")
        second["credential_ref"] = lane()["credential_ref"]
        with self.assertRaises(ProviderLaneConfigurationError):
            ProviderLaneRegistry.parse({"schema_version": "1.0", "providers": [lane(), second]})

    def test_rejects_inline_credentials(self) -> None:
        unsafe = lane()
        unsafe["credential_ref"] = "sk-live-secret"
        with self.assertRaises(ProviderLaneConfigurationError):
            ProviderLaneRegistry.parse({"schema_version": "1.0", "providers": [unsafe]})

    def test_rejects_unknown_fields(self) -> None:
        unsafe = lane()
        unsafe["api_key"] = "must-not-be-here"
        with self.assertRaises(ProviderLaneConfigurationError):
            ProviderLaneRegistry.parse({"schema_version": "1.0", "providers": [unsafe]})

    def test_rejects_model_not_bound_to_lane(self) -> None:
        with self.assertRaises(ProviderLaneDenied):
            self.router.admit(
                provider_id="openai",
                model_id="anthropic-model-1",
                resource_scope="inference:chat",
                request=self.request,
            )

    def test_rejects_scope_escalation(self) -> None:
        with self.assertRaises(ProviderLaneDenied):
            self.router.admit(
                provider_id="openai",
                model_id="openai-model-1",
                resource_scope="repository:write",
                request=self.request,
            )

    def test_rejects_missing_durable_scar(self) -> None:
        self.scar.durable = False
        with self.assertRaises(ProviderLaneDenied):
            self.router.admit(
                provider_id="openai",
                model_id="openai-model-1",
                resource_scope="inference:chat",
                request=self.request,
            )

    def test_rejects_gateone_provider_substitution(self) -> None:
        self.router = ProviderLaneRouter(
            self.registry,
            self.scar,
            lambda request, selected, model: {
                "decision": "ALLOW",
                "approval_id": request["approval_id"],
                "actor_id": request["actor_id"],
                "scope": "provider-routing",
                "provider_id": "anthropic",
                "model_id": model,
            },
            lambda request, selected, model: {
                "decision": "ALLOW",
                "policy_id": "policy:openai:inference:v1",
                "provider_id": selected.provider_id,
                "policy_scope": selected.policy_scope,
                "jurisdiction": selected.jurisdiction,
            },
        )
        with self.assertRaises(ProviderLaneDenied):
            self.router.admit(
                provider_id="openai",
                model_id="openai-model-1",
                resource_scope="inference:chat",
                request=self.request,
            )

    def test_rejects_custom_provider_without_custom_prefix(self) -> None:
        unsafe = lane("custom-acme", custom=False)
        with self.assertRaises(ProviderLaneConfigurationError):
            ProviderLaneRegistry.parse({"schema_version": "1.0", "providers": [unsafe]})

    def test_custom_provider_uses_same_contract(self) -> None:
        custom = lane("custom-acme", custom=True)
        registry = ProviderLaneRegistry.parse({"schema_version": "1.0", "providers": [custom]})
        self.assertEqual(registry.get("custom-acme").policy_scope, "provider:custom-acme:inference")


if __name__ == "__main__":
    unittest.main()
