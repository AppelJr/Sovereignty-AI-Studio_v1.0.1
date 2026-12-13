#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/diamond-core"

if ! command -v cargo; then echo "FAIL_RECOVERABLE: cargo is required; install Rust and retry." >&2; exit 127; fi
if ! command -v rustc; then echo "FAIL_RECOVERABLE: rustc is required; install the Rust compiler and retry." >&2; exit 127; fi

rustc --version
cargo --version
cargo test --all-targets
