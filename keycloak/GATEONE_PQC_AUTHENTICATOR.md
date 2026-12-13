# GATEONE PQC Authenticator — Device Attestation v2

**File:** `keycloak/gateone-pqc-authenticator.js`  
**Verifier:** `gateone_pqc_verifier.py`  
**Issuer helper:** `gateone_attestation_issuer.py`  
**Version:** v2  
**Owner:** AppelJr

## Protocol

Keycloak submits an `attestation_token` JSON string to the GateOne FastAPI verifier. The v2 token contains:

- `schema_version: gateone.device.attestation.v2`
- `hash_algorithm: BLAKE3-512`
- `signature_algorithm: ML-DSA-87`
- `payload` (node ID, timestamp, nonce)
- `tpm_quote`
- `digest` (BLAKE3-512 over the canonical payload **and TPM quote**)
- `signature` (ML-DSA-87 over the 64-byte digest)

The verifier checks the digest, ML-DSA-87 signature, freshness, and TPM quote. The public key is pinned locally through `GATEONE_PQC_PUBLIC_KEY_B64`; a public key carried by a client token is not trusted.

## Key custody

The verifier is verification-only. It does not generate, import, store, or export a private key. The issuer helper accepts an owner-controlled signer callback and refuses to issue a token without it. No key-generation fallback exists.

Required settings:

- `GATEONE_PQC_PUBLIC_KEY_B64`: provisioned trusted public key.
- `GATEONE_VERIFIER_TOKEN`: bearer token used by Keycloak.
- `GATEONE_AUDIT_LOG`: optional local audit file path.
- `GATEONE_VERIFIER_HOST`: defaults to `127.0.0.1`; use only an explicitly trusted internal interface if Keycloak is on another host.
- `GATEONE_VERIFIER_PORT`: defaults to `8444`.

Legacy files such as `~/.gateone/keys/dilithium_priv.key` are no longer read or used by the verifier. They are not automatically deleted; the owner must review and retire any legacy private key through a secure key-management procedure.

## Transport and controls

- mTLS is configured in the Keycloak authenticator using the client PKCS12 certificate and pinned CA.
- Bearer token is required for every verifier request.
- Connect/read timeouts are five and ten seconds.
- The verifier rate-limits requests to thirty per minute per client IP.
- Missing public key, invalid bearer token, unsupported token version, stale token, bad signature, or invalid TPM quote fails closed.

The verifier's local JSONL audit file is fsynced but is **not** the signed durable SCAR ledger. Durable SCAR is a separate component using BLAKE3-512 event hashes and an injected root-of-trust signer/verifier.

## Honest deployment status

**Status: NOT_PRODUCTION_READY**

The source path is implemented, but production use still requires owner-provisioned key material, TPM bridge validation, TLS/mTLS certificate deployment, Keycloak configuration, and an independent end-to-end run. The issuer signer callback and verifier public key must be from the same approved key lifecycle. The device-attestation token is separate from GateAuthorizationReceipt v1; do not reuse one token type as the other.
