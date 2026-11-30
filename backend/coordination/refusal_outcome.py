"""Fail-closed refusal outcomes and capability-transfer boundary.

This module is deliberately adapter-driven. It does not provide a production
authorization service, durable idempotency database, or provider transport.
Those integrations must implement the Protocols below.

Security invariants:
* POLICY_BLOCK returns before every injected callback.
* Authorization binds request ID, destination, and the exact minimized payload.
* Grant authenticity is checked independently of dataclass construction.
* Idempotency claim is one atomic store operation; never read-then-write.
* An ambiguous transfer is UNKNOWN and is never automatically retried.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from typing import Any, Callable, Mapping, Protocol


class RefusalKind(str, Enum):
    CAPABILITY_GAP = "CAPABILITY_GAP"
    POLICY_BLOCK = "POLICY_BLOCK"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class Status(str, Enum):
    BLOCKED = "BLOCKED"
    INVALID_REQUEST = "INVALID_REQUEST"
    NO_AUTHORIZED_DESTINATION = "NO_AUTHORIZED_DESTINATION"
    MINIMIZATION_FAILED = "MINIMIZATION_FAILED"
    AUTHORIZATION_REQUIRED = "AUTHORIZATION_REQUIRED"
    AUTHORIZATION_ERROR = "AUTHORIZATION_ERROR"
    INVALID_GRANT = "INVALID_GRANT"
    IDEMPOTENCY_ERROR = "IDEMPOTENCY_ERROR"
    DUPLICATE_REQUEST = "DUPLICATE_REQUEST"
    TRANSFER_FAILED = "TRANSFER_FAILED"
    TRANSFER_OUTCOME_UNKNOWN = "TRANSFER_OUTCOME_UNKNOWN"
    TRANSFERRED = "TRANSFERRED"
    EVIDENCE_ROUTE_REQUIRED = "EVIDENCE_ROUTE_REQUIRED"
    EVIDENCE_ROUTE_SELECTED = "EVIDENCE_ROUTE_SELECTED"


class ReconciliationResult(str, Enum):
    CONFIRMED_TRANSFERRED = "CONFIRMED_TRANSFERRED"
    CONFIRMED_NOT_TRANSFERRED = "CONFIRMED_NOT_TRANSFERRED"
    UNRESOLVED = "UNRESOLVED"


@dataclass(frozen=True, slots=True)
class Grant:
    """Authorization claims; this object is not proof of authenticity."""

    request_id: str
    destination: str
    payload_sha256: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class IdempotencyKey:
    request_id: str
    destination: str
    payload_sha256: str


@dataclass(frozen=True, slots=True)
class RefusalOutcome:
    kind: RefusalKind
    status: Status
    message: str
    destination: str | None = None
    transfer_result: str | None = None


class IdempotencyStore(Protocol):
    """Durable store with an atomic unique-key claim operation."""

    def claim(self, key: IdempotencyKey) -> bool:
        """Atomically claim a key; False means it was already claimed."""
        ...

    def record_outcome(
        self, key: IdempotencyKey, status: Status, result: str | None = None
    ) -> None:
        """Durably record the outcome for an already claimed key."""
        ...


def is_aware(value: datetime) -> bool:
    """Return True only for datetimes with a usable UTC offset."""
    return value.tzinfo is not None and value.utcoffset() is not None


def _canonical_payload(payload: Mapping[str, Any]) -> bytes:
    """Serialize JSON-compatible payloads deterministically and strictly."""
    if not isinstance(payload, Mapping):
        raise TypeError("minimized payload must be a mapping")
    materialized = dict(payload)
    if any(not isinstance(key, str) for key in materialized):
        raise TypeError("payload object keys must be strings")
    return json.dumps(
        materialized,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _record_safely(
    store: IdempotencyStore,
    key: IdempotencyKey,
    status: Status,
    result: str | None = None,
) -> bool:
    try:
        store.record_outcome(key, status, result)
        return True
    except Exception:
        return False


def handle_refusal(
    *,
    kind: RefusalKind,
    request_id: str,
    task: str,
    context: Mapping[str, Any],
    registry: Mapping[str, str],
    task_class: str,
    required_capabilities: tuple[str, ...],
    policy_attributes: Mapping[str, str],
    minimize_context: Callable[
        [str, Mapping[str, Any]], Mapping[str, Any]
    ],
    authorize: Callable[[Mapping[str, Any]], Grant | None],
    verify_grant: Callable[[Grant], bool],
    idempotency_store: IdempotencyStore,
    transfer: Callable[[str, bytes, Grant], str],
    safe_alternative: str | None = None,
    evidence_route: str | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> RefusalOutcome:
    """Handle a refusal without allowing policy blocks or duplicate transfers."""
    # Identity validation is first and has no callback side effects.
    if not isinstance(request_id, str) or not request_id.strip():
        return RefusalOutcome(
            kind, Status.INVALID_REQUEST, "A non-empty request ID is required."
        )

    # Policy denial is terminal: no authorization, minimization, store, or transfer.
    if kind is RefusalKind.POLICY_BLOCK:
        return RefusalOutcome(
            kind,
            Status.BLOCKED,
            safe_alternative or "Blocked by policy; no transfer was made.",
        )

    if kind is RefusalKind.INSUFFICIENT_EVIDENCE:
        if not evidence_route or not evidence_route.strip():
            return RefusalOutcome(
                kind,
                Status.EVIDENCE_ROUTE_REQUIRED,
                "Evidence route required; no transfer was made.",
            )
        return RefusalOutcome(
            kind,
            Status.EVIDENCE_ROUTE_SELECTED,
            "Evidence route selected; execution has not occurred.",
            destination=evidence_route,
        )

    if kind is not RefusalKind.CAPABILITY_GAP:
        raise ValueError(f"Unhandled refusal kind: {kind!r}")

    destination = registry.get("required_capability")
    if not isinstance(destination, str) or not destination.strip():
        return RefusalOutcome(
            kind,
            Status.NO_AUTHORIZED_DESTINATION,
            "No authorized destination is registered.",
        )

    try:
        payload = _canonical_payload(minimize_context(task, context))
    except Exception:
        return RefusalOutcome(
            kind,
            Status.MINIMIZATION_FAILED,
            "Context minimization or canonicalization failed; no transfer was made.",
            destination=destination,
        )

    payload_hash = hashlib.sha256(payload).hexdigest()
    key = IdempotencyKey(request_id, destination, payload_hash)
    auth_envelope = {
        "request_id": request_id,
        "destination": destination,
        "payload_sha256": payload_hash,
        "task_class": task_class,
        "required_capabilities": tuple(required_capabilities),
        "policy_attributes": dict(policy_attributes),
    }

    try:
        grant = authorize(auth_envelope)
    except Exception:
        return RefusalOutcome(
            kind,
            Status.AUTHORIZATION_ERROR,
            "Authorization check failed; no transfer was made.",
            destination=destination,
        )

    if grant is None:
        return RefusalOutcome(
            kind,
            Status.AUTHORIZATION_REQUIRED,
            "Authorization denied; no transfer was made.",
            destination=destination,
        )

    current = now()
    if (
        not isinstance(grant, Grant)
        or grant.request_id != request_id
        or grant.destination != destination
        or grant.payload_sha256 != payload_hash
        or not isinstance(grant.expires_at, datetime)
        or not is_aware(grant.expires_at)
        or not isinstance(current, datetime)
        or not is_aware(current)
        or grant.expires_at <= current
    ):
        return RefusalOutcome(
            kind,
            Status.INVALID_GRANT,
            "Authorization grant claims or expiry are invalid; no transfer was made.",
            destination=destination,
        )

    try:
        authentic = verify_grant(grant)
    except Exception:
        return RefusalOutcome(
            kind,
            Status.AUTHORIZATION_ERROR,
            "Grant authenticity verification failed; no transfer was made.",
            destination=destination,
        )
    if authentic is not True:
        return RefusalOutcome(
            kind,
            Status.INVALID_GRANT,
            "Grant authenticity was not established; no transfer was made.",
            destination=destination,
        )

    # This must be a single atomic insert/claim protected by a unique constraint
    # or equivalent transactional primitive in the concrete store.
    try:
        claimed = idempotency_store.claim(key)
    except Exception:
        return RefusalOutcome(
            kind,
            Status.IDEMPOTENCY_ERROR,
            "Atomic idempotency claim failed; no transfer was attempted.",
            destination=destination,
        )
    if claimed is not True:
        return RefusalOutcome(
            kind,
            Status.DUPLICATE_REQUEST,
            "Request key is already claimed; no second transfer was issued.",
            destination=destination,
        )

    try:
        result = transfer(destination, payload, grant)
    except Exception as exc:
        # The adapter may assert no external side effect only when it can prove it.
        no_side_effect = getattr(exc, "no_side_effect", False) is True
        status = (
            Status.TRANSFER_FAILED
            if no_side_effect
            else Status.TRANSFER_OUTCOME_UNKNOWN
        )
        _record_safely(idempotency_store, key, status)
        message = (
            "Transfer failed before any external side effect was made."
            if no_side_effect
            else "Transfer outcome is unknown; reconcile with destination before retry."
        )
        return RefusalOutcome(kind, status, message, destination=destination)

    if not isinstance(result, str):
        _record_safely(
            idempotency_store, key, Status.TRANSFER_OUTCOME_UNKNOWN
        )
        return RefusalOutcome(
            kind,
            Status.TRANSFER_OUTCOME_UNKNOWN,
            "Transfer returned an invalid acknowledgment; reconcile before retry.",
            destination=destination,
        )

    if not _record_safely(
        idempotency_store, key, Status.TRANSFERRED, result
    ):
        return RefusalOutcome(
            kind,
            Status.TRANSFER_OUTCOME_UNKNOWN,
            "Transfer may have completed but durable outcome recording failed; reconcile before retry.",
            destination=destination,
        )

    return RefusalOutcome(
        kind,
        Status.TRANSFERRED,
        "Authorized minimized payload transferred.",
        destination=destination,
        transfer_result=result,
    )


def reconcile_unknown_transfer(
    *,
    key: IdempotencyKey,
    store: IdempotencyStore,
    reconcile: Callable[[IdempotencyKey], ReconciliationResult],
) -> ReconciliationResult:
    """Reconcile an UNKNOWN transfer; this function never retries the transfer."""
    result = reconcile(key)
    if result is ReconciliationResult.CONFIRMED_TRANSFERRED:
        store.record_outcome(key, Status.TRANSFERRED, "reconciled:confirmed")
    elif result is ReconciliationResult.CONFIRMED_NOT_TRANSFERRED:
        store.record_outcome(key, Status.TRANSFER_FAILED, "reconciled:no-side-effect")
    elif result is not ReconciliationResult.UNRESOLVED:
        raise ValueError(f"Unsupported reconciliation result: {result!r}")
    return result
