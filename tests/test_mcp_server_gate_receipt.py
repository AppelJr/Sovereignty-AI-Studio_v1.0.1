from __future__ import annotations

import base64
import json
import hmac
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from blake3 import blake3

from backend.mcp.gate_receipt_verifier import GateOneReceiptVerifier, GateReceiptReplayStore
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


def _signed_receipt(sign, now):
    unsigned = {
        "schema_version": "sovereignty.gate.authorization.v1",
        "hash_algorithm": "BLAKE3-512",
        "signature_algorithm": "ML-DSA-87",
        "issuer": "gateone",
        "audiences": ["sovereignty-ai-gate", "devassist420", "sovereignty-ai-studio", "git-sovereign"],
        "task_id": "task-1",
        "authorization_id": "approval-1",
        "allowed": True,
        "actor_id": "owner:device",
        "capability_id": "cap-workspace-read",
        "scopes": ["workspace_read"],
        "policy_hash": "policy-v1",
        "evidence_sequence": 12,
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


def test_mcp_workspace_read_requires_gateone_receipt_and_durable_scar(tmp_path: Path):
    oqs = pytest.importorskip("oqs", reason="ML-DSA-87 backend unavailable")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("read-only evidence\n", encoding="utf-8")
    now = datetime.now(timezone.utc)

    with oqs.Signature("ML-DSA-87") as signer:
        public_key = signer.generate_keypair()
        receipt = _signed_receipt(signer.sign, now)
        verifier = GateOneReceiptVerifier(
            public_key_b64=base64.b64encode(public_key).decode("ascii"),
            owner_identity="owner:device",
            expected_audience="sovereignty-ai-studio",
            replay_store=GateReceiptReplayStore(tmp_path / "gate-replay.sqlite3"),
        )
        scar = DurableSCARLedger(
            "studio-mcp-test",
            "owner:device",
            HmacRoot(),
            tmp_path / "scar" / "mcp-scar-v2.jsonl",
        )
        server = SovereignMCPServer(
            workspace=workspace,
            mode="offline",
            gate_receipt_verifier=verifier,
            owner_identity="owner:device",
            scar_ledger=scar,
            require_gate_receipt=True,
            require_durable_scar=True,
        )
        request = {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {
                "name": "workspace_read",
                "arguments": {
                    "path": "README.md",
                    "task_id": "task-1",
                    "gate_authorization": receipt,
                },
            },
        }
        response = server.handle(request)
        assert response["result"]["isError"] is not True
        payload = json.loads(response["result"]["content"][0]["text"])
        assert payload["content"] == "read-only evidence\n"
        assert payload["authorization"]["verified"] is True
        assert payload["authorization"]["hash_algorithm"] == "BLAKE3-512"
        assert payload["authorization"]["signature_algorithm"] == "ML-DSA-87"
        assert scar.verify_chain() is True
        assert len(scar.events) == 2

        replay = server.handle(request)
        assert replay["result"]["isError"] is True
        assert "GateOne receipt verification failed" in replay["result"]["content"][0]["text"]


def test_mcp_denies_valid_receipt_when_durable_scar_root_is_missing(tmp_path: Path):
    oqs = pytest.importorskip("oqs", reason="ML-DSA-87 backend unavailable")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("must not be read", encoding="utf-8")
    with oqs.Signature("ML-DSA-87") as signer:
        public_key = signer.generate_keypair()
        now = datetime.now(timezone.utc)
        receipt = _signed_receipt(signer.sign, now)
        verifier = GateOneReceiptVerifier(
            public_key_b64=base64.b64encode(public_key).decode("ascii"),
            owner_identity="owner:device",
            expected_audience="sovereignty-ai-studio",
            replay_store=GateReceiptReplayStore(tmp_path / "gate-replay.sqlite3"),
        )
        server = SovereignMCPServer(
            workspace=workspace,
            gate_receipt_verifier=verifier,
            owner_identity="owner:device",
            scar_ledger=None,
            require_gate_receipt=True,
            require_durable_scar=True,
        )
        response = server.handle({
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {
                "name": "workspace_read",
                "arguments": {
                    "path": "README.md",
                    "task_id": "task-1",
                    "gate_authorization": receipt,
                },
            },
        })
        assert response["result"]["isError"] is True
        assert "durable SCAR root-of-trust provider unavailable" in response["result"]["content"][0]["text"]
