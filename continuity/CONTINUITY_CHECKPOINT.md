# CONTINUITY CHECKPOINT — Sovereignty Unified Lifecycle
**Phase:** Hydration / Rehydration / Dehydration
**Date:** 2026-12-31
**Status:** CHAIN_LINK_ACTIVE

## The Three Phases

### Hydration (cold start)
Load the sealed checkpoint from the strongest available link. Verify BLAKE3-512 digest of the checkpoint payload. If valid, reconstruct in-memory state: authority map, crypto profile, vault references, SCAR head. No execution until verification passes.

### Rehydration (recovery after a snapped link)
When any single component fails or is replaced, the remaining chain carries the canonical state. Rehydration pulls the latest verified SCAR head + GateOne receipt from any surviving link (GitHub Collaboration branch, iPhone Secure Enclave, local SQLite). The failed link is quarantined, not deleted. Once repaired, it is brought back in under the same checkpoint — no rebuild from scratch.

### Dehydration (seal and persist)
Before session end or before any risky operation: serialize canonical state (JCS-RFC8785), digest BLAKE3-512, sign ML-DSA-87 via Secure Enclave, append to SCAR, push to all surviving links. Dehydration is the inverse of hydration — what comes out must go back in identically.

## Locked Authority Call Path

```
Human Owner
  → Genesis (task envelope, NO authority)
  → Risk Engine (evidence only, no dispatch)
  → GateOne (SOLE final task-bound authorization receipt, ML-DSA-87)
  → Sovereignty-AI-Gate (validate + enforce only, cannot mint)
  → DevAssist420 (dispatch inside verified receipt scope)
  → GitSovereign (BLAKE3-512 integrity-only, no signature claim)
```

## Canonical Crypto Profile

- **ML-DSA-87** — primary post-quantum signatures (Secure Enclave hardware root)
- **ML-KEM-1024** — post-quantum key encapsulation
- **SLH-DSA** — hash-based signature fallback (lattice-independent)
- **Falcon** — additional PQ signature capability
- **XChaCha20-Poly1305** — authenticated encryption
- **Argon2id** — password-based key derivation
- **BLAKE3-512** — CANONICAL SCAR event digest (NOT 256, NOT SHA-2)
- **Shamir SSS** — secret splitting and recovery ONLY (not identity, not authorization)
- **AES-256-GCM** — vault encryption
- **Ed25519** — companion signature

SHA-256 appears NOWHERE in an active path. Any component shipping SHA-2 fails closed at review.

## Secure Enclave Root

CryptoKit SecureEnclave holds non-exportable ML-DSA-87 and ML-KEM-1024 keys. P256 enclave key serves as hardware root deriving domain-separated subkeys. Vault material sealed AES-256-GCM, keychain this-device-only. No private key export. No software fallback for signing.

## Chain Resilience Rule

You are only as strong as your weakest link — but when the weakest link snaps and is kicked out, the REST OF THE CHAIN STILL STANDS. Surviving links carry canonical state. The snapped link is quarantined. On repair, it rejoins under the same checkpoint. Nothing collapses because one link failed.

## Cross-Leg Conformance

Apple CryptoKit (device) / Python liboqs (gateway+verification) / Swift Crypto (fallback) share ONE parameter set and ONE test-vector suite. A signature from the phone verifies in Python. A ciphertext sealed in Python opens on device. Parameter drift = unverifiable chain = DENY.

---
*This checkpoint is the continuity contract. Hydrate from it. Rehydrate through it. Dehydrate into it.*
