# Parallel-12 Integration Host

This repository branch is the integration host for the twelve AppelJr repositories.

## Current implementation

- `registry.json`: canonical twelve-repository map and dependency stages.
- `coordinator.py`: explicit adapter registry, task-bound authorization check,
  preflight gate, concurrent execution within a stage, cancellation on failure,
  and evidence digest binding.
- `test_coordinator.py`: coordinator boundary tests.

The coordinator does not import arbitrary repository modules, run shell commands,
start servers, access provider APIs, or merge branches. Each adapter must be
registered by a reviewed integration layer. Missing adapters block the stage.

## Stage order

1. Control: Genesis, GateOne, Sovereignty-AI-Gate, Risk Engine.
2. Parallel analysis: model router, ISO-UNC-AI, ML-DSA native binding.
3. Governed operations: Git-Sovereign and client-side cloud sealing.
4. Clients: DevAssist420 and NeuralScene iOS.
5. Host integration: Studio dashboard, bridge, and evidence display.

## Current adapter status

The coordinator is a fail-closed orchestration shell. Its adapter registry is
explicit, but this branch does not yet contain production-bound service adapters
for the twelve repositories. The coordinator tests use controlled test
adapters; those tests do not prove that the live services are connected.

The Studio MCP boundary is a separate, concrete integration path. This branch
adds owner-signed Genesis v3 task-envelope verification, GateOne v2 receipt
verification, exact payload/capability binding, replay rejection, and durable
SCAR recording. Its new conformance tests must pass before this path is marked
verified. Production operations remain blocked until the owner supplies the
Genesis and GateOne public keys and a real SCAR root provider.

Risk Engine runtime startup remains BLOCKED. DevAssist420 main-branch runtime
verification remains FAIL pending its existing repair PRs. NeuralScene native
iOS build/test evidence is NOT_RUN. Do not treat repository CI, a manifest
mirror, or a dashboard projection as proof of live service binding.

## Local verification

From this directory:

```bash
python3 -m pytest -q
```

Then run repository-native checks in each affected checkout. Do not promote
until all stage-specific tests and cross-repository evidence checks pass.


## Reconciled ecosystem baseline — 2026-12-29

- `registry.json`: the twelve repository IDs and stage dependencies used by the coordinator.
- `federation-manifest.json`: current AppelJr repository identities, corrected Grok/ISO/GitSovereign names, fork/source lineage, protected default branches, exact integration refs, open PRs, and observed main-branch CI evidence.
- `crypto-profile.json`: shared policy for ML-DSA-87 (FIPS 204), ML-KEM-768 (FIPS 203), SLH-DSA (FIPS 205 with explicit parameter selection), BLAKE3-512 evidence/SCAR hashing, and the separate ULPA-BLAKE3-256-V1 accounting ledger.
- JSON schemas and `test_federation_manifest.py` validate the registry baseline. The previous `binding-manifest.json` is retained as a superseded historical record.

A matching branch name is not proof of synchronization. Missing workflow evidence remains NOT_RUN or UNPROVEN. HMAC is a symmetric MAC, not a public-key signature or PQC: HMAC-based owner identity, authorization, provenance, or SCAR signer paths are prohibited and must migrate to ML-DSA-87. Legitimate symmetric MAC use is not mechanically replaced. Ed25519 is not a PQC fallback; it is permitted only as a separately identified companion when the SCAR contract requires dual signatures.

No private key belongs in this repository or in SCAR. Missing PQC providers or algorithms fail closed. This PR does not authorize merge, default-branch writes, deployment, production key generation, or Knowledge Seal.

## Current repair record — 2026-12-29

- Genesis PR #10 is recorded by GitHub as merged by AppelJr. Genesis main CI verified the finalized two-event SCAR chain (69 tests passed). This manifest records that owner-account event; it does not authorize further merges or deployment.
- Registry mirrors are being synchronized from Genesis main. The current open PR inventory is embedded in `federation-manifest.json`.
- The Studio MCP path is being upgraded from GateOne v1 to GateOne v2 and now requires a verified Genesis v3 envelope before the GateOne receipt. CI is being wired to execute these tests.
- ULPA remains a separate invocation-accounting ledger with `ULPA-BLAKE3-256-V1`; its Git repository object format remains SHA-256. Those are distinct fields and must not be conflated.
