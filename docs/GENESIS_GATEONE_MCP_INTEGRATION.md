# Genesis v3 → GateOne → Sovereignty AI Studio MCP integration

## Authority and provenance

- Genesis v3 supplies task provenance and an owner-approved task envelope. Genesis does not authorize workspace access.
- GateOne verifies the Genesis envelope and issues a short-lived `sovereignty.gate.authorization.v1` receipt only after an ALLOW decision and only when an owner-controlled ML-DSA-87 signer callback is supplied.
- The receipt binds task ID, authorization ID, actor ID, capability ID, explicit scopes, policy hash, issue/expiry times, audiences, BLAKE3-512 digest, and ML-DSA-87 signature.
- Studio verifies the GateOne receipt against a pinned public key and consumes it once for the `sovereignty-ai-studio` audience.
- The MCP policy adapter independently checks the requested capability, mode, local-only attestation, and workspace boundary.
- A durable SCAR ledger records both the authorization decision and execution result before the MCP response is returned.

## Read-only Git inspection boundary

The workspace status/log helpers are read-only subprocess calls. They use fixed Git argument arrays (never shell interpolation), place `--no-optional-locks` before the subcommand, and set:
- `GIT_OPTIONAL_LOCKS=0`
- `GIT_CONFIG_NOSYSTEM=1`
- `GIT_CONFIG_GLOBAL=/dev/null`
- `GIT_TERMINAL_PROMPT=0`

This prevents optional index refresh writes and credential prompts during status inspection. The helpers expose only the explicitly defined read operations; they do not expose add, commit, checkout, reset, push, merge, or deployment.

The BLAKE3-512 SCAR ledger is an append-only integrity hash chain. It is not an ML-DSA signature, a public-key proof, or a remote anchor. The receipt verifier's ML-DSA-87 signature check is a separate control.

## Required local configuration

- `SOVEREIGN_OWNER_ID`: exact owner identity bound into the receipt.
- `GATEONE_MLDSA87_PUBLIC_KEY_B64`: trusted GateOne ML-DSA-87 public key.
- `SOVEREIGN_ROOT_PROVIDER=module:factory`: trusted local Python provider factory. The returned object must expose `sign(bytes) -> bytes` and `verify(bytes, signature) -> bool`.
- `SOVEREIGN_SCAR_LEDGER_PATH`: optional absolute path; defaults to `~/.sovereignty-ai-studio/mcp-scar-v2-blake3.jsonl`.
- `SOVEREIGNTY_GATE_RECEIPT_DB`: optional replay database path; defaults to `~/.sovereignty-ai-studio/gate-receipts.sqlite3`.
- Install the optional PQC backend with `python -m pip install -r requirements-pqc.txt`.

The repository does not generate, store, or export a signing key. If the GateOne public key, owner identity, PQC backend, or root-of-trust provider is unavailable, privileged workspace tools deny. The public `sovereignty_status` tool reports the verifier and SCAR readiness state without reading workspace files.

## Capability scopes

| MCP tool | Required GateOne receipt scope |
|---|---|
| `workspace_list` | `workspace_list` |
| `workspace_read` | `workspace_read` |
| `workspace_analyze` | `workspace_analyze` |
| `workspace_repo_status` | `workspace_repo_status` |

The MCP tool request must include the Genesis task ID and the complete GateOne receipt. The verifier checks the receipt audience, task ID, configured owner, requested scope, canonical BLAKE3-512 digest, ML-DSA-87 signature, expiry, and one-use replay state.

## SCAR and cryptographic boundaries

Durable SCAR record version 2 uses BLAKE3-512 event hashes and an injected root-of-trust signer/verifier. The ledger fsyncs each append and verifies the full chain and signatures on reopen. The hash chain is not itself a signature; the injected root provider supplies the event signature.

The test suite uses an ephemeral ML-DSA-87 key for receipt verification and a test-only HMAC root for durable-ledger mechanics. Those test keys are not production credentials. Production requires the trusted local root provider.

The prior SHA-256 SCAR record format is not silently migrated. Version 2 rejects version 1 records; use a new versioned ledger path and preserve historical files for their matching verifier.

## Separate TPM attestation service

The existing TPM quote / device-attestation verifier remains a separate trust domain. Its attestation token is not a GateAuthorization receipt. The two formats, key roles, and verification paths are intentionally not conflated.

## Current operational state

The source code and CI contract now implement the receipt verifier, replay store, MCP capability binding, and durable SCAR adapter. The production stdio server still denies workspace operations until the owner supplies the local ML-DSA public key and a real root-of-trust provider. No deployment, private-key generation, network listener, or repository mutation is performed by this integration.


## Cross-repository binding manifest

The exact repository branches, commit SHAs, PR numbers, CI evidence states, and dependency edges are recorded in `integration/parallel-12/binding-manifest.json`. The manifest is not self-signed and does not contain a self-referential digest.

To create the separate signed SCAR row after the owner root provider is configured:

After the owner has exported the actual `SOVEREIGN_OWNER_ID` and `SOVEREIGN_ROOT_PROVIDER` values for the trusted local signing provider, run:

```bash
python3 scripts/attest_binding_manifest.py
```

The script computes BLAKE3-512 over canonical manifest JSON and appends a `REPOSITORY_BINDING_MANIFEST` event to a version-two durable SCAR ledger. It exits BLOCKED if the owner identity or trusted root provider is missing. The test suite uses an HMAC test root only to validate the persistence mechanics; it is not a production key.
