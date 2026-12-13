#!/usr/bin/env python3
"""Real BLAKE3 + ML-DSA-87 payload signer.

Key generation is opt-in and requires the explicit --owner-approved-keygen flag.
Signing and verification never substitute another hash or signature algorithm.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import stat
import sys
from pathlib import Path

try:
    from blake3 import blake3
except ImportError as exc:  # pragma: no cover
    raise SystemExit("status=NOT_CONFIGURED: install the declared blake3 package; no substitute hash is used.") from exc

try:
    import oqs
except ImportError as exc:  # pragma: no cover
    raise SystemExit("status=NOT_CONFIGURED: install the approved liboqs-python runtime extra.") from exc

ALGORITHM = "ML-DSA-87"


def write_new_file(path: Path, data: bytes, mode: int) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    descriptor = os.open(path, flags, mode)
    with os.fdopen(descriptor, "wb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())


def key_paths(key_dir: Path) -> tuple[Path, Path]:
    return key_dir / f"{ALGORITHM}.priv", key_dir / f"{ALGORITHM}.pub"


def keygen(key_dir: Path, owner_approved: bool) -> tuple[Path, Path]:
    if not owner_approved:
        raise SystemExit("status=REQUIRE_CONFIRMATION: pass --owner-approved-keygen only after the owner-approved key ceremony.")
    key_dir.mkdir(parents=True, exist_ok=True)
    private_path, public_path = key_paths(key_dir)
    if private_path.exists() or public_path.exists():
        raise SystemExit(
            "status=FAIL_RECOVERABLE: refusing to overwrite an existing ML-DSA-87 key file. "
            "Preserve the current pair and select a new key directory for a new ceremony."
        )
    signer = oqs.Signature(ALGORITHM)
    public_key = signer.generate_keypair()
    private_key = signer.export_secret_key()
    write_new_file(private_path, private_key, 0o600)
    write_new_file(public_path, public_key, 0o644)
    return private_path, public_path


def load_signer(private_path: Path):
    if not private_path.is_file():
        raise SystemExit(f"status=NOT_CONFIGURED: ML-DSA-87 private key is missing: {private_path}")
    private_mode = stat.S_IMODE(private_path.stat().st_mode)
    if private_mode & 0o077:
        raise SystemExit("status=FAIL_RECOVERABLE: private key permissions must be owner-only (0600).")
    signer = oqs.Signature(ALGORITHM)
    signer.import_secret_key(private_path.read_bytes())
    return signer


def load_public_key(public_path: Path) -> bytes:
    if not public_path.is_file():
        raise SystemExit(f"status=NOT_CONFIGURED: ML-DSA-87 public key is missing: {public_path}")
    return public_path.read_bytes()


def sign_payload(message: bytes, signer, public_key: bytes) -> dict:
    body_hash = blake3(message).digest()
    signature = signer.sign(body_hash)
    if not signer.verify(body_hash, signature, public_key):
        raise RuntimeError("FAIL_RECOVERABLE: generated ML-DSA-87 signature did not verify.")
    return {
        "alg": "ML-DSA-87+BLAKE3",
        "body_blake3": body_hash.hex(),
        "signature": base64.b64encode(signature).decode("ascii"),
        "message_b64": base64.b64encode(message).decode("ascii"),
        "verified": True,
    }


def verify_payload(payload: dict, public_key: bytes) -> bool:
    if payload.get("alg") != "ML-DSA-87+BLAKE3":
        raise ValueError("Unsupported or mismatched payload algorithm.")
    message = base64.b64decode(payload["message_b64"], validate=True)
    signature = base64.b64decode(payload["signature"], validate=True)
    body_hash = bytes.fromhex(payload["body_blake3"])
    if blake3(message).digest() != body_hash:
        return False
    verifier = oqs.Signature(ALGORITHM)
    return bool(verifier.verify(body_hash, signature, public_key))


def write_payload(path: Path, payload: dict) -> None:
    if not path.parent.is_dir():
        raise SystemExit(f"status=FAIL_RECOVERABLE: output directory is missing: {path.parent}")
    encoded = (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode("utf-8")
    try:
        write_new_file(path, encoded, 0o600)
    except FileExistsError as exc:
        raise SystemExit(
            f"status=FAIL_RECOVERABLE: refusing to overwrite {path}; choose a new output path and preserve the existing artifact."
        ) from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Real ML-DSA-87 + BLAKE3 payload signer")
    parser.add_argument("--keygen", action="store_true")
    parser.add_argument("--owner-approved-keygen", action="store_true")
    parser.add_argument("--key-dir", type=Path, default=Path(os.environ.get("SCAR_PQC_KEY_DIR", ".scar/pqc")))
    parser.add_argument("--sign", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--message", default="")
    parser.add_argument("--sk", type=Path)
    parser.add_argument("--pk", type=Path)
    parser.add_argument("--out", type=Path, default=Path("payload.json"))
    parser.add_argument("--payload", type=Path)
    args = parser.parse_args()

    if args.keygen:
        private_path, public_path = keygen(args.key_dir, args.owner_approved_keygen)
        print("status=PASS")
        print(f"algorithm={ALGORITHM}")
        print(f"private_key={private_path}")
        print(f"public_key={public_path}")
        print("key_generation=OWNER_APPROVED_LOCAL_CEREMONY")
        return 0

    private_path, default_public = key_paths(args.key_dir)
    public_path = args.pk or default_public

    if args.sign:
        signer = load_signer(args.sk or private_path)
        public_key = load_public_key(public_path)
        payload = sign_payload(args.message.encode("utf-8"), signer, public_key)
        if not verify_payload(payload, public_key):
            print("status=FAIL_RECOVERABLE: post-write verification failed.", file=sys.stderr)
            return 2
        write_payload(args.out, payload)
        print("status=PASS")
        print(f"algorithm={ALGORITHM}+BLAKE3")
        print(f"output={args.out}")
        print("signature_verification=PASS")
        return 0

    if args.verify:
        if args.payload is None:
            print("status=FAIL_RECOVERABLE: --payload is required for verification.", file=sys.stderr)
            return 2
        public_key = load_public_key(public_path)
        payload = json.loads(args.payload.read_text(encoding="utf-8"))
        valid = verify_payload(payload, public_key)
        print("status=PASS" if valid else "status=FAIL")
        print(f"algorithm={ALGORITHM}+BLAKE3")
        print(f"signature_verification={'PASS' if valid else 'FAIL'}")
        return 0 if valid else 2

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
