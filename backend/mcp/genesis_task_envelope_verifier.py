"""Genesis v3 task-envelope verifier for the local MCP boundary.

Verifies provenance only. It does not grant authority; GateOne's separately
signed v2 receipt is still required before an MCP operation is admitted.
"""
from __future__ import annotations

import base64
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from blake3 import blake3

SCHEMA_VERSION = "sovereignty.genesis.task-envelope.v3"
HASH_ALGORITHM = "BLAKE3-512"
SIGNATURE_ALGORITHM = "ML-DSA-87"
_HEX_512 = re.compile(r"^[0-9a-f]{128}$")
_REQUIRED_FIELDS = {
    "schema_version", "hash_algorithm", "signature_algorithm",
    "envelope_id", "ts", "actor", "intent", "target", "constraints",
    "parent_hash", "approval_id", "signature_b64", "digest",
}


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _digest(value: Any) -> str:
    return blake3(_canonical(value)).hexdigest(length=64)


def _parse_time(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp is required")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


@dataclass(frozen=True, slots=True)
class VerifiedGenesisTask:
    task_id: str
    identity_id: str
    intent: str
    target: str
    digest: str
    scopes: tuple[str, ...]
    expires_at: str
    policy_epoch: str
    approval_id: str | None


class GenesisTaskEnvelopeVerifier:
    """Verify an owner-signed Genesis v3 envelope against the exact MCP call."""

    def __init__(self, *, public_key_b64: str, owner_identity: str) -> None:
        if not isinstance(public_key_b64, str) or not public_key_b64.strip():
            raise ValueError("trusted Genesis ML-DSA-87 public key is required")
        if not isinstance(owner_identity, str) or not owner_identity.strip():
            raise ValueError("trusted owner identity is required")
        self.public_key_b64 = public_key_b64
        self.owner_identity = owner_identity

    @classmethod
    def from_environment(cls) -> "GenesisTaskEnvelopeVerifier | None":
        public_key = os.environ.get("GENESIS_MLDSA87_PUBLIC_KEY_B64", "")
        owner_identity = os.environ.get("SOVEREIGN_OWNER_ID", "")
        if not public_key or not owner_identity:
            return None
        return cls(public_key_b64=public_key, owner_identity=owner_identity)

    def verify(
        self,
        envelope: Mapping[str, Any],
        *,
        task_id: str,
        operation: str,
        target: str,
        payload: Mapping[str, Any],
        now: datetime | None = None,
    ) -> VerifiedGenesisTask | None:
        try:
            if not isinstance(envelope, Mapping) or set(envelope) != _REQUIRED_FIELDS:
                return None
            if envelope["schema_version"] != SCHEMA_VERSION:
                return None
            if envelope["hash_algorithm"] != HASH_ALGORITHM or envelope["signature_algorithm"] != SIGNATURE_ALGORITHM:
                return None
            if envelope["envelope_id"] != task_id or envelope["actor"] != self.owner_identity:
                return None
            if envelope["intent"] != operation or envelope["target"] != target:
                return None
            if not isinstance(envelope["constraints"], Mapping):
                return None
            constraints = envelope["constraints"]
            scopes = constraints.get("scope")
            if not isinstance(scopes, list) or not scopes or not all(
                isinstance(scope, str) and scope for scope in scopes
            ):
                return None
            if operation not in scopes:
                return None
            if constraints.get("payload_digest") != _digest(dict(payload)):
                return None
            policy_epoch = constraints.get("policy_epoch")
            if not isinstance(policy_epoch, str) or not policy_epoch.strip():
                return None
            if not isinstance(envelope["parent_hash"], str) or not _HEX_512.fullmatch(envelope["parent_hash"]):
                return None
            approval_id = envelope["approval_id"]
            if approval_id is not None and (not isinstance(approval_id, str) or not approval_id.strip()):
                return None

            issued = _parse_time(envelope["ts"])
            expires = _parse_time(constraints.get("expires_at"))
            current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
            if issued.timestamp() > current.timestamp() + 30 or expires <= current or expires <= issued:
                return None
            if (expires - issued).total_seconds() > 3600:
                return None

            unsigned = {
                "schema_version": envelope["schema_version"],
                "hash_algorithm": envelope["hash_algorithm"],
                "signature_algorithm": envelope["signature_algorithm"],
                "envelope_id": envelope["envelope_id"],
                "ts": envelope["ts"],
                "actor": envelope["actor"],
                "intent": envelope["intent"],
                "target": envelope["target"],
                "constraints": dict(constraints),
                "parent_hash": envelope["parent_hash"],
                "approval_id": approval_id,
            }
            digest = _digest(unsigned)
            if not isinstance(envelope["digest"], str) or not _HEX_512.fullmatch(envelope["digest"]):
                return None
            if digest != envelope["digest"]:
                return None
            signature = base64.b64decode(envelope["signature_b64"], validate=True)
            public_key = base64.b64decode(self.public_key_b64, validate=True)
            import oqs
            with oqs.Signature("ML-DSA-87") as verifier:
                if verifier.verify(bytes.fromhex(digest), signature, public_key) is not True:
                    return None
            return VerifiedGenesisTask(
                task_id=task_id,
                identity_id=envelope["actor"],
                intent=envelope["intent"],
                target=envelope["target"],
                digest=digest,
                scopes=tuple(sorted(set(scopes))),
                expires_at=expires.isoformat(),
                policy_epoch=policy_epoch,
                approval_id=approval_id,
            )
        except Exception:
            return None
