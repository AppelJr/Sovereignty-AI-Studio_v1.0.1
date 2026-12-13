#!/usr/bin/env bash
# Validate the local-state contract using explicit, visible checks.
set -Eeuo pipefail

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

python3 - <<'PY'
import json
import re
import sys
from pathlib import Path

json_files = (
    Path("schemas/local-state/provider-registry.schema.json"),
    Path("schemas/local-state/voice-confirmation.schema.json"),
    Path("registry/provider-registry.example.json"),
)
for path in json_files:
    if not path.is_file():
        print(f"FAIL_RECOVERABLE: required JSON file missing: {path}", file=sys.stderr)
        raise SystemExit(2)
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FAIL_RECOVERABLE: invalid JSON in {path}: {type(exc).__name__}", file=sys.stderr)
        raise SystemExit(3)
    print(f"JSON_PASS {path}")

registry = json.loads(Path("registry/provider-registry.example.json").read_text(encoding="utf-8"))
assert registry["storage_root"] == "device-local"
assert registry["network"] == "disabled"
assert registry["external_memory"] == "disabled"
assert all(provider["network"] is False for provider in registry["providers"])
wake = registry["wake_word"]
assert wake["recognition"] == "local_engine_required"
assert wake["remote_recognition"] is False
assert wake["status"] == "not_configured"

contract_files = (
    Path("scripts/create-device-family-tree.sh"),
    Path("frontend/public/voice-confirmation.js"),
)
for path in contract_files:
    if not path.is_file():
        print(f"FAIL_RECOVERABLE: expected contract file missing: {path}", file=sys.stderr)
        raise SystemExit(4)

forbidden = re.compile(
    r"(^|[\s])(curl|wget|git[\s]+clone)([\s]|$)|"
    r"generate_key|generate_keypair|token_urlsafe|token_hex|os\.urandom"
)
for path in contract_files:
    content = path.read_text(encoding="utf-8")
    matches = [(number, line) for number, line in enumerate(content.splitlines(), 1) if forbidden.search(line)]
    if matches:
        for number, line in matches:
            print(f"{path}:{number}:{line}", file=sys.stderr)
        print(f"DENY_WITH_RECOVERY: forbidden network or key-generation pattern found in {path}", file=sys.stderr)
        print("next=Review the listed code and replace prohibited side effects with the owner-approved local contract.", file=sys.stderr)
        raise SystemExit(5)
    print(f"NO_FORBIDDEN_SIDE_EFFECTS {path}")

print("status=PASS")
print("local-state contract passed")
PY
