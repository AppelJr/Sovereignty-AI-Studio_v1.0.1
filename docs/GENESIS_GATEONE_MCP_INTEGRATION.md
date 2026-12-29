# Genesis v3 → GateOne v2 → Sovereignty AI Studio MCP integration

## Authority and provenance

- Genesis v3 supplies an owner-signed task envelope. Its BLAKE3-512 digest binds the exact task intent, target, scope, expiry, policy epoch, and canonical payload digest. Genesis provenance does not authorize workspace access.
- The Studio MCP boundary verifies the Genesis envelope with the pinned owner ML-DSA-87 public key before considering a GateOne receipt.
- GateOne independently evaluates policy and issues a short-lived `sovereignty.gate.authorization.v2` receipt only after an ALLOW decision and an owner-controlled ML-DSA-87 signer callback.
- The v2 receipt binds `task_id`, the exact raw 128-character `task_digest`, `identity_id`, `capability_id`, explicit scopes, policy hash, provenance sequence, issue/expiry times, audiences, BLAKE3-512 digest, and ML-DSA-87 signature.
- Studio verifies the receipt against a pinned GateOne public key, exact Genesis digest, expected capability ID, owner identity, scope, and `sovereignty-ai-studio` audience. The receipt is consumed once.
- The MCP policy adapter independently checks the requested capability, mode, local-only attestation, and workspace boundary.
- A durable SCAR ledger records both the authorization decision and execution result before the MCP response is returned.

## Task binding

Every privileged MCP request includes:

1. `task_id`, equal to the Genesis envelope `envelope_id`.
2. The complete owner-signed Genesis v3 `task_envelope`.
3. The complete GateOne v2 `gate_authorization` receipt.
4. The operation-specific arguments, whose canonical BLAKE3-512 digest must equal the Genesis envelope's `constraints.payload_digest`.

The verifier also checks that the envelope's `intent`, `target`, and `constraints.scope` match the MCP operation. The GateOne receipt must carry the exact envelope digest, the mapped capability ID, and the matching operation scope. A valid receipt for a different task or payload is rejected.

| MCP tool | Required GateOne receipt scope | Expected capability ID |
|---|---|---|
| `workspace_list` | `workspace_list` | `cap-workspace-list` |
| `workspace_read` | `workspace_read` | `cap-workspace-read` |
| `workspace_analyze` | `workspace_analyze` | `cap-workspace-analyze` |
| `workspace_repo_status` | `workspace_repo_status` | `cap-workspace-repo-status` |

## Read-only Git inspection boundary

The workspace status/log helpers are read-only subprocess calls. They use fixed Git argument arrays (never shell interpolation), place `--no-optional-locks` before the subcommand, and set:

- `GIT_OPTIONAL_LOCKS=0`
- `GIT_CONFIG_NOSYSTEM=1`
- `GIT_CONFIG_GLOBAL=/dev/null`
- `GIT_TERMINAL_PROMPT=0`

This prevents optional index refresh writes and credential prompts during status inspection. The helpers expose only explicitly defined read operations; they do not expose add, commit, checkout, reset, push, merge, or deployment.

## Required local configuration

- `SOVEREIGN_OWNER_ID`: exact owner identity bound into both Genesis envelope and GateOne receipt.
- `GENESIS_MLDSA87_PUBLIC_KEY_B64`: trusted owner Genesis v3 ML-DSA-87 public key.
- `GATEONE_MLDSA87_PUBLIC_KEY_B64`: trusted GateOne v2 ML-DSA-87 public key.
- `SOVEREIGN_ROOT_PROVIDER=module:factory`: trusted local Python provider factory. The returned object must expose `sign(bytes) -> bytes` and `verify(bytes, signature) -> bool`.
- `SOVEREIGN_SCAR_LEDGER_PATH`: optional absolute path; defaults to `~/.sovereignty-ai-studio/mcp-scar-v2-blake3.jsonl`.
- `SOVEREIGNTY_GATE_RECEIPT_DB`: optional replay database path; defaults to `~/.sovereignty-ai-studio/gate-receipts.sqlite3`.
- Install the optional PQC backend with `python -m pip install -r requirements-pqc.txt`.

The repository does not generate, store, or export a signing key. If either public key, owner identity, PQC backend, or root-of-trust provider is unavailable, privileged workspace tools deny. The public `sovereignty_status` tool reports verifier and SCAR readiness without reading workspace files.

## SCAR and cryptographic boundaries

Durable SCAR record version 2 uses BLAKE3-512 event hashes and an injected root-of-trust signer/verifier. The ledger fsyncs each append and verifies the full chain and signatures on reopen. The hash chain is not itself a signature; the injected root provider supplies the event signature.

The test suite uses ephemeral ML-DSA-87 keypairs for Genesis and GateOne receipt verification and a test-only HMAC root for durable-ledger mechanics. Those test keys are not production credentials. Production requires the trusted local root provider.

The prior SHA-256 SCAR record format is not silently migrated. Version 2 rejects version 1 records; preserve historical files for their matching verifier.

## Separate TPM attestation service

The existing TPM quote/device-attestation verifier remains a separate trust domain. Its attestation token is not a GateAuthorization receipt. The two formats, key roles, and verification paths are intentionally not conflated.

## Current operational state

The branch implements local verification of Genesis v3 task provenance, GateOne v2 authorization, exact payload binding, replay prevention, local capability enforcement, and durable SCAR recording. CI must execute the new conformance tests on this exact branch before a PASS claim. Production workspace operations remain blocked until the owner supplies both public keys and a real root-of-trust provider. No deployment, private-key generation, network listener, or repository mutation is performed by this integration.
