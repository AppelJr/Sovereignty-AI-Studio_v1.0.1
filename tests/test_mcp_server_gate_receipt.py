from __future__ import annotations

import base64
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import oqs
from blake3 import blake3

from backend.mcp.gate_receipt_verifier import GateOneReceiptVerifier, GateReceiptReplayStore
from backend.mcp.genesis_task_envelope_verifier import GenesisTaskEnvelopeVerifier
from mcp_server import SovereignMCPServer
from sovereign.scar.durable import DurableSCARLedger


class HmacRoot:
    """Test-only root. Production injects an ML-DSA/HSM root provider."""
    def __init__(self, key: bytes = b"test-only-scar-root") -> None:
        self.key = key

    def sign(self, payload: bytes) -> bytes:
        return hmac.new(self.key, payload, "sha512").digest()

    def verify(self, payload: bytes, signature: bytes) -> bool:
        return hmac.compare_digest(self.sign(payload), signature)


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def _signed_envelope(sign, now, payload):
    unsigned = {
        "schema_version": "sovereignty.genesis.task-envelope.v3",
        "hash_algorithm": "BLAKE3-512",
        "signature_algorithm": "ML-DSA-87",
        "envelope_id": "task-1",
        "ts": now.isoformat(),
        "actor": "owner:device",
        "intent": "workspace_read",
        "target": "sovereignty-mcp://workspace_read",
        "constraints": {
            "scope": ["workspace_read"],
            "payload_digest": blake3(_canonical(payload)).hexdigest(length=64),
            "expires_at": (now + timedelta(minutes=2)).isoformat(),
            "policy_epoch": "policy-v1",
        },
        "parent_hash": "0" * 128,
        "approval_id": "approval-1",
    }
    digest = blake3(_canonical(unsigned)).hexdigest(length=64)
    return {
        **unsigned,
        "signature_b64": base64.b64encode(sign(bytes.fromhex(digest))).decode("ascii"),
        "digest": digest,
    }


def _signed_receipt(sign, now, task_digest):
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
        "identity_id": "owner:device",
        "capability_id": "cap-workspace-read",
        "scopes": ["workspace_read"],
        "policy_hash": "policy-v1",
        "provenance_sequence": 12,
        "issued_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=2)).isoformat(),
    }
    digest = blake3(_canonical(unsigned)).hexdigest(length=64)
    return {
        **unsigned,
        "digest": digest,
        "signature_b64": base64.b64encode(sign(bytes.fromhex(digest))).decode("ascii"),
    }


def _server(tmp_path, owner_public_key, gate_public_key, scar, gate_verifier=None, genesis_verifier=None):
    owner_identity = "owner:device"
    return SovereignMCPServer(
        workspace=tmp_path / "workspace",
        mode="offline",
        gate_receipt_verifier=gate_verifier or GateOneReceiptVerifier(
            public_key_b64=base64.b64encode(gate_public_key).decode("ascii"),
            owner_identity=owner_identity,
            expected_audience="sovereignty-ai-studio",
            replay_store=GateReceiptReplayStore(tmp_path / "gate-replay.sqlite3"),
        ),
        genesis_envelope_verifier=genesis_verifier or GenesisTaskEnvelopeVerifier(
            public_key_b64=base64.b64encode(owner_public_key).decode("ascii"),
            owner_identity=owner_identity,
        ),
        owner_identity=owner_identity,
        scar_ledger=scar,
        require_gate_receipt=True,
        require_durable_scar=True,
    )


def _request(envelope, receipt, path="README.md", request_id=7):
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": {
            "name": "workspace_read",
            "arguments": {
                "path": path,
                "task_id": "task-1",
                "task_envelope": envelope,
                "gate_authorization": receipt,
            },
        },
    }


