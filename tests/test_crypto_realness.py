from __future__ import annotations

from pathlib import Path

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
