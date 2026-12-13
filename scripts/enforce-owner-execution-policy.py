#!/usr/bin/env python3
"""Validate the checked-in owner network and branch policies with recoverable results."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NETWORK_POLICY = ROOT / "config" / "network-policy.json"
BRANCH_POLICY = ROOT / "config" / "branch-registry-policy.json"


def main() -> int:
    missing = [str(path.relative_to(ROOT)) for path in (NETWORK_POLICY, BRANCH_POLICY) if not path.is_file()]
    if missing:
        print("status=NOT_RUN", file=sys.stderr)
        print("missing_policy_files=" + ",".join(missing), file=sys.stderr)
        print("next=Restore the owner-approved network and branch policy files, then rerun this verifier.", file=sys.stderr)
        return 3

    try:
        network = json.loads(NETWORK_POLICY.read_text(encoding="utf-8"))
        branches = json.loads(BRANCH_POLICY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print("status=FAIL_RECOVERABLE", file=sys.stderr)
        print(f"reason=Policy data could not be read: {type(exc).__name__}", file=sys.stderr)
        print("next=Repair the named policy JSON and rerun verification; no policy files were changed.", file=sys.stderr)
        return 4

    failures: list[str] = []
    if network.get("default_mode") not in {"local", "offline"}:
        failures.append("network default_mode must be local or offline")
    if network.get("loopback_only") is not True:
        failures.append("loopback_only must be true for local service bindings")
    if network.get("allow_lan_bind") is not False:
        failures.append("allow_lan_bind must be false")
    if network.get("allow_global_ipv6_bind") is not False:
        failures.append("allow_global_ipv6_bind must be false")
    if network.get("require_policy_for_external_network") is not True:
        failures.append("external network access must require explicit policy")

    branch_map = branches.get("branches")
    if not isinstance(branch_map, dict):
        failures.append("branch registry must contain a branches object")
        branch_map = {}
    for name in ("main", "collaboration"):
        item = branch_map.get(name)
        if not isinstance(item, dict):
            failures.append(f"required protected branch policy is missing: {name}")
            continue
        if item.get("protected") is not True:
            failures.append(f"{name} must be protected")
        if item.get("writable") is not False:
            failures.append(f"{name} must not be autonomously writable")
        if item.get("autonomous_writes") is not False:
            failures.append(f"{name} autonomous_writes must be false")
        if item.get("authority") != "owner":
            failures.append(f"{name} authority must remain owner-controlled")
        operations = item.get("authorized_operations", [])
        if not any("owner-approved" in str(value) or "owner-authorized" in str(value) for value in operations):
            failures.append(f"{name} must enumerate owner-authorized operations")

    if failures:
        print("status=FAIL_RECOVERABLE", file=sys.stderr)
        for item in failures:
            print(f"reason={item}", file=sys.stderr)
        print("next=Correct the specific policy fields or obtain an owner-approved policy update; rerun this verifier.", file=sys.stderr)
        return 5

    print("status=PASS")
    print(f"default_network_mode={network['default_mode']}")
    print("external_network=ALLOW_WITH_EXPLICIT_POLICY")
    print("local_service_bindings=LOOPBACK_ONLY")
    print("protected_branches=main,collaboration")
    print("branch_write_authority=OWNER")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
