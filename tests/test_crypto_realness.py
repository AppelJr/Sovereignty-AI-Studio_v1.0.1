from __future__ import annotations

from pathlib import Path

import pytest

from blake3 import blake3
import oqs

ROOT = Path(__file__).resolve().parents[1]


def test_blake3_library_matches_official_empty_input_vector() -> None:
    assert blake3(b"").hexdigest() == "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262"


def test_dashboard_crypto_adapters_call_real_backend() -> None:
    blake_adapter = (ROOT / "apps" / "dashboards" / "blake3_wasm.js").read_text()
    mldsa_adapter = (ROOT / "apps" / "dashboards" / "mldsa_wasm.js").read_text()
    assert 'const API_ROOT = "/api/v1/crypto"' in blake_adapter
    assert 'requestJson("/blake3/hash"' in blake_adapter
    assert 'const API_ROOT = "/api/v1/crypto"' in mldsa_adapter
    assert 'requestJson("/ml-dsa-87/sign"' in mldsa_adapter
    assert "crypto.subtle.digest" not in blake_adapter + mldsa_adapter
    assert "SHA-256" not in blake_adapter + mldsa_adapter
    assert "BLAKE2" not in blake_adapter + mldsa_adapter


def test_backend_crypto_api_requires_owner_and_preprovisioned_key() -> None:
    source = (ROOT / "backend" / "app" / "api" / "v1" / "endpoints" / "crypto.py").read_text()
    assert 'SOVEREIGNTY_OWNER_USERNAME' in source
    assert 'current_user.username != owner_name' in source
    assert 'No pre-provisioned ML-DSA-87 keypair was found.' in source
    assert 'generate_keypair' not in source
    assert 'import_secret_key' in source
    assert 'signer.verify(data, signature, public_key)' in source


def test_attestation_tools_never_generate_keys_implicitly() -> None:
    sources = (
        ROOT / "scripts" / "scar_pqc_attest.py",
        ROOT / "backend" / "pqc" / "attestation_token.py",
        ROOT / "backend" / "pqc" / "gateone_pqc_verifier.py",
    )
    for path in sources:
        source = path.read_text()
        assert "generate_keypair" not in source
        assert "load_or_create_signer" not in source
    payload_signer = (ROOT / "scripts" / "ml_dsa_blake3_payload.py").read_text()
    assert "ML-DSA-87" in payload_signer
    assert "blake3(message).digest()" in payload_signer
    assert "ML_DSA_44" not in payload_signer
    assert "blake2b" not in payload_signer
    assert "--owner-approved-keygen" in payload_signer


def test_dashboard_does_not_claim_unwired_identity_or_controls() -> None:
    dashboard = (ROOT / "apps" / "dashboards" / "il6_control_dashboard.html").read_text()
    assert "FIPS: NOT VALIDATED" in dashboard
    assert "mTLS: NOT VERIFIED" in dashboard
    assert "RBAC: NOT WIRED" in dashboard
    assert "not durable SCAR" in dashboard
    assert "X-Client-Cert-Bound" not in dashboard
    assert "mTLS Session Established" not in dashboard
    assert "spiffe://il6.cluster/ns/default/sa/frontend" not in dashboard
    assert "intentionally silent" not in dashboard


def test_pwa_service_worker_never_caches_authenticated_api_calls() -> None:
    worker = (ROOT / "apps" / "dashboards" / "sw.js").read_text()
    assert 'url.pathname.includes("/api/")' in worker
    assert "request.method !== \"GET\"" in worker


def test_mldsa87_sign_verify_round_trip_with_ephemeral_test_key() -> None:
    # This key exists only in memory for this test and is never persisted.
    message = b"ML-DSA-87 CI conformance smoke test"
    with oqs.Signature("ML-DSA-87") as signer:
        public_key = signer.generate_keypair()
        signature = signer.sign(message)
        assert signer.verify(message, signature, public_key) is True


def test_blake3_512_uses_real_xof_output_length() -> None:
    digest = blake3(b"").hexdigest(length=64)
    assert digest.startswith("af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262")
    assert len(digest) == 128


def test_mlkem768_encapsulation_decapsulation_round_trip() -> None:
    with oqs.KeyEncapsulation("ML-KEM-768") as recipient:
        public_key = recipient.generate_keypair()
        secret_key = recipient.export_secret_key()
    with oqs.KeyEncapsulation("ML-KEM-768") as sender:
        ciphertext, sender_secret = sender.encap_secret(public_key)
    with oqs.KeyEncapsulation("ML-KEM-768", secret_key=secret_key) as recipient:
        recipient_secret = recipient.decap_secret(ciphertext)
    assert sender_secret == recipient_secret
    assert len(sender_secret) == 32


def test_slh_dsa_sha2_128s_fips205_parameter_set_round_trip() -> None:
    # Explicit CI parameter selection; never infer a production parameter set.
    algorithm = "SLH-DSA-SHA2-128s"
    available = oqs.get_enabled_sig_mechanisms()
    assert algorithm in available, f"required FIPS 205 parameter set is unavailable: {algorithm}"
    message = b"Parallel-12 SLH-DSA FIPS 205 SHA2-128s conformance test"
    with oqs.Signature(algorithm) as signer:
        public_key = signer.generate_keypair()
        signature = signer.sign(message)
    with oqs.Signature(algorithm) as verifier:
        assert verifier.verify(message, signature, public_key) is True
        assert verifier.verify(message + b"!", signature, public_key) is False


def test_liboqs_rejects_short_mldsa_public_key() -> None:
    with oqs.Signature("ML-DSA-87") as verifier:
        with pytest.raises(ValueError):
            verifier.verify(b"short-key rejection", b"\\x00", b"\\x00" * 32)


def test_liboqs_rejects_short_mlkem_public_key() -> None:
    with oqs.KeyEncapsulation("ML-KEM-768") as kem:
        with pytest.raises(ValueError):
            kem.encap_secret(b"\\x00")
