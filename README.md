[![CI](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/ci.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/ci.yml)
[![Repository Watchdog](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/repository-watchdog.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/repository-watchdog.yml)
[![Pylint](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/pylint.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/pylint.yml)
[![Python CI](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/python-ci.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/python-ci.yml) [![Quart App CI](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/Quart.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/Quart.yml)
[![ara-hardened-unit-ci-local](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/ara-hardened-ci.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/ara-hardened-ci.yml) [![Diamond Lattice 5D Core v0.1](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/Diamond_5D_Memory_Core.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/Diamond_5D_Memory_Core.yml) [![SCAR.yml — Sovereign Compliance Audit Record](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/scar.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/scar.yml) [![OAuth Generator](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/sovereign-oauth-generator.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/sovereign-oauth-generator.yml) [![Node.js CI](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/node.js.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/node.js.yml) [![SCAR.yml — Sovereign Compliance Audit Record](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/scar.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/scar.yml) [![sovereign-guard](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/sovereign-guard.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/sovereign-guard.yml) [![Dependency Health](https://dependabot-badges.githubapp.com/badges/compatibility_score?dependency-name=pytest&package-manager=pip&previous-version=9.1.1&new-version=9.2.0)](https://docs.github.com/en/github/managing-security-vulnerabilities/about-dependabot-security-updates#about-dependabot-security-updates) [![Sovereign Static Security Gate (native runner)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/CodeQL.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/CodeQL.yml) [![Ara](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/Ara.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/Ara.yml) [![Docker](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/Sovereignty-0ne/Sovereignty-AI-Studio_v1.0.1/actions/workflows/docker-publish.yml)
# Sovereignty AI Studio
# @claude @codex @copilot @Ara @grok @duckai @xAI @ChatGPT @DevAssist420
## 👉👉👉
## This is the dedicated base branch. All changes by Claude Grok/Ara xAI/Grok DuckAI GPT/Codex Copilot must be made in their dedicated branch. Do not push directly to base branch. Create a Pull Request for review.
## 👈👈👈
# @claude @codex @copilot @grok @duckai @xAI
(the @ doubles are on purpose) to understand lanes
## Sovereignty AI Studio is a self-hosted, offline-first AI control surface and supporting service stack. The primary user interface is the KODER dashboard in [`DevAssist420SGHv119.html`](DevAssist420SGHv119.html); Python and Node services provide local routing, agent orchestration, and optional self-hosted integrations.

## Runtime governance

The canonical runtime modes are **LOCAL**, **HYBRID**, and **ONLINE**. LOCAL is the default and device-offline/loopback-only. HYBRID and ONLINE require explicit deployment-owner authorization and must not be inferred from legacy names.

Runtime artifacts are classified as **canonical**, **derived**, or **external**. Canonical artifacts define the runtime contract; derived artifacts are generated or secondary representations; external artifacts require explicit authorization before execution or ingestion.

### Artifact classification

| Class | Authority | Role |
| --- | --- | --- |
| **canonical** | yes | Source of truth. Authorizes decisions, promotions, and trust. Mutations require Human Owner authorization and MUST emit a SCAR / audit record. |
| **derived** | no | Projections from canonical state. Useful for dashboards and reports. MUST NOT authorize actions or be treated as runtime truth. |
| **external** | no | Data from outside the sovereign boundary. MAY inform reasoning. MUST NOT authorize actions, alter policy, or become canonical without explicit Human Owner promotion. |

**Examples**

- **canonical:** policy manifests, identity records, trust anchors, SCAR ledger, `config/runtime-coherence.json`, capability / admission policy, branch registry and promotion contracts
- **derived:** dashboard projections, caches, reports, aggregated metrics, alert summaries
- **external:** Git mirrors, provider metadata, imported files, third-party scan results, cloud listing / API inventory

**Invariants**

```text
Dashboard state             ≠  Runtime truth
GitHub repository listing   ≠  Authorized integration
Provider metadata           ≠  Policy
Derived report              ≠  SCAR evidence
External input              ≠  Authority
```

**Promotion rule**

External or derived material becomes canonical only through:

```text
Human Owner intent
        →
Policy / capability decision
        →
GateOne resolution
        →
SCAR evidence record
        →
Canonical artifact
```

Silent promotion is forbidden. Network availability is not authorization.

The primary local dashboard/runtime path is **PHPWin** -> Python bridge -> Node bridge. Status endpoints must report `UNAVAILABLE`, `DENY`, or `REQUIRE_APPROVAL` rather than claiming an unavailable capability is active.

## Canonical runtime map

```text
DevAssist420SGHv119.html
  -> START_SERVER.sh
      -> static dashboard :9898
      -> python3_bridge.py :9897
      -> server.js         :9899
  -> frontend/runtime/transport.js
  -> frontend/runtime/hawking-channel.js
  -> frontend/runtime/sg-hawking-integration.js
  -> frontend/runtime/sghv119-bootstrap.js
  -> integration/repository-registry.json
```

`config/runtime-coherence.json` is the source of truth for the dashboard, launcher, bridge paths, ports, aliases, and legacy/separate-runtime classification.

Compatibility launchers remain aliases; they are not additional runtime owners. Historical servers, alternate dashboards, security experiments, and deployment examples must be explicitly classified before they are wired into the canonical path.

## What is included

- **KODER dashboard:** a plain HTML, CSS, and JavaScript control surface.
- **Python bridge:** local AI and orchestration services on port `9897`.
- **Node bridge:** HTTP/API proxy on port `9899`.
- **MCP server:** an offline JSON-RPC server over stdio with workspace-bounded tools.
- **Self-hosted stack:** Docker Compose definitions for the backend, database, Redis, gateway, and optional services.
- **Hawking channel:** one local-first encrypted channel boundary with explicit trust verification.
- **Repository registry:** provider-neutral, symmetric integration metadata for participating repositories.

## Parallel repository integration

The twelve-repository integration registry and offline dependency planner are documented in [Parallel Repository Integration](docs/PARALLEL_REPOSITORY_INTEGRATION.md). Run `python3 scripts/parallel_repository_runtime.py` to inspect local checkouts and dependency layers. This is a non-executing preflight; registry entries marked `Adapter unbound` are not wired to live execution and must not be described as integrated.

## Development checks

```bash
python3 scripts/validate-runtime-coherence.py
python3 scripts/report-dashboard-duplicates.py
node frontend/scripts/test-sghv119-ownership.js
bash scripts/local-ci.sh
```

The local CI checks are offline-first and fail closed. They do not install packages, contact providers, publish artifacts, create keys, or modify the dashboard during validation.

## Network and deployment modes

The default runtime is offline and loopback-only. Networked modes are explicit deployment-owner policy:

| Mode | Behavior |
| --- | --- |
| `offline` / `LOCAL` | Default. Loopback-only; no external or LAN requests. |
| `hybrid` / `HYBRID` | Loopback plus explicitly authorized hosts. |
| `online` / `ONLINE` | Remote traffic only when explicitly enabled by deployment policy. |

Provider selection is configurable and remains the deployment owner’s choice. Missing or unauthorized capabilities must report `UNAVAILABLE`, `DENY`, or `REQUIRE_APPROVAL` rather than silently substituting another provider.

## Security and ownership

- Do not commit credentials, API keys, certificates, private keys, or private state.
- Keep core workflows functional without external services where possible.
- Use loopback-only development defaults and explicit consent for networked operation.
- Do not treat a listed repository as authorized or active without a real contract and health check.
- Preserve the dedicated branch rule and use pull requests for review.
- Review [SECURITY.md](SECURITY.md), [offline runtime policy](docs/OFFLINE_RUNTIME.md), and [runtime coherence](docs/architecture/RUNTIME_COHERENCE.md) before deployment.

## Genesis v3 / GateOne authorization integration

See [Genesis → GateOne → Studio MCP integration](docs/GENESIS_GATEONE_MCP_INTEGRATION.md).

The local MCP server verifies Genesis v3 task envelopes and GateOne v2 authorization receipts, including exact task/payload/capability binding and one-use replay protection. It records durable SCAR events with BLAKE3-512 hash-chain integrity; the hash chain is not itself a signature. Production workspace access remains fail-closed until the owner supplies the trusted Genesis and GateOne public keys and a real root-of-trust provider through `SOVEREIGN_ROOT_PROVIDER`. [PR #33](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/pull/33) adds the v3/v2 path and read-only Git invocation guards. Its configured CI checks passed on the code head before this evidence-documentation sync; that does not establish live production key provisioning or a production SCAR signer. See [CI Evidence](docs/CI_EVIDENCE.md).

The separate TPM device-attestation verifier is now public-key-only and uses the v2 BLAKE3-512 + ML-DSA-87 token profile. It does not generate or persist private keys. Its JSONL audit file is not the durable SCAR ledger.

## CI Evidence

See [CI Evidence](docs/CI_EVIDENCE.md) for exact run IDs, commit pins, and scope limits. A green workflow is not treated as a pass for capabilities it does not execute.

### Parallel-12 integration checkpoint — 2026-12-29

- [Studio integration PR #33](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/pull/33) passed all 24 reported PR check-runs on code head `c248c001fc118b2ae49042d38842b2b04d9c8d87`. Key evidence: [Python and Node Build](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340081), [GateOne Receipt and SCAR PQC Build](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340108), [Docker build and contract gate](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340089), and [CodeQL Advanced](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340113).
- The checks validate the configured Genesis v3 / GateOne v2 tests, receipt replay and payload-binding cases, SCAR availability preflight, and read-only Git guards. They do not prove live production service connectivity, owner-key provisioning, a production SCAR root signer, all-twelve production adapters, or a native iOS build.
- Federation topology follows the shared dependency graph: only task-required participants are invoked. It is not a fixed 60-pipeline execution model or one pipeline per repository. The [canonical Genesis company-pipes contract](https://github.com/AppelJr/Genesis/blob/main/integration/sovereignty-pipes/company-pipes.json) currently identifies four provider lanes (OpenAI, Anthropic, xAI, and local); the three remote drivers are documented as present but not yet bound to the DevAssist420 inference path.
- The [federation manifest](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/blob/integration/parallel-12-runtime-wiring-20261229/integration/parallel-12/federation-manifest.json), [registry](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/blob/integration/parallel-12-runtime-wiring-20261229/integration/parallel-12/registry.json), and [crypto profile](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/blob/integration/parallel-12-runtime-wiring-20261229/integration/parallel-12/crypto-profile.json) provide direct links to the twelve-repository pin set, current open PR inventory, CI evidence, and the separate ULPA supporting-repository head. No merge, deployment, or Knowledge Seal is authorized.


## Provider-Machine Accountability Contract — 2026-12-22

AI-assistant-initiated project operations MUST identify the acting machine principal as:

```text
principal_type: provider-machine
principal_id: provider-machine:openai/chatgpt
display_label: Provider Machine
human_owner: Derek (owner authority; not the machine signer)
github_actor: AppelJr
```

The provider-machine label makes the assistant's operational responsibility explicit. It is not a human identity, owner authority, GitHub account, or claim that the assistant holds the owner's private key.

Identity, authorization, and provenance are separate dimensions and MUST NOT be collapsed:
1. **Identity:** which principal executed the operation.
2. **Authorization:** which owner decision and policy granted the exact capability, scope, branch, and time window.
3. **Provenance:** which provider/model, runtime, tool, repository, branch, commit, and evidence produced the result.

DevAssist420 coordinates; it does not grant authority. Human Owner remains final authority.

Every state-changing provider-machine action MUST emit a durable append-only receipt containing principal ID, provider and exact model ID (or `UNAVAILABLE`), action/tool, target resource, repository/branch/base and resulting commit, owner authorization reference, policy/capability/scope, provenance reference, UTC timestamp, result, and signature metadata only when computed and independently verified. Receipts MUST NOT contain prompts, completions, secrets, private keys, or private-vault content. ULPA records invocation accounting separately with opaque references.

### Provider-machine key lifecycle

The provider-machine principal has a reserved role identity, but its signing key is currently **NOT_PROVISIONED**.

- Generate a separate keypair inside the authorized runtime/HSM/enclave.
- Never reuse the Human Owner's Ed25519 key.
- Never commit a private key or place it in documentation.
- Register the public key, fingerprint, algorithm, key ID, validity period, revocation state, and verifier policy.
- Until independent verification succeeds, machine receipts MUST remain unsigned/unsealed.

### Owner-supplied seal evidence

The owner supplied a December 22, 2026 device transcript reporting SHA3-512 hashing and successful OpenSSH Ed25519 verification for the artifact (`file` namespace), SCAR receipt (`scar` namespace), and final seal manifest (`scar` namespace). The reported final manifest digest is:

```text
2bea057829a468bd92f502bcd94bc44896c4d211ffea8caa86d27a67672c749cb0306353c278da80a501715ad5b6f4ec7e6d88a352db081ebfe1b4bcf0ce8471
```

The owner signer is reported as `Derek`, fingerprint `SHA256:SJnfIL40HIANkOq52twnHOpAkPMvfVTppFPN8hfDRq0`. This evidence authenticates only the named owner artifacts. It does not provision or authenticate the separate provider-machine key and does not establish runtime-wide SCAR signing.

### Implementation status

This contract is documented. Runtime-wide action interception, durable provider-machine receipts, provider-machine key generation/registration, signed receipt verification, and independent SCAR anchoring remain **NOT_IMPLEMENTED / NOT_PROVISIONED** until demonstrated by code and tests. Dashboard projections are derived views and MUST NOT create authorization or claim verification by themselves.


## SCAR device-signature evidence — 2026-12-29

**Correction: the owner-provided device event is signed and its Ed25519 signature was successfully verified. It must not be described as unsigned, awaiting signature, or signature-unverified.**

Evidence supplied from the owner's iSH terminal:

- Evidence reference: `device-scar-001` (event timestamp `2026-12-11T14:03:00Z`).
- Signature: SSHSIG / Ed25519, namespace `scar`; detached signature file `event.json.sig`.
- Verification: `ssh-keygen -Y verify` returned `Good "scar" signature for Derek` with key fingerprint `SHA256:SJnfIL40HIANkOq52twnHOpAkPMvfVTppFPN8hfDRq0` — **PASS**.
- Event-byte digest: SHA-256 `5f871b11155e1c0f3240766b58960213644a63e1cdd99490f0ab5a86c5af8f25`; `sha256sum -c` returned `event.json: OK` — **PASS**.
- Bundle integrity: `bundle.sha256` verification returned OK for `event.json`, `event.json.sig`, `allowed_signers`, and `verification.txt` — **PASS**.

These results establish the signature and the listed SHA-256 file-integrity checks for the supplied device evidence. They do **not** establish other properties:

| Property | Evidence status |
|---|---|
| Device event Ed25519 signature | **SIGNED / VERIFIED — PASS** |
| Event and bundle SHA-256 integrity checks | **PASS** |
| Provider token/billing measurement | **PENDING_MEASUREMENT** (event payload) |
| Persistent SCAR ledger append/read-back | **NOT_ESTABLISHED** |
| BLAKE3 event hash / chain finalization | **NOT_ESTABLISHED** |
| Merkle inclusion proof | **NOT_ESTABLISHED** |
| ML-DSA-87 signature on this SCAR event | **NOT_ESTABLISHED** |
| ML-DSA-87 + Ed25519 dual-signature on this SCAR event | **NOT_ESTABLISHED** |

Do not transfer the Ed25519 PASS to ledger persistence, BLAKE3, Merkle, ML-DSA-87, or ULPA accounting. Conversely, do not downgrade this verified Ed25519 signature to `UNSIGNED` because those separate controls remain open. GateOne task-authorization ML-DSA-87 evidence is a distinct artifact and is not proof of ML-DSA-87 signing of this SCAR event.

Provenance note: this status records the owner's supplied terminal transcript; it is not a claim that this repository independently re-ran verification or that the event has been appended to a repository ledger. Preserve the original event bytes and signature unchanged.
