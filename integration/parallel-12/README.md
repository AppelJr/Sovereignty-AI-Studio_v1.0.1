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

The integration branch contains initial adapters for Genesis, GateOne, the Gate
contract bridge, Risk Engine, model fan-out, ISO evidence validation, DevAssist420
authorization middleware, and cloud sealing. ML-DSA is at binding-contract
stage; Git-Sovereign is blocked pending a source adapter API. NeuralScene has a
read-only evidence overlay, not a connected runtime feed.

These distinctions are intentional. A contract or UI component is not a live
service integration.

## Local verification

From this directory:

```bash
python3 -m pytest -q
```

Then run repository-native checks in each affected checkout. Do not promote
until all stage-specific tests and cross-repository evidence checks pass.


## Reconciled ecosystem baseline — 2026-12-18

- `registry.json`: the twelve repository IDs and stage dependencies used by the coordinator.
- `federation-manifest.json`: current AppelJr repository identities, fork/source lineage, default branches, integration refs, exact baseline commit pins, open PRs, and observed CI evidence.
- `crypto-profile.json`: shared policy for ML-DSA-87 (FIPS 204), ML-KEM-768 (FIPS 203), SLH-DSA (FIPS 205 with explicit parameter selection), and BLAKE3-512.
- JSON schemas and `test_federation_manifest.py` validate the registry baseline. The previous `binding-manifest.json` is retained as a superseded historical record.

A matching branch name is not proof of synchronization. Missing workflow evidence remains NOT_RUN or UNPROVEN. HMAC is a symmetric MAC, not a public-key signature or PQC: HMAC-based owner identity, authorization, provenance, or SCAR signer paths are prohibited and must migrate to ML-DSA-87. Legitimate symmetric MAC use is not mechanically replaced. Ed25519 is not a PQC fallback; it is permitted only as a separately identified companion when the SCAR contract requires dual signatures.

No private key belongs in this repository or in SCAR. Missing PQC providers or algorithms fail closed. This PR does not authorize merge, default-branch writes, deployment, production key generation, or Knowledge Seal.
