# CI Evidence — Personal Repository

**Reviewed base branch:** `main`  
**Reviewed base HEAD:** `5e19a65d6b11c0e2a5d668f52c60d2130643c78d`

## Main-branch evidence

No workflow run was returned for the exact current main HEAD during this review. Current main CI status is therefore **NOT_VERIFIED**. Older workflow runs are not evidence for this head.

## Remediation branch evidence

**Branch:** `codex/fix-rust-node-security-gates`  
**Reviewed head:** `a16b57f429fcc81a9a0e50a6cf7be250afc7af4b`

At the time of this record:
- Quart App CI #74: SUCCESS.
- GateOne Receipt and SCAR PQC Integration #9: IN_PROGRESS.
- Python CI #74: PENDING.
- Shell and Node CI #74: QUEUED.
- Node.js CI #74: QUEUED.
- rust-clippy analyze #48: QUEUED.
- njsscan sarif #48: QUEUED.
- CodeQL Advanced #74: QUEUED.
- Remaining integration/security workflows: QUEUED or IN_PROGRESS.

No PASS is claimed for the PQC receipt suite until the actual job completes and its logs show ML-DSA-87 execution with zero skips.

## Changes in the remediation branch

- Install pinned `requirements-pqc.txt` with Python 3.12.
- Make ML-DSA-87 receipt and attestation tests mandatory; no `importorskip` fallback.
- Add an ephemeral ML-DSA-87 sign/verify round-trip test with an in-memory test key.
- Require GateOne receipt, attestation, MCP, and read-only Git tests to execute with zero skips.
- Add a JUnit gate that fails on zero tests, skips, failures, or errors.
- Disable optional Git index writes in MCP and dashboard status helpers.
- Add regression tests for read-only Git invocation.
- Replace the approval-agent placeholder test command with executable Node tests.

The base branch remains unchanged until the PR is reviewed and merged.