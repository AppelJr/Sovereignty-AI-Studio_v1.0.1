#!/usr/bin/env bash
# Explicit state guard for the unverified Meta Fortress legacy artifact.
set -Eeuo pipefail

readonly COMPONENT="meta-fortress"
readonly POLICY_STATUS="RETIRED_UNVERIFIED_IMPLEMENTATION"
ACTION="${1:-status}"

case "$ACTION" in
  status|verify)
    printf 'component=%s\n' "$COMPONENT"
    printf 'status=%s\n' "$POLICY_STATUS"
    printf '%s\n' 'network_calls=NONE'
    printf '%s\n' 'firewall_changes=NONE'
    printf '%s\n' 'hosts_file_changes=NONE'
    printf '%s\n' 'evidence_deletion=NONE'
    printf '%s\n' 'reason=The repository artifact is Markdown and unverified as an executable service.'
    printf '%s\n' 'next=Implement and independently test a GateOne-authorized service contract before activation.'
    exit 0
    ;;
  start|install|enable|rotate-certs)
    printf 'status=DENY_UNVERIFIED\n' >&2
    printf 'component=%s\n' "$COMPONENT" >&2
    printf '%s\n' 'reason=No verified executable implementation or authorization adapter is present.' >&2
    printf '%s\n' 'recovery=Complete the GateOne authorization contract, controlled tests, and owner review; no network or firewall action was attempted.' >&2
    exit 4
    ;;
  rollback|uninstall)
    printf 'status=REQUIRE_CONFIRMATION\n' >&2
    printf 'component=%s\n' "$COMPONENT" >&2
    printf '%s\n' 'reason=This guard does not own or manage a live host service.' >&2
    printf '%s\n' 'next=Inspect host service state, firewall rules, hosts files, and certificate paths before separately approved recovery.' >&2
    printf '%s\n' 'mutations=NONE' >&2
    exit 5
    ;;
  *)
    printf 'status=FAIL_RECOVERABLE\n' >&2
    printf 'usage=%s {status|verify|start|install|enable|rotate-certs|rollback|uninstall}\n' "$0" >&2
    printf '%s\n' 'recovery=Run status or verify to inspect the retirement state; no mutation was attempted.' >&2
    exit 2
    ;;
esac
