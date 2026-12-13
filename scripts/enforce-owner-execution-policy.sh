#!/usr/bin/env bash
# Owner execution policy verifier. Policy failures include a concrete recovery path.
set -Eeuo pipefail

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

ACTION="${1:-verify}"
case "$ACTION" in
  status|verify) ;;
  *)
    printf 'status=FAIL_RECOVERABLE\n' >&2
    printf 'usage=%s {status|verify}\n' "$0" >&2
    printf '%s\n' 'next=Run verify to check the checked-in network and branch policies.' >&2
    exit 2
    ;;
esac

if [[ "$ACTION" == "status" ]]; then
  printf 'network_policy=%s\n' "$([[ -f config/network-policy.json ]] && printf PRESENT || printf MISSING)"
  printf 'branch_policy=%s\n' "$([[ -f config/branch-registry-policy.json ]] && printf PRESENT || printf MISSING)"
fi

if python3 scripts/enforce-owner-execution-policy.py; then
  :
else
  policy_status=$?
  printf 'status=FAIL_RECOVERABLE\n' >&2
  printf 'next=Review the policy verifier diagnostics above; restore or correct the named policy records and rerun.\n' >&2
  exit "$policy_status"
fi
