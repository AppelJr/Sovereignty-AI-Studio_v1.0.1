#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GateOne device-attestation verifier (v2).

Verification-only service: it loads a pinned ML-DSA-87 public key and never
creates, imports, stores, or exports a private key. Device attestation is a
separate protocol from GateAuthorizationReceipt v1.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Optional

import oqs
from blake3 import blake3
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

try:
    from gateone_enclave.tpm_attestation import verify_tpm_quote
except ImportError:  # pragma: no cover
    def verify_tpm_quote(tpm_quote: Any, nonce: str) -> bool:
        """Fail closed when the TPM bridge is unavailable."""
        return False


SIG_ALG = "ML-DSA-87"
SCHEMA_VERSION = "gateone.device.attestation.v2"
HASH_ALGORITHM = "BLAKE3-512"
SIGNATURE_ALGORITHM = "ML-DSA-87"

VERIFIER_TOKEN = os.environ.get("GATEONE_VERIFIER_TOKEN", "")
if not VERIFIER_TOKEN:
    raise RuntimeError("GATEONE_VERIFIER_TOKEN must be set — refusing to start without auth")

PUBLIC_KEY_B64 = os.environ.get("GATEONE_PQC_PUBLIC_KEY_B64", "")
if not PUBLIC_KEY_B64:
    raise RuntimeError("GATEONE_PQC_PUBLIC_KEY_B64 must be provisioned — verifier will not generate keys")
try:
    PUBLIC_KEY = base64.b64decode(PUBLIC_KEY_B64, validate=True)
except ValueError as exc:
    raise RuntimeError("GATEONE_PQC_PUBLIC_KEY_B64 is invalid base64") from exc

AUDIT_LOG_PATH = Path(os.environ.get(
    "GATEONE_AUDIT_LOG",
    str(Path.home() / ".gateone" / "device-attestation-audit.jsonl"),
)).expanduser()
AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)


def audit_log(entry: dict[str, Any]) -> None:
    """Append a sanitized audit record and fsync; this is not the SCAR ledger."""
    record = {**entry, "timestamp": time.time()}
    encoded = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(AUDIT_LOG_PATH, flags, 0o600)
    try:
        written = os.write(fd, encoded)
        if written != len(encoded):
            raise OSError("short audit log write")
        os.fsync(fd)
    finally:
        os.close(fd)


RATE_LIMIT = 30
RATE_WINDOW = 60
_buckets: dict[str, list[float]] = defaultdict(list)


def check_rate_limit(ip: str) -> bool:
    now = time.time()
    bucket = _buckets[ip]
    _buckets[ip] = [stamp for stamp in bucket if now - stamp < RATE_WINDOW]
    if len(_buckets[ip]) >= RATE_LIMIT:
        return False
    _buckets[ip].append(now)
    return True


