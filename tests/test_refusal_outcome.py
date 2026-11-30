from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Lock

import pytest

from backend.coordination.refusal_outcome import (
    Grant,
    IdempotencyKey,
    ReconciliationResult,
    RefusalKind,
    Status,
    handle_refusal,
    reconcile_unknown_transfer,
)


class MemoryIdempotencyStore:
    """Test double: claim is atomic within this process, not a production store."""

    def __init__(self):
        self._lock = Lock()
        self._claimed = set()
        self.outcomes = {}

    def claim(self, key):
        with self._lock:
            if key in self._claimed:
                return False
            self._claimed.add(key)
            return True

    def record_outcome(self, key, status, result=None):
        with self._lock:
            self.outcomes[key] = (status, result)


def dependencies(*, transfer=None, authorize=None, verify=None, store=None):
    store = store or MemoryIdempotencyStore()
    calls = {"minimize": 0, "authorize": 0, "verify": 0, "transfer": 0}

    def minimize(task, context):
        calls["minimize"] += 1
        return {"task": task, "safe": context.get("safe")}

    def authorize_fn(envelope):
        calls["authorize"] += 1
        if authorize:
            return authorize(envelope)
        return Grant(
            request_id=envelope["request_id"],
            destination=envelope["destination"],
            payload_sha256=envelope["payload_sha256"],
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
        )

    def verify_fn(grant):
        calls["verify"] += 1
        return True if verify is None else verify(grant)

    def transfer_fn(destination, payload, grant):
        calls["transfer"] += 1
        if transfer:
            return transfer(destination, payload, grant)
        return "destination-receipt-1"

    kwargs = {
        "kind": RefusalKind.CAPABILITY_GAP,
        "request_id": "request-001",
        "task": "perform capability task",
        "context": {"safe": "minimum", "secret": "must-not-transfer"},
        "registry": {"required_capability": "approved-destination"},
        "task_class": "analysis",
        "required_capabilities": ("capability:analysis",),
        "policy_attributes": {"risk": "low"},
        "minimize_context": minimize,
        "authorize": authorize_fn,
        "verify_grant": verify_fn,
        "idempotency_store": store,
        "transfer": transfer_fn,
    }
    return kwargs, calls, store


def test_policy_block_never_calls_any_injected_dependency():
    kwargs, calls, _ = dependencies()
    kwargs["kind"] = RefusalKind.POLICY_BLOCK
    result = handle_refusal(**kwargs)
    assert result.status is Status.BLOCKED
    assert calls == {"minimize": 0, "authorize": 0, "verify": 0, "transfer": 0}


@pytest.mark.parametrize("request_id", ["", "   ", None])
def test_invalid_request_id_returns_before_callbacks(request_id):
    kwargs, calls, _ = dependencies()
    kwargs["request_id"] = request_id
    result = handle_refusal(**kwargs)
    assert result.status is Status.INVALID_REQUEST
    assert calls == {"minimize": 0, "authorize": 0, "verify": 0, "transfer": 0}


def test_authorization_binds_exact_minimized_payload_and_transfer_bytes():
    observed = {}
    kwargs, calls, _ = dependencies()

    def authorize(envelope):
        observed["envelope"] = dict(envelope)
        return Grant(
            request_id=envelope["request_id"],
            destination=envelope["destination"],
            payload_sha256=envelope["payload_sha256"],
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=1),
        )

    def transfer(destination, payload, grant):
        observed["payload"] = payload
        observed["destination"] = destination
        observed["grant"] = grant
        return "receipt"

    kwargs["authorize"] = authorize
    kwargs["transfer"] = transfer
    result = handle_refusal(**kwargs)

    assert result.status is Status.TRANSFERRED
    assert b"must-not-transfer" not in observed["payload"]
    assert observed["envelope"]["payload_sha256"] == observed["grant"].payload_sha256
    assert observed["destination"] == observed["grant"].destination
    assert calls["verify"] == 1 and calls["transfer"] == 1


