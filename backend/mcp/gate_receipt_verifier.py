"""GateOne v2 authorization receipt verifier for the local MCP boundary.

This module verifies public receipts only. It never generates, loads, stores,
or exports a signing key. The trusted GateOne public key and owner identity
are injected through local configuration.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sqlite3
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from blake3 import blake3

RECEIPT_SCHEMA = "sovereignty.gate.authorization.v2"
HASH_ALGORITHM = "BLAKE3-512"
SIGNATURE_ALGORITHM = "ML-DSA-87"
_REQUIRED_FIELDS = {
    "schema_version", "hash_algorithm", "signature_algorithm", "issuer",
    "audiences", "task_id", "task_digest", "authorization_id", "allowed",
    "identity_id", "capability_id", "scopes", "policy_hash",
    "provenance_sequence", "issued_at", "expires_at", "digest", "signature_b64",
}
_HEX_512 = re.compile(r"^[0-9a-f]{128}$")


@dataclass(frozen=True, slots=True)
class VerifiedGateReceipt:
    authorization_id: str
    task_id: str
    task_digest: str
    identity_id: str
    capability_id: str
    scopes: tuple[str, ...]
    policy_hash: str
    provenance_sequence: int | None
    digest: str
    expires_at: str


class GateReceiptReplayStore:
    """Durable one-use ledger keyed by authorization ID and audience."""

    def __init__(self, path: str | Path | None = None) -> None:
        configured = os.environ.get("SOVEREIGNTY_GATE_RECEIPT_DB", "")
        self.path = Path(path or configured or (
            Path.home() / ".sovereignty-ai-studio" / "gate-receipts.sqlite3"
        )).expanduser()

    def consume_once(self, authorization_id: str, audience: str, digest: str) -> bool:
        try:
            if not self.path.is_absolute() or self.path == Path("/") or self.path.name in {"", ".", ".."}:
                return False
            if not self.path.parent.exists():
                self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.chmod(self.path.parent, 0o700)
            if stat.S_IMODE(self.path.parent.stat().st_mode) & 0o077:
                return False
            if self.path.is_symlink():
                return False
            if self.path.exists():
                os.chmod(self.path, 0o600)
            previous_umask = os.umask(0o077)
            db = None
            try:
                db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
                db.execute("PRAGMA journal_mode=DELETE")
                db.execute("PRAGMA synchronous=FULL")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS receipt_uses ("
                    "authorization_id TEXT NOT NULL, audience TEXT NOT NULL, "
                    "digest TEXT NOT NULL, consumed_at TEXT NOT NULL, "
                    "PRIMARY KEY(authorization_id, audience))"
                )
                db.execute("BEGIN IMMEDIATE")
                try:
                    db.execute(
                        "INSERT INTO receipt_uses(authorization_id,audience,digest,consumed_at) "
                        "VALUES(?,?,?,?)",
                        (authorization_id, audience, digest, datetime.now(timezone.utc).isoformat()),
                    )
                except sqlite3.IntegrityError:
                    db.execute("ROLLBACK")
                    return False
                db.execute("COMMIT")
                os.chmod(self.path, 0o600)
                return True
            finally:
                try:
                    if db is not None:
                        db.close()
                finally:
                    os.umask(previous_umask)
        except (OSError, sqlite3.Error, ValueError):
            return False


class GateOneReceiptVerifier:
    def __init__(
        self,
        *,
        public_key_b64: str,
        owner_identity: str,
        expected_audience: str = "sovereignty-ai-studio",
        replay_store: GateReceiptReplayStore | None = None,
    ) -> None:
        if not public_key_b64.strip():
            raise ValueError("trusted GateOne ML-DSA-87 public key is required")
        if not owner_identity.strip():
            raise ValueError("trusted Sovereignty owner identity is required")
        if not expected_audience.strip():
            raise ValueError("receipt audience is required")
        self.public_key_b64 = public_key_b64
        self.owner_identity = owner_identity
        self.expected_audience = expected_audience
        self.replay_store = replay_store or GateReceiptReplayStore()

    @classmethod
    def from_environment(
        cls,
        *,
        expected_audience: str = "sovereignty-ai-studio",
        replay_store: GateReceiptReplayStore | None = None,
    ) -> "GateOneReceiptVerifier | None":
        public_key = os.environ.get("GATEONE_MLDSA87_PUBLIC_KEY_B64", "")
        owner_identity = os.environ.get("SOVEREIGN_OWNER_ID", "")
        if not public_key or not owner_identity:
            return None
        return cls(
            public_key_b64=public_key,
            owner_identity=owner_identity,
            expected_audience=expected_audience,
            replay_store=replay_store,
        )

    def verify(
        self,
        receipt: Mapping[str, Any],
        *,
        task_id: str,
        task_digest: str,
        capability_id: str,
        capability: str,
    ) -> VerifiedGateReceipt | None:
        try:
            if not isinstance(receipt, Mapping) or set(receipt) != _REQUIRED_FIELDS:
                return None
            if receipt["schema_version"] != RECEIPT_SCHEMA:
                return None
            if receipt["hash_algorithm"] != HASH_ALGORITHM or receipt["signature_algorithm"] != SIGNATURE_ALGORITHM:
                return None
            if receipt["issuer"] != "gateone" or receipt["allowed"] is not True:
                return None
            if receipt["task_id"] != task_id or receipt["task_digest"] != task_digest:
                return None
            if not isinstance(task_digest, str) or not _HEX_512.fullmatch(task_digest):
                return None
            if receipt["identity_id"] != self.owner_identity or receipt["capability_id"] != capability_id:
                return None
            audiences = receipt["audiences"]
            scopes = receipt["scopes"]
            if not isinstance(audiences, list) or not audiences or len(audiences) != len(set(audiences)):
                return None
            if not all(isinstance(item, str) and item for item in audiences):
                return None
            if self.expected_audience not in audiences:
                return None
            if not isinstance(scopes, list) or not scopes or len(scopes) != len(set(scopes)):
                return None
            if not all(isinstance(item, str) and item for item in scopes) or capability not in scopes:
                return None
            for field in (
                "authorization_id", "identity_id", "capability_id", "policy_hash",
                "issued_at", "expires_at", "digest", "signature_b64",
            ):
                if not isinstance(receipt[field], str) or not receipt[field].strip():
                    return None
            if not _HEX_512.fullmatch(receipt["digest"]):
                return None
            sequence = receipt["provenance_sequence"]
            if sequence is not None and (
                isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0
            ):
                return None
            unsigned = {key: receipt[key] for key in _REQUIRED_FIELDS if key not in {"digest", "signature_b64"}}
            canonical = json.dumps(
                unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode("utf-8")
            digest = blake3(canonical).hexdigest(length=64)
            if digest != receipt["digest"]:
                return None
            issued = datetime.fromisoformat(receipt["issued_at"].replace("Z", "+00:00"))
            expires = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
            if issued.tzinfo is None or expires.tzinfo is None:
                return None
            now = datetime.now(timezone.utc)
            if (
                issued.timestamp() > now.timestamp() + 30
                or expires <= now
                or expires <= issued
                or (expires - issued).total_seconds() > 300
            ):
                return None
            signature = base64.b64decode(receipt["signature_b64"], validate=True)
            public_key = base64.b64decode(self.public_key_b64, validate=True)
            import oqs
            with oqs.Signature("ML-DSA-87") as verifier:
                if verifier.verify(bytes.fromhex(digest), signature, public_key) is not True:
                    return None
            if not self.replay_store.consume_once(
                receipt["authorization_id"], self.expected_audience, digest
            ):
                return None
            return VerifiedGateReceipt(
                authorization_id=receipt["authorization_id"],
                task_id=receipt["task_id"],
                task_digest=receipt["task_digest"],
                identity_id=receipt["identity_id"],
                capability_id=receipt["capability_id"],
                scopes=tuple(receipt["scopes"]),
                policy_hash=receipt["policy_hash"],
                provenance_sequence=sequence,
                digest=digest,
                expires_at=receipt["expires_at"],
            )
        except Exception:
            return None