def test_mcp_workspace_read_requires_genesis_v3_gateone_v2_and_durable_scar(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("read-only evidence\n", encoding="utf-8")
    now = datetime.now(timezone.utc)
    payload = {"path": "README.md"}

    with oqs.Signature("ML-DSA-87") as owner_signer, oqs.Signature("ML-DSA-87") as gate_signer:
        owner_public_key = owner_signer.generate_keypair()
        gate_public_key = gate_signer.generate_keypair()
        envelope = _signed_envelope(owner_signer.sign, now, payload)
        receipt = _signed_receipt(gate_signer.sign, now, envelope["digest"])
        scar = DurableSCARLedger(
            "studio-mcp-test", "owner:device", HmacRoot(),
            tmp_path / "scar" / "mcp-scar-v2.jsonl",
        )
        server = _server(tmp_path, owner_public_key, gate_public_key, scar)
        response = server.handle(_request(envelope, receipt))
        assert response["result"]["isError"] is not True
        result = json.loads(response["result"]["content"][0]["text"])
        assert result["content"] == "read-only evidence\n"
        assert result["authorization"]["verified"] is True
        assert result["authorization"]["identity_id"] == "owner:device"
        assert result["authorization"]["task_digest"] == envelope["digest"]
        assert result["authorization"]["hash_algorithm"] == "BLAKE3-512"
        assert result["authorization"]["signature_algorithm"] == "ML-DSA-87"
        assert scar.verify_chain() is True
        assert len(scar.events) == 2

        replay = server.handle(_request(envelope, receipt, request_id=8))
        assert replay["result"]["isError"] is True
        assert "GateOne v2 receipt verification failed" in replay["result"]["content"][0]["text"]


def test_mcp_denies_payload_substitution_before_gateone_receipt_use(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("must not be read", encoding="utf-8")
    now = datetime.now(timezone.utc)
    payload = {"path": "README.md"}

    with oqs.Signature("ML-DSA-87") as owner_signer, oqs.Signature("ML-DSA-87") as gate_signer:
        owner_public_key = owner_signer.generate_keypair()
        gate_public_key = gate_signer.generate_keypair()
        envelope = _signed_envelope(owner_signer.sign, now, payload)
        receipt = _signed_receipt(gate_signer.sign, now, envelope["digest"])
        scar = DurableSCARLedger(
            "studio-mcp-test", "owner:device", HmacRoot(),
            tmp_path / "scar" / "mcp-scar-substitution.jsonl",
        )
        server = _server(tmp_path, owner_public_key, gate_public_key, scar)
        response = server.handle(_request(envelope, receipt, path="other.txt"))
        assert response["result"]["isError"] is True
        assert "Genesis task-envelope verification failed" in response["result"]["content"][0]["text"]
        assert scar.events == []


def test_mcp_denies_without_scar_root_without_consuming_receipt(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("must not be read", encoding="utf-8")
    now = datetime.now(timezone.utc)
    payload = {"path": "README.md"}

    with oqs.Signature("ML-DSA-87") as owner_signer, oqs.Signature("ML-DSA-87") as gate_signer:
        owner_public_key = owner_signer.generate_keypair()
        gate_public_key = gate_signer.generate_keypair()
        envelope = _signed_envelope(owner_signer.sign, now, payload)
        receipt = _signed_receipt(gate_signer.sign, now, envelope["digest"])
        gate_verifier = GateOneReceiptVerifier(
            public_key_b64=base64.b64encode(gate_public_key).decode("ascii"),
            owner_identity="owner:device",
            expected_audience="sovereignty-ai-studio",
            replay_store=GateReceiptReplayStore(tmp_path / "shared-replay.sqlite3"),
        )
        genesis_verifier = GenesisTaskEnvelopeVerifier(
            public_key_b64=base64.b64encode(owner_public_key).decode("ascii"),
            owner_identity="owner:device",
        )
        blocked_server = _server(
            tmp_path, owner_public_key, gate_public_key, None,
            gate_verifier=gate_verifier, genesis_verifier=genesis_verifier,
        )
        blocked = blocked_server.handle(_request(envelope, receipt, request_id=9))
        assert blocked["result"]["isError"] is True
        assert "durable SCAR root-of-trust provider unavailable" in blocked["result"]["content"][0]["text"]

        scar = DurableSCARLedger(
            "studio-mcp-test", "owner:device", HmacRoot(),
            tmp_path / "scar" / "mcp-scar-retry.jsonl",
        )
        ready_server = _server(
            tmp_path, owner_public_key, gate_public_key, scar,
            gate_verifier=gate_verifier, genesis_verifier=genesis_verifier,
        )
        accepted = ready_server.handle(_request(envelope, receipt, request_id=10))
        assert accepted["result"]["isError"] is not True
        assert scar.verify_chain() is True
