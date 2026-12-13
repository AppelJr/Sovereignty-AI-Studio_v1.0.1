#!/usr/bin/env bash
# Diamond Lattice 5D Core runtime gate.
# Report explicit test outcomes; preserve the temporary workspace when a test fails.
set -Eeuo pipefail

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
CARGO_BIN="${CARGO_BIN:-cargo}"
CORE_SOURCE="$ROOT_DIR/diamond-core"

[[ -f "$CORE_SOURCE/Cargo.toml" ]] || { echo "DIAMOND_CORE=DENY missing Cargo.toml" >&2; exit 1; }
if ! command -v "$CARGO_BIN"; then
  echo "status=FAIL_RECOVERABLE" >&2
  echo "reason=Cargo is unavailable: $CARGO_BIN" >&2
  echo "next=Install Rust/Cargo or set CARGO_BIN to the approved toolchain path, then rerun." >&2
  exit 4
fi

# The repository does not carry a Cargo.lock for this standalone crate.
# Test a temporary copy so Cargo can resolve from the local cache without
# creating a lockfile or target artifacts inside the user's working tree.
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/diamond-core-gate.XXXXXX")"
cleanup() {
  local original_status=$?
  trap - EXIT INT TERM
  if [[ "$original_status" -eq 0 ]]; then
    if rm -r -- "$TMP_DIR"; then
      printf "TEMP_CLEANUP=PASS path=%s\n" "$TMP_DIR"
    else
      cleanup_status=$?
      printf "FAIL_RECOVERABLE: temporary Diamond Core workspace cleanup failed (exit %s): %s\n" "$cleanup_status" "$TMP_DIR" >&2
      exit "$cleanup_status"
    fi
  else
    printf "FAIL_RECOVERABLE: preserving Diamond Core diagnostics at %s\n" "$TMP_DIR" >&2
  fi
  exit "$original_status"
}
trap cleanup EXIT INT TERM
cp -R "$CORE_SOURCE" "$TMP_DIR/diamond-core"

# Resolve dependencies while network access is available; execute the test phase offline.
printf '%s\\n' 'DIAMOND_CORE_DEPENDENCY_PREFETCH=START'
CARGO_NET_OFFLINE=false "$CARGO_BIN" fetch --manifest-path "$TMP_DIR/diamond-core/Cargo.toml"
printf '%s\\n' 'DIAMOND_CORE_DEPENDENCY_PREFETCH=PASS'

CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$TMP_DIR/target" \
  "$CARGO_BIN" test --manifest-path "$TMP_DIR/diamond-core/Cargo.toml" --all-targets

echo "DIAMOND_CORE=PASS"
echo "DIAMOND_CORE_MANIFEST=$CORE_SOURCE/Cargo.toml"
printf "DIAMOND_CORE_MODE=%s-temporary-copy\n" "${CARGO_NET_OFFLINE:-false}"
