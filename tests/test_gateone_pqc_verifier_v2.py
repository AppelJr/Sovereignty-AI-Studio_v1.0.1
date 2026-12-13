from __future__ import annotations

import base64
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from gateone_attestation_issuer import issue_attestation_token

ROOT = Path(__file__).resolve().parents[1]
VERIFIER_PATH = ROOT / "gateone_pqc_verifier.py"


def _load_verifier(monkeypatch, tmp_path, public_key):
    monkeypatch.setenv("GATEONE_VERIFIER_TOKEN", "unit-test-bearer")
    monkeypatch.setenv("GATEONE_PQC_PUBLIC_KEY_B64", base64.b64encode(public_key).decode("ascii"))
    monkeypatch.setenv("GATEONE_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    name = "gateone_pqc_verifier_test_instance"
    spec = importlib.util.spec_from_file_location(name, VERIFIER_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_device_attestation_v2_uses_blake3_mldsa_and_tpm_quote_binding(monkeypatch, tmp_path):
    oqs = pytest.importorskip("oqs", reason="ML-DSA-87 backend unavailable")
    with oqs.Signature("ML-DSA-87") as signer:
        public_key = signer.generate_keypair()
        verifier = _load_verifier(monkeypatch, tmp_path, public_key)
        token = issue_attestation_token(
            "device-1",
            tpm_quote={"quote": "signed-tpm-quote"},
            signer=signer.sign,
            now=datetime.now(timezone.utc),
            nonce="a" * 64,
        )
        valid = verifier.verify_attestation_token(
            token,
            public_key=public_key,
            tpm_verifier=lambda quote, nonce: quote == {"quote": "signed-tpm-quote"} and nonce == "a" * 64,
        )
        assert valid["valid"] is True
        assert valid["algorithm"] == "BLAKE3-512 + ML-DSA-87 + TPM 2.0"
        assert len(valid["digest"]) == 128

        data = json.loads(token)
        data["tpm_quote"] = {"quote": "substituted-quote"}
        tampered = verifier.verify_attestation_token(
            json.dumps(data),
            public_key=public_key,
            tpm_verifier=lambda quote, nonce: True,
        )
        assert tampered["valid"] is False
        assert tampered["reason"] == "digest_mismatch"

        with oqs.Signature("ML-DSA-87") as wrong_key:
            wrong_public_key = wrong_key.generate_keypair()
            wrong = verifier.verify_attestation_token(
                token,
                public_key=wrong_public_key,
                tpm_verifier=lambda quote, nonce: True,
            )
            assert wrong["valid"] is False
            assert wrong["reason"] == "signature_invalid"


def test_device_attestation_verifier_does_not_generate_or_hold_private_keys(monkeypatch, tmp_path):
    oqs = pytest.importorskip("oqs", reason="ML-DSA-87 backend unavailable")
    with oqs.Signature("ML-DSA-87") as signer:
        public_key = signer.generate_keypair()
        verifier = _load_verifier(monkeypatch, tmp_path, public_key)
        assert not hasattr(verifier, "signer")
        assert not hasattr(verifier, "secret")
        assert not hasattr(verifier, "generate_attestation_token")
