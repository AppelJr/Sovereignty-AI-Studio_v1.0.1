# CI Evidence — Organization Repository

**Current base branch:** `Collaboration`  
**Current base HEAD:** `83773500df217cd110f5975842d3123a381c9c64`  
**Historical base review HEAD:** `aede1aa5f36985cafeedfb83471c64fd2ee959a2`

## 2026-12-29 Parallel-12 Studio integration PR #33

- PR: [#33 — Genesis v3 / GateOne v2 Studio MCP integration](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/pull/33)
- Branch: `integration/parallel-12-runtime-wiring-20261229`
- Code head checked: `c248c001fc118b2ae49042d38842b2b04d9c8d87`
- Result: **24/24 PR check-runs completed successfully** on that code head.
- Key workflow runs:
  - [Python and Node Build — 52641340081](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340081)
  - [GateOne Receipt and SCAR PQC Build — 52641340108](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340108)
  - [Docker build and contract gate — 52641340089](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340089)
  - [Dependency Health — 52641340106](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340106)
  - [CodeQL Advanced — 52641340113](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340113)
  - [Node.js CI — 52641340122](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340122)
  - [SCAR Evidence Availability Reporting — 52641340087](https://github.com/AppelJr/Sovereignty-AI-Studio_v1.0.1/actions/runs/52641340087)

The branch tests cover Genesis v3 envelope verification, GateOne v2 receipt verification, exact payload/capability binding, replay prevention, durable SCAR availability, and read-only Git inspection. The tests use ephemeral ML-DSA-87 keypairs and a test-only HMAC root for ledger mechanics. They do not provision production keys, prove a production ML-DSA SCAR signer, or establish live cross-repository provider execution. Production workspace operations remain fail-closed until the owner supplies both trusted public keys and a real root-of-trust provider. No merge, deployment, or Knowledge Seal is authorized.

## Main-branch evidence

| Workflow | Run | Result | What the log actually establishes |
|---|---:|---|---|
| CI | #1035 | SUCCESS, limited | Bash syntax checks and Python version/pip upgrade only. No Python test suite ran. This is not a Python test PASS. |
| Python CI | #1040 | SUCCESS, limited | Ran `tests/test_crypto_realness.py` and other listed tests, but did not install `liboqs-python` or execute the GateOne receipt tests. The ML-DSA-87 sign/verify path was NOT_RUN. |
| rust-clippy analyze | #85 | FAIL | Rust static-analysis failure on base branch. |
| njsscan sarif | #84 | FAIL | Node security scan failure on base branch. |
| Node Bridge CI | #210 | SUCCESS | The configured Node bridge job completed. |
| CodeQL Advanced | #507 | SUCCESS | The configured CodeQL job completed. |

## Remediation branch evidence

**Branch:** `codex/authority-runtime-security-remediation`  
**Reviewed head:** `8e920c14fbb7af7abb98a1db8bb1f8b1d3620c7a`

At the time of this record:
- rust-clippy analyze #96: SUCCESS.
- njsscan sarif #98: SUCCESS.
- Shell and Node CI #1046: SUCCESS.
- Node.js CI #1003: SUCCESS.
- Node Bridge CI #220: SUCCESS.
- Python CI #1051: IN_PROGRESS.
- GateOne Receipt and SCAR PQC Integration #80: IN_PROGRESS.
- CodeQL Advanced #518: IN_PROGRESS.
- Dependency Health #1046: PENDING.
- Docker #441: IN_PROGRESS.

No PASS is claimed for the PQC receipt suite until the actual job completes and its logs show ML-DSA-87 execution with zero skips.

## Changes in the remediation branch

- Install pinned `requirements-pqc.txt` with Python 3.12.
- Replace `pytest.importorskip("oqs")` with mandatory `import oqs` in the GateOne/ML-DSA tests.
- Add an ephemeral ML-DSA-87 sign/verify round-trip test; its test key is memory-only and never persisted.
- Require the GateOne receipt, attestation, MCP, and read-only Git tests to execute with zero skips.
- Add a JUnit gate that fails on zero tests, skips, failures, or errors.
- Add `--no-optional-locks`, `GIT_OPTIONAL_LOCKS=0`, `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=/dev/null`, and `GIT_TERMINAL_PROMPT=0` to read-only Git subprocesses.
- Add regression tests for those Git invocation constraints.
- Replace the approval-agent's placeholder `npm test` command with executable Node tests.

The base branch remains unchanged until the PR is reviewed and merged.