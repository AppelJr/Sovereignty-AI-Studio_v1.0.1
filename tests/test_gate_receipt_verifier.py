from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone

import oqs
from blake3 import blake3

from backend.mcp.gate_receipt_verifier import GateOneReceiptVerifier, GateReceiptReplayStore


def _signed_receipt(sign, now, task_digest, *, identity_id="owner:device"):
    unsigned = {
        "schema_version": "sovereignty.gate.authorization.v2",
        "hash_algorithm": "BLAKE3-512",
        "signature_algorithm": "ML-DSA-87",
        "issuer": "gateone",
        "audiences": ["sovereignty-ai-gate", "devassist420", "sovereignty-ai-studio", "git-sovereign"],
        "task_id": "task-1",
        "task_digest": task_digest,
        "authorization_id": "approval-1",
        "allowed": True,
        "identity_id": identity_id,
        "capability_id": "cap-workspace-read",
        "scopes": ["workspace_read"],
        "policy_hash": "policy-v1",
        "provenance_sequence": 12,
        "issued_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=2)).isoformat(),
    }
    canonical = json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    digest = blake3(canonical).hexdigest(length=64)
    return {
        **unsigned,
        "digest": digest,
        "signature_b64": base64.b64encode(sign(bytes.fromhex(digest))).decode("ascii"),
    }


def test_gateone_v2_receipt_is_verified_once_for_studio_audience(tmp_path):
    now = datetime.now(timezone.utc)
    task_digest = "a" * 128
    with oqs.Signature("ML-DSA-87") as signer:
        public_key = signer.generate_keypair()
        receipt = _signed_receipt(signer.sign, now, task_digest)
        verifier = GateOneReceiptVerifier(
            public_key_b64=base64.b64encode(public_key).decode("ascii"),
            owner_identity="owner:device",
            expected_audience="sovereignty-ai-studio",
            replay_store=GateReceiptReplayStore(tmp_path / "gate-replay.sqlite3"),
        )
        verified = verifier.verify(
            receipt,
            task_id="task-1",
            task_digest=task_digest,
            capability_id="cap-workspace-read",
            capability="workspace_read",
        )
        assert verified is not None
        assert verified.authorization_id == "approval-1"
        assert verified.identity_id == "owner:device"
        assert verified.task_digest == task_digest
        assert verified.provenance_sequence == 12
        assert verified.digest == receipt["digest"]
        assert verifier.verify(
            receipt,
            task_id="task-1",
            task_digest=task_digest,
            capability_id="cap-workspace-read",
            capability="workspace_read",
        ) is None


def test_gateone_v2_receipt_rejects_wrong_task_digest_identity_scope_and_tampering(tmp_path):
    now = datetime.now(timezone.utc)
    task_digest = "a" * 128
    with oqs.Signature("ML-DSA-87") as signer:
        public_key = signer.generate_keypair()
        verifier = GateOneReceiptVerifier(
            public_key_b64=base64.b64encode(public_key).decode("ascii"),
            owner_identity="owner:device",
            expected_audience="sovereignty-ai-studio",
            replay_store=GateReceiptReplayStore(tmp_path / "replay.sqlite3"),
        )
        receipt = _signed_receipt(signer.sign, now, task_digest)
        assert verifier.verify(
            receipt, task_id="other-task", task_digest=task_digest,
            capability_id="cap-workspace-read", capability="workspace_read"
        ) is None
        assert verifier.verify(
            receipt, task_id="task-1", task_digest="b" * 128,
            capability_id="cap-workspace-read", capability="workspace_read"
        ) is None
        assert verifier.verify(
            receipt, task_id="task-1", task_digest=task_digest,
            capability_id="cap-workspace-write", capability="workspace_read"
        ) is None
        wrong_identity = _signed_receipt(signer.sign, now, task_digest, identity_id="owner:other")
        assert verifier.verify(
            wrong_identity, task_id="task-1", task_digest=task_digest,
            capability_id="cap-workspace-read", capability="workspace_read"
        ) is None
        wrong_scope = dict(receipt, scopes=["workspace_write"])
        assert verifier.verify(
            wrong_scope, task_id="task-1", task_digest=task_digest,
            capability_id="cap-workspace-read", capability="workspace_read"
        ) is None
        tampered = dict(receipt, policy_hash="policy-admin")
        assert verifier.verify(
            tampered, task_id="task-1", task_digest=task_digest,
            capability_id="cap-workspace-read", capability="workspace_read"
        ) is None


def test_gateone_v2_receipt_rejects_expired_receipt(tmp_path):
    now = datetime.now(timezone.utc)
    task_digest = "a" * 128
    with oqs.Signature("ML-DSA-87") as signer:
        public_key = signer.generate_keypair()
        receipt = _signed_receipt(signer.sign, now - timedelta(minutes=10), task_digest)
        verifier = GateOneReceiptVerifier(
            public_key_b64=base64.b64encode(public_key).decode("ascii"),
            owner_identity="owner:device",
            replay_store=GateReceiptReplayStore(tmp_path / "expired.sqlite3"),
        )
        assert verifier.verify(
            receipt, task_id="task-1", task_digest=task_digest,
            capability_id="cap-workspace-read", capability="workspace_read"
        ) is None
