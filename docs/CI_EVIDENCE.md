<!-- HISTORICAL ARCHIVE: prior CI evidence used third-party test/lint tools; not current verification. -->
# CI Evidence — Organization Repository

**Reviewed base branch:** `Collaboration`  
**Reviewed base HEAD:** `aede1aa5f36985cafeedfb83471c64fd2ee959a2`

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