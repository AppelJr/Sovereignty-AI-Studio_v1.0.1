# Dashboard cryptography backend

## Implemented API

The IL6 dashboard's compatibility modules now call the authenticated backend API. They are not WebAssembly implementations and do not contain browser-side cryptographic substitutes.

- `POST /api/v1/auth/login`: OAuth2 password-form login; the dashboard stores the returned access token in browser local storage.
- `GET /api/v1/crypto/status`: reports BLAKE3 availability, ML-DSA-87 library availability, key provisioning, and owner configuration. Its top-level status is `OBSERVED`, not a claim that every capability is ready.
- `POST /api/v1/crypto/blake3/hash`: authenticated BLAKE3 digest over base64-encoded bytes.
- `POST /api/v1/crypto/ml-dsa-87/sign`: owner-authenticated ML-DSA-87 signing. The backend verifies the signature before returning it.

No SHA-256, BLAKE2, XOR, or other fallback is used for BLAKE3 or ML-DSA-87.

## Owner and key prerequisites

The backend requires:

- `SOVEREIGNTY_OWNER_USERNAME`: exact backend username authorized to use the ML-DSA-87 private key.
- `SCAR_PQC_KEY_DIR` or the default `.scar/pqc` directory, containing `ML-DSA-87.priv` and `ML-DSA-87.pub`; alternatively `GATEONE_KEY_DIR` or `~/.gateone/keys` with `dilithium_priv.key` and `dilithium_pub.key`.
- Private key permissions restricted to owner-only access (mode 0600).
- The real BLAKE3 Python package and, for signing, liboqs-python with ML-DSA-87 support.

The API never generates keys. Missing libraries, owner configuration, or pre-provisioned key material return explicit `NOT_CONFIGURED` or `REQUIRE_CONFIRMATION` states with a recovery action.

The standalone payload tool supports key generation only with `--keygen --owner-approved-keygen`. It refuses to overwrite existing key files. The SCAR attestation tool only loads pre-provisioned keys and refuses to overwrite an existing receipt.

## Boundaries that remain unverified

- The dashboard's BLAKE3 chain is session-local browser state. It is not a durable SCAR ledger and is not presented as one.
- mTLS is `NOT_RUN` until a trusted TLS terminator verification result is integrated.
- SPIFFE identity is `NOT_CONFIGURED` unless injected by a trusted identity bootstrap; no default identity is fabricated.
- RBAC is not implemented by client-side role buttons. Backend authorization remains authoritative.
- FIPS validation/certification is not claimed.

A successful ML-DSA-87 sign response means the backend verified the signature against the provisioned public key. It does not by itself prove TPM attestation, mTLS, a GateOne LEASE, durable SCAR persistence, or production readiness.
