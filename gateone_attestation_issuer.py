"""Owner-controlled ML-DSA-87 device-attestation token issuer.

This module accepts a signer callback supplied by a trusted local host. It
never generates, imports, stores, or exports a private key.
"""
from __future__ import annotations

import json
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Callable

from blake3 import blake3

SCHEMA_VERSION = "gateone.device.attestation.v2"
HASH_ALGORITHM = "BLAKE3-512"
SIGNATURE_ALGORITHM = "ML-DSA-87"
Signer = Callable[[bytes], bytes]


def issue_attestation_token(
    node_id: str,
    *,
    tpm_quote: dict[str, Any],
    signer: Signer,
    now: datetime | None = None,
    nonce: str | None = None,
) -> str:
    """Create a v2 token signed by an externally provisioned ML-DSA-87 signer."""
    if not isinstance(node_id, str) or not node_id.strip():
        raise ValueError("node_id is required")
    if not isinstance(tpm_quote, dict) or not tpm_quote:
        raise ValueError("a real TPM quote is required")
    if not callable(signer):
        raise ValueError("owner-controlled ML-DSA-87 signer callback is required")
    issued = now or datetime.now(timezone.utc)
    if issued.tzinfo is None or issued.utcoffset() is None:
        raise ValueError("attestation time must be timezone-aware")
    payload = {
        "node_id": node_id,
        "timestamp": issued.timestamp(),
        "nonce": nonce or secrets.token_hex(32),
    }
    signed_document = {"payload": payload, "tpm_quote": tpm_quote}
    canonical = json.dumps(
        signed_document, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    digest = blake3(canonical).hexdigest(length=64)
    signature = signer(bytes.fromhex(digest))
    if not isinstance(signature, bytes) or not signature:
        raise ValueError("ML-DSA-87 signer returned no signature bytes")
    token = {
        "schema_version": SCHEMA_VERSION,
        "hash_algorithm": HASH_ALGORITHM,
        "signature_algorithm": SIGNATURE_ALGORITHM,
        "payload": payload,
        "digest": digest,
        "signature": signature.hex(),
        "tpm_quote": tpm_quote,
    }
    return json.dumps(token, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
