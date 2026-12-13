"""Authenticated BLAKE3 hashing and owner-authorized ML-DSA-87 signing.

This module never generates or repairs keys. Key provisioning is a separate,
owner-controlled ceremony.
"""
from __future__ import annotations

import base64
import importlib.util
import os
import stat
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.dependencies import get_current_active_user
from app.models.user import User

router = APIRouter()


class PayloadRequest(BaseModel):
    payload_b64: str = Field(min_length=0, max_length=2_000_000)


def _decode_payload(payload_b64: str) -> bytes:
    try:
        return base64.b64decode(payload_b64, validate=True)
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"status": "FAIL_RECOVERABLE", "reason": "payload_b64 is not valid base64"},
        ) from exc


def _key_pair() -> tuple[Path, Path] | None:
    candidates: list[Path] = []
    scar_dir = os.environ.get("SCAR_PQC_KEY_DIR")
    gateone_dir = os.environ.get("GATEONE_KEY_DIR")
    if scar_dir:
        candidates.append(Path(scar_dir).expanduser())
    else:
        candidates.append(Path.cwd() / ".scar" / "pqc")
    if gateone_dir:
        candidates.append(Path(gateone_dir).expanduser())
    else:
        candidates.append(Path.home() / ".gateone" / "keys")

    seen: set[str] = set()
    for directory in candidates:
        marker = str(directory.resolve(strict=False))
        if marker in seen:
            continue
        seen.add(marker)
        for private_name, public_name in (
            ("ML-DSA-87.priv", "ML-DSA-87.pub"),
            ("dilithium_priv.key", "dilithium_pub.key"),
        ):
            private_path = directory / private_name
            public_path = directory / public_name
            if private_path.is_file() and public_path.is_file():
                return private_path, public_path
    return None


def _load_signer():
    pair = _key_pair()
    if pair is None:
        raise HTTPException(
            status_code=409,
            detail={
                "status": "NOT_CONFIGURED",
                "reason": "No pre-provisioned ML-DSA-87 keypair was found.",
                "next": "Provision the ML-DSA-87 keypair through the owner-approved key ceremony; this API never generates keys.",
            },
        )

    private_path, public_path = pair
    private_mode = stat.S_IMODE(private_path.stat().st_mode)
    if private_mode & 0o077:
        raise HTTPException(
            status_code=409,
            detail={
                "status": "FAIL_RECOVERABLE",
                "reason": "ML-DSA private key permissions expose group or other access.",
                "next": "Restrict the private key to owner-only access, verify the change, then retry.",
            },
        )

    if importlib.util.find_spec("oqs") is None:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "NOT_CONFIGURED",
                "reason": "liboqs-python is not installed in the backend runtime.",
                "next": "Install the approved PQC runtime extra and rerun the ML-DSA-87 self-test.",
            },
        )

    try:
        import oqs

        signer = oqs.Signature("ML-DSA-87")
        signer.import_secret_key(private_path.read_bytes())
        public_key = public_path.read_bytes()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "FAIL_RECOVERABLE",
                "reason": "The pre-provisioned ML-DSA-87 keypair could not be loaded.",
                "next": "Verify the keypair format and liboqs version; do not regenerate or overwrite the key.",
            },
        ) from exc
    return signer, public_key


@router.get("/status")
async def crypto_status(current_user: User = Depends(get_current_active_user)) -> dict:
    pair = _key_pair()
    oqs_available = importlib.util.find_spec("oqs") is not None
    owner_name = os.environ.get("SOVEREIGNTY_OWNER_USERNAME")
    return {
        "status": "OBSERVED",
        "authenticated": True,
        "blake3": {"available": importlib.util.find_spec("blake3") is not None},
        "ml_dsa_87": {
            "library_available": oqs_available,
            "key_provisioned": pair is not None,
            "owner_configured": bool(owner_name),
            "owner_authorized": bool(owner_name and current_user.username == owner_name),
            "ready": bool(oqs_available and pair and owner_name and current_user.username == owner_name),
        },
    }


@router.post("/blake3/hash")
async def blake3_hash(
    request: PayloadRequest,
    current_user: User = Depends(get_current_active_user),
) -> dict:
    data = _decode_payload(request.payload_b64)
    try:
        from blake3 import blake3
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "NOT_CONFIGURED",
                "reason": "The real BLAKE3 implementation is unavailable.",
                "next": "Install the declared blake3 dependency; no substitute hash is used.",
            },
        ) from exc
    return {
        "algorithm": "BLAKE3",
        "digest_hex": blake3(data).hexdigest(),
        "byte_length": len(data),
    }


@router.post("/ml-dsa-87/sign")
async def ml_dsa_87_sign(
    request: PayloadRequest,
    current_user: User = Depends(get_current_active_user),
) -> dict:
    owner_name = os.environ.get("SOVEREIGNTY_OWNER_USERNAME")
    if not owner_name:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "NOT_CONFIGURED",
                "reason": "SOVEREIGNTY_OWNER_USERNAME is not configured.",
                "next": "Configure the owner identity in the backend environment before enabling signing.",
            },
        )
    if current_user.username != owner_name:
        raise HTTPException(
            status_code=403,
            detail={
                "status": "DENY",
                "reason": "Only the configured owner may invoke the ML-DSA-87 signing key.",
                "next": "Use the owner-authenticated session or request an explicitly authorized signing capability.",
            },
        )

    data = _decode_payload(request.payload_b64)
    signer, public_key = _load_signer()
    signature = signer.sign(data)
    if not signer.verify(data, signature, public_key):
        raise HTTPException(
            status_code=500,
            detail={
                "status": "FAIL_RECOVERABLE",
                "reason": "The ML-DSA-87 signature did not verify against the provisioned public key.",
                "next": "Stop signing, preserve the keypair and diagnostics, and investigate the liboqs/keypair mismatch.",
            },
        )

    from blake3 import blake3

    return {
        "status": "PASS",
        "algorithm": "ML-DSA-87",
        "digest_algorithm": "BLAKE3",
        "digest_hex": blake3(data).hexdigest(),
        "signature_hex": signature.hex(),
        "public_key_hex": public_key.hex(),
        "verified": True,
    }