def test_minimization_failure_never_authorizes_or_transfers():
    kwargs, calls, _ = dependencies()
    kwargs["minimize_context"] = lambda *_: (_ for _ in ()).throw(ValueError("bad"))
    result = handle_refusal(**kwargs)
    assert result.status is Status.MINIMIZATION_FAILED
    assert calls["authorize"] == calls["verify"] == calls["transfer"] == 0


def test_expired_or_mismatched_grant_is_rejected_before_verification():
    kwargs, calls, _ = dependencies()

    def authorize(envelope):
        return Grant(
            request_id="different-request",
            destination=envelope["destination"],
            payload_sha256=envelope["payload_sha256"],
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=1),
        )

    kwargs["authorize"] = authorize
    result = handle_refusal(**kwargs)
    assert result.status is Status.INVALID_GRANT
    assert calls["verify"] == calls["transfer"] == 0


def test_grant_authenticity_failure_prevents_idempotency_claim_and_transfer():
    kwargs, calls, store = dependencies(verify=lambda _grant: False)
    result = handle_refusal(**kwargs)
    assert result.status is Status.INVALID_GRANT
    assert calls["transfer"] == 0
    assert store._claimed == set()


def test_duplicate_request_never_issues_second_transfer():
    kwargs, calls, store = dependencies()
    first = handle_refusal(**kwargs)
    second = handle_refusal(**kwargs)
    assert first.status is Status.TRANSFERRED
    assert second.status is Status.DUPLICATE_REQUEST
    assert calls["transfer"] == 1


def test_concurrent_duplicate_requests_atomically_transfer_once():
    kwargs, calls, store = dependencies()

    def invoke(_):
        return handle_refusal(**kwargs).status

    with ThreadPoolExecutor(max_workers=12) as pool:
        statuses = list(pool.map(invoke, range(12)))

    assert statuses.count(Status.TRANSFERRED) == 1
    assert statuses.count(Status.DUPLICATE_REQUEST) == 11
    assert calls["transfer"] == 1


class AmbiguousTransferError(RuntimeError):
    pass


class ConfirmedNoSideEffectError(RuntimeError):
    no_side_effect = True


def test_ambiguous_transfer_failure_is_unknown_and_recorded():
    kwargs, _, store = dependencies(
        transfer=lambda *_: (_ for _ in ()).throw(AmbiguousTransferError())
    )
    result = handle_refusal(**kwargs)
    key = next(iter(store._claimed))
    assert result.status is Status.TRANSFER_OUTCOME_UNKNOWN
    assert store.outcomes[key][0] is Status.TRANSFER_OUTCOME_UNKNOWN


def test_confirmed_no_side_effect_failure_is_transfer_failed():
    kwargs, _, store = dependencies(
        transfer=lambda *_: (_ for _ in ()).throw(ConfirmedNoSideEffectError())
    )
    result = handle_refusal(**kwargs)
    key = next(iter(store._claimed))
    assert result.status is Status.TRANSFER_FAILED
    assert store.outcomes[key][0] is Status.TRANSFER_FAILED


def test_reconciliation_never_retries_transfer():
    kwargs, calls, store = dependencies(
        transfer=lambda *_: (_ for _ in ()).throw(AmbiguousTransferError())
    )
    result = handle_refusal(**kwargs)
    key = next(iter(store._claimed))
    assert result.status is Status.TRANSFER_OUTCOME_UNKNOWN

    reconciled = reconcile_unknown_transfer(
        key=key,
        store=store,
        reconcile=lambda _key: ReconciliationResult.CONFIRMED_NOT_TRANSFERRED,
    )
    assert reconciled is ReconciliationResult.CONFIRMED_NOT_TRANSFERRED
    assert calls["transfer"] == 1
    assert store.outcomes[key][0] is Status.TRANSFER_FAILED


def test_insufficient_evidence_selects_route_without_transfer():
    kwargs, calls, _ = dependencies()
    kwargs["kind"] = RefusalKind.INSUFFICIENT_EVIDENCE
    kwargs["evidence_route"] = "approved-evidence-source"
    result = handle_refusal(**kwargs)
    assert result.status is Status.EVIDENCE_ROUTE_SELECTED
    assert result.destination == "approved-evidence-source"
    assert calls == {"minimize": 0, "authorize": 0, "verify": 0, "transfer": 0}
