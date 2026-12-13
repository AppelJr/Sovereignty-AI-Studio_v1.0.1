"""Fail-closed authorization boundary for the local MCP surface.

This module is deliberately independent of workspace execution.  MCP is
never allowed to manufacture an identity, capability grant, or authority.
The trusted local host must inject an authenticated session context.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

from sovereign.scar.durable import DurableSCARLedger
from sovereign.scar.ledger import EventClass, SCARActor


@dataclass(frozen=True, slots=True)
class IdentityContext:
    """Authenticated identity supplied by a trusted local authority."""

    identity_id: str
    authenticated: bool
    attestation: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class CapabilityRecord:
    """Capability granted by the authority plane, not by MCP."""

    capability_id: str
    active: bool = True
    grant_id: str = ""
    scope: str = ""


@dataclass(frozen=True, slots=True)
class OperationRequest:
    request_id: str
    identity: IdentityContext
    capability: CapabilityRecord
    operation: str
    mode: str
    workspace: str
    task_id: str = ""
    authorization_id: str = ""
    receipt_digest: str = ""

    @property
    def identity_id(self) -> str:
        return self.identity.identity_id

    @property
    def capability_id(self) -> str:
        return self.capability.capability_id


@dataclass(frozen=True, slots=True)
class AuthorizationDecision:
    request_id: str
    identity_id: str
    capability_id: str
    operation: str
    mode: str
    policy_version: str
    decision: str
    reason: str
    timestamp: str


class AuditRecorder:
    """Sanitized evidence sink; it never receives credentials or payloads."""

    def __init__(
        self,
        durable_ledger: DurableSCARLedger | None = None,
        *,
        require_durable: bool = False,
    ) -> None:
        self._events: list[dict[str, Any]] = []
        self._durable_ledger = durable_ledger
        self._require_durable = require_durable

    def _persist(
        self,
        event_type: str,
        *,
        actor: SCARActor,
        event_class: EventClass,
        capability_id: str,
        metadata: Mapping[str, Any],
    ) -> None:
        if self._require_durable and self._durable_ledger is None:
            raise RuntimeError("durable SCAR ledger is required")
        if self._durable_ledger is not None:
            self._durable_ledger.append_event(
                event_type,
                actor=actor,
                event_class=event_class,
                capability_id=capability_id,
                metadata=dict(metadata),
            )

    @property
    def events(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(dict(event) for event in self._events)

    def record(self, decision: AuthorizationDecision, request: OperationRequest | None = None) -> None:
        event = {
            "event": "MCP_AUTHORIZATION_DECISION",
            "request_id": decision.request_id,
            "identity_id": decision.identity_id,
            "capability_id": decision.capability_id,
            "capability_grant_id": request.capability.grant_id if request else "",
            "capability_scope": request.capability.scope if request else "",
            "operation": decision.operation,
            "mode": decision.mode,
            "policy_version": decision.policy_version,
            "decision": decision.decision,
            "reason": decision.reason,
            "timestamp": decision.timestamp,
            "task_id": request.task_id if request else "",
            "authorization_id": request.authorization_id if request else "",
            "receipt_digest": request.receipt_digest if request else "",
        }
        self._persist(
            "MCP_AUTHORIZATION_DECISION",
            actor=SCARActor.DEVICE,
            event_class=EventClass.SECURITY,
            capability_id=decision.capability_id,
            metadata=event,
        )
        self._events.append(event)

    def record_execution(self, *, request: OperationRequest, result: str) -> None:
        event = {
            "event": "MCP_EXECUTION_RESULT",
            "request_id": request.request_id,
            "identity_id": request.identity_id,
            "capability_id": request.capability_id,
            "operation": request.operation,
            "mode": request.mode,
            "result": result,
            "task_id": request.task_id,
            "authorization_id": request.authorization_id,
            "receipt_digest": request.receipt_digest,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self._persist(
            "MCP_EXECUTION_RESULT",
            actor=SCARActor.SYSTEM,
            event_class=EventClass.SYSTEM,
            capability_id=request.capability_id,
            metadata=event,
        )
        self._events.append(event)


class MCPAuthorityAdapter:
    """Authorize MCP operations before the bounded workspace executor runs."""

    def __init__(self, policy: Mapping[str, Any], audit: AuditRecorder | None = None) -> None:
        self.policy = policy
        self.audit = audit or AuditRecorder()

    def authorize(self, request: OperationRequest) -> AuthorizationDecision:
        timestamp = datetime.now(timezone.utc).isoformat()
        version = str(self.policy.get("version", "unknown"))
        capabilities = self.policy.get("capabilities", {})
        capability = capabilities.get(request.capability_id)

        if not request.request_id.strip():
            return self._finish(request, version, "DENY", "missing request id", timestamp)
        if not request.identity.authenticated or not request.identity.identity_id.strip():
            return self._finish(request, version, "DENY", "unauthenticated identity", timestamp)
        if not request.capability.active:
            return self._finish(request, version, "DENY", "inactive capability grant", timestamp)
        if request.capability.grant_id and request.capability.scope != request.capability_id:
            return self._finish(request, version, "DENY", "capability grant scope mismatch", timestamp)
        if not isinstance(capability, Mapping):
            return self._finish(request, version, "DENY", "unknown capability", timestamp)
        if request.mode not in set(capability.get("allowed_modes", ())):
            return self._finish(request, version, "DENY", "mode not permitted", timestamp)
        if bool(capability.get("mutation")):
            return self._finish(request, version, "DENY", "mutation disabled by MCP policy", timestamp)
        if bool(capability.get("requires_approval")):
            return self._finish(request, version, "DENY", "explicit owner approval required", timestamp)
        if capability.get("classification") == "authority":
            return self._finish(request, version, "DENY", "MCP cannot grant authority", timestamp)
        if not self._valid_attestation(request.identity.attestation):
            return self._finish(request, version, "DENY", "invalid local attestation", timestamp)
        return self._finish(request, version, "ALLOW", "capability permitted", timestamp)

    def _valid_attestation(self, attestation: Mapping[str, Any]) -> bool:
        requirements = self.policy.get("bridge_requirements", {})
        if not isinstance(requirements, Mapping) or not attestation:
            return False
        return all(attestation.get(key) == value for key, value in requirements.items())

    def _finish(
        self,
        request: OperationRequest,
        policy_version: str,
        decision: str,
        reason: str,
        timestamp: str,
    ) -> AuthorizationDecision:
        result = AuthorizationDecision(
            request.request_id,
            request.identity_id,
            request.capability_id,
            request.operation,
            request.mode,
            policy_version,
            decision,
            reason,
            timestamp,
        )
        try:
            self.audit.record(result, request)
        except Exception as error:
            # Evidence failure is a hard authorization failure.  Do not allow
            # execution to proceed when the required audit boundary is broken.
            return AuthorizationDecision(
                result.request_id,
                result.identity_id,
                result.capability_id,
                result.operation,
                result.mode,
                result.policy_version,
                "DENY",
                f"audit failure: {type(error).__name__}",
                result.timestamp,
            )
        return result
