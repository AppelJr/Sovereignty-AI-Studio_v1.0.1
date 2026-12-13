from __future__ import annotations

import hashlib
import hmac
from pathlib import Path

from backend.coordination.evidence_adapter import DurableSCARLedgerSink
from backend.coordination.execution_contracts import make_scar_event
from sovereign.scar.durable import DurableSCARLedger


class HmacRoot:
    """Test-only signing root; production must inject the owner ML-DSA root."""
    def __init__(self, key: bytes = b"test-only-durable-scar-sink") -> None:
        self.key = key

    def sign(self, payload: bytes) -> bytes:
        return hmac.new(self.key, payload, hashlib.sha512).digest()

    def verify(self, payload: bytes, signature: bytes) -> bool:
        return hmac.compare_digest(self.sign(payload), signature)


def test_durable_scar_sink_returns_signed_blake3_512_acknowledgment(tmp_path: Path):
    ledger = DurableSCARLedger(
        "dual-gate-release",
        "owner:device",
        HmacRoot(),
        tmp_path / "scar" / "events-v2.jsonl",
    )
    sink = DurableSCARLedgerSink(ledger)
    event = make_scar_event(
        task_id="task-1",
        event="OUTENV_RELEASE_AUTHORIZED",
        route="local",
        mode="offline",
        decision="ALLOW",
        policy_hash="policy-v1",
        receipt_hash="blake3-512:" + "b" * 128,
    )

    receipt = sink(event)

    assert receipt.event_type == "OUTENV_RELEASE_AUTHORIZED"
    assert receipt.task_id == "task-1"
    assert receipt.event_hash.startswith("blake3-512:")
    assert len(receipt.event_hash.split(":", 1)[1]) == 128
    assert receipt.signature
    assert receipt.sequence == 0
    assert ledger.verify_chain() is True


def test_durable_scar_sink_rejects_invalid_event_before_append(tmp_path: Path):
    ledger = DurableSCARLedger(
        "dual-gate-release",
        "owner:device",
        HmacRoot(),
        tmp_path / "scar" / "events-v2.jsonl",
    )
    sink = DurableSCARLedgerSink(ledger)
    try:
        sink({"event": "OUTENV_RELEASE_AUTHORIZED"})
    except ValueError as exc:
        assert "requires event, task_id" in str(exc)
    else:
        raise AssertionError("invalid evidence event was accepted")
    assert ledger.events == ()
