#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
OFFLINE=0
if [[ "${1:-}" == "--offline" ]]; then OFFLINE=1
elif [[ $# -ne 0 ]]; then echo "Usage: $0 [--offline]" >&2; exit 64; fi
if ! command -v "$PYTHON_BIN"; then echo "FAIL_RECOVERABLE: Python 3.11 or newer is required; install Python 3.11+ and retry." >&2; exit 1; fi
if ! command -v node; then echo "FAIL_RECOVERABLE: Node.js 24 or newer is required; install Node.js 24+ and retry." >&2; exit 1; fi
if ! command -v npm; then echo "FAIL_RECOVERABLE: npm is required with Node.js 24 or newer; repair the Node.js installation and retry." >&2; exit 1; fi
"$PYTHON_BIN" - <<'PY'
import sys
if sys.version_info < (3, 11):
    raise SystemExit("ERROR: Python 3.11 or newer is required.")
PY
NODE_VERSION="$(node -p "process.versions.node")"
NODE_MAJOR="${NODE_VERSION%%.*}"
[[ "$NODE_MAJOR" =~ ^[0-9]+$ ]] || { echo "ERROR: Unable to determine Node.js version: $NODE_VERSION" >&2; exit 1; }
(( NODE_MAJOR >= 24 )) || { echo "ERROR: Node.js 24 or newer is required; found $NODE_VERSION." >&2; exit 1; }
if ! NPM_VERSION="$(npm --version 2>&1)"; then
  printf 'ERROR: npm failed to execute under Node.js %s. Runtime installation is blocked.\n%s\n' "$NODE_VERSION" "$NPM_VERSION" >&2
  exit 1
fi
printf 'Runtime toolchain: Node.js %s, npm %s\n' "$NODE_VERSION" "$NPM_VERSION"
if ! command -v cargo; then echo "FAIL_RECOVERABLE: Cargo is required for the Diamond Core startup gate; install Rust and retry." >&2; exit 1; fi
cd "$SCRIPT_DIR"
[[ -f diamond-core/Cargo.toml ]] || { echo "ERROR: diamond-core/Cargo.toml is missing." >&2; exit 1; }
CARGO_TMP_DIR="$(mktemp -d "\${TMPDIR:-/tmp}/diamond-core-install.XXXXXX")"
cleanup_cargo_tmp() {
  local original_status=$?
  if [[ "$original_status" -eq 0 ]]; then
    if rm -r -- "$CARGO_TMP_DIR"; then
      printf 'TEMP_CLEANUP=PASS path=%s\n' "$CARGO_TMP_DIR"
    else
      cleanup_status=$?
      printf 'FAIL_RECOVERABLE: temporary Cargo workspace cleanup failed (exit %s): %s\n' "$cleanup_status" "$CARGO_TMP_DIR" >&2
      return "$cleanup_status"
    fi
  else
    printf 'FAIL_RECOVERABLE: preserving Cargo diagnostic workspace after failure: %s\n' "$CARGO_TMP_DIR" >&2
  fi
}
trap cleanup_cargo_tmp EXIT
cp -R "$SCRIPT_DIR/diamond-core" "$CARGO_TMP_DIR/diamond-core"
if (( OFFLINE )); then
  CARGO_NET_OFFLINE=true cargo fetch --manifest-path "$CARGO_TMP_DIR/diamond-core/Cargo.toml"
else
  CARGO_NET_OFFLINE=false cargo fetch --manifest-path "$CARGO_TMP_DIR/diamond-core/Cargo.toml"
fi
cleanup_cargo_tmp
trap - EXIT
[[ -f requirements-runtime.txt ]] || { echo "ERROR: requirements-runtime.txt is missing." >&2; exit 1; }
[[ -f package.json && -f package-lock.json ]] || { echo "ERROR: root package.json and package-lock.json are required." >&2; exit 1; }
[[ -f server_9898.js && -f Unified_Server.js ]] || { echo "ERROR: canonical Node entrypoints are missing." >&2; exit 1; }
if [[ -x .venv/bin/python ]]; then
  printf 'Using existing virtual environment: %s\n' "$SCRIPT_DIR/.venv"
elif [[ -e .venv ]]; then
  printf 'status=FAIL_RECOVERABLE\n' >&2
  printf 'reason=.venv exists but has no executable Python interpreter; it was not overwritten.\n' >&2
  printf 'next=Inspect the existing .venv and preserve any required data before moving it aside; then rerun INSTALL.sh.\n' >&2
  exit 4
else
  "$PYTHON_BIN" -m venv .venv
fi
VENV_PYTHON="$SCRIPT_DIR/.venv/bin/python"
PIP_ARGS=()
NPM_ARGS=()
if (( OFFLINE )); then PIP_ARGS+=(--no-index); NPM_ARGS+=(--offline)
else "$VENV_PYTHON" -m pip install --upgrade pip; fi
"$VENV_PYTHON" -m pip install "${PIP_ARGS[@]}" -r requirements-runtime.txt
npm ci "${NPM_ARGS[@]}" --ignore-scripts
npm ci --prefix node-bridge "${NPM_ARGS[@]}" --ignore-scripts
"$VENV_PYTHON" - <<'PY'
import websockets
print(f"Python runtime dependencies verified (websockets {websockets.__version__})")
PY
node --check server_9898.js
node --check Unified_Server.js
node --check server.js
node --check node-bridge/server.js
echo "Installation complete. Configure the approved local inference provider, then run ./START_SERVER.sh."