def verify_attestation_token(
    token_json: str,
    *,
    public_key: bytes,
    max_age_seconds: int = 300,
    now: float | None = None,
    tpm_verifier: Callable[[Any, str], bool] = verify_tpm_quote,
) -> dict[str, Any]:
    """Verify v2 canonical BLAKE3-512 digest, ML-DSA-87 signature, and TPM quote."""
    try:
        data = json.loads(token_json)
        required = {
            "schema_version", "hash_algorithm", "signature_algorithm",
            "payload", "digest", "signature", "tpm_quote",
        }
        if not isinstance(data, dict) or set(data) != required:
            return {"valid": False, "reason": "invalid_token_schema"}
        if data["schema_version"] != SCHEMA_VERSION:
            return {"valid": False, "reason": "unsupported_schema_version"}
        if data["hash_algorithm"] != HASH_ALGORITHM or data["signature_algorithm"] != SIGNATURE_ALGORITHM:
            return {"valid": False, "reason": "unsupported_crypto_profile"}
        payload = data["payload"]
        if not isinstance(payload, dict) or set(payload) != {"node_id", "timestamp", "nonce"}:
            return {"valid": False, "reason": "invalid_payload"}
        node_id = payload.get("node_id")
        nonce = payload.get("nonce")
        if not isinstance(node_id, str) or not node_id.strip():
            return {"valid": False, "reason": "missing_node_id"}
        if not isinstance(nonce, str) or len(nonce) != 64:
            return {"valid": False, "reason": "invalid_nonce"}
        try:
            bytes.fromhex(nonce)
            timestamp = float(payload["timestamp"])
        except (ValueError, TypeError, KeyError):
            return {"valid": False, "reason": "invalid_payload_encoding"}
        current = time.time() if now is None else now
        age = current - timestamp
        if age > max_age_seconds or age < 0:
            return {"valid": False, "reason": "token_too_old", "age": age}

        tpm_quote = data.get("tpm_quote")
        if not isinstance(tpm_quote, dict) or not tpm_quote:
            return {"valid": False, "reason": "tpm_quote_missing"}
        signed_document = {"payload": payload, "tpm_quote": tpm_quote}
        canonical = json.dumps(
            signed_document, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        digest = blake3(canonical).hexdigest(length=64)
        if data["digest"] != digest:
            return {"valid": False, "reason": "digest_mismatch"}
        signature = bytes.fromhex(data["signature"])
        with oqs.Signature(SIG_ALG) as verifier:
            signature_valid = verifier.verify(bytes.fromhex(digest), signature, public_key) is True
        if not signature_valid:
            return {"valid": False, "reason": "signature_invalid", "node_id": node_id}

        tpm_quote = data.get("tpm_quote")
        tpm_valid = bool(tpm_quote) and bool(tpm_verifier(tpm_quote, nonce))
        if not tpm_valid:
            return {
                "valid": False,
                "reason": "tpm_quote_invalid",
                "signature_valid": True,
                "tpm_valid": False,
                "node_id": node_id,
            }
        return {
            "valid": True,
            "node_id": node_id,
            "algorithm": "BLAKE3-512 + ML-DSA-87 + TPM 2.0",
            "digest": digest,
        }
    except Exception:
        return {"valid": False, "reason": "verification_error"}


app = FastAPI(title="GateOne PQC Device Attestation Verifier", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://gateone.sovereignty.local:8443"],
    allow_credentials=True,
    allow_methods=["POST"],
    allow_headers=["Authorization", "Content-Type"],
)


class AttestationToken(BaseModel):
    attestation_token: str
    max_age_seconds: int = Field(default=300, ge=1, le=86400)


@app.post("/verify-attestation")
async def verify_attestation(
    token: AttestationToken,
    request: Request,
    authorization: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    ip = request.client.host if request.client else "unknown"
    if not check_rate_limit(ip):
        audit_log({"event": "rate_limited", "ip": ip})
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    if not authorization or not authorization.startswith("Bearer "):
        audit_log({"event": "verify_rejected", "reason": "missing_bearer", "ip": ip})
        raise HTTPException(status_code=401, detail="Bearer token required")
    if not secrets.compare_digest(authorization[7:], VERIFIER_TOKEN):
        audit_log({"event": "verify_rejected", "reason": "invalid_bearer", "ip": ip})
        raise HTTPException(status_code=401, detail="Invalid bearer token")

    result = verify_attestation_token(
        token.attestation_token,
        public_key=PUBLIC_KEY,
        max_age_seconds=token.max_age_seconds,
    )
    audit_log({
        "event": "device_attestation_verification",
        "node_id": result.get("node_id"),
        "digest": result.get("digest"),
        "result": result.get("valid") is True,
        "reason": result.get("reason"),
        "ip": ip,
    })
    return result


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.environ.get("GATEONE_VERIFIER_HOST", "127.0.0.1"),
        port=int(os.environ.get("GATEONE_VERIFIER_PORT", "8444")),
    )
