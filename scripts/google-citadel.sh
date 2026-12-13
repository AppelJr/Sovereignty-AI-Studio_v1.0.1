#!/usr/bin/env bash
# Retired integration guard. Google services and OAuth are excluded by owner policy.
set -Eeuo pipefail

readonly COMPONENT="google-citadel"
readonly POLICY_STATUS="RETIRED_BY_OWNER_POLICY"
ACTION="${1:-status}"

case "$ACTION" in
  status|verify)
    printf 'component=%s\n' "$COMPONENT"
    printf 'status=%s\n' "$POLICY_STATUS"
    printf '%s\n' 'network_calls=NONE'
    printf '%s\n' 'host_file_changes=NONE'
    printf '%s\n' 'firewall_changes=NONE'
    printf '%s\n' 'evidence_deletion=NONE'
    printf '%s\n' 'policy=Google services, Google APIs, OAuth, Workspace, and Firebase are excluded.'
    printf '%s\n' 'next=Use an owner-authorized, GateOne-governed provider lane.'
    exit 0
    ;;
  start|install|enable)
    printf 'status=DENY_BY_POLICY\n' >&2
    printf 'component=%s\n' "$COMPONENT" >&2
    printf '%s\n' 'reason=Google services and OAuth are excluded by owner policy.' >&2
    printf '%s\n' 'recovery=Select an approved provider lane through GateOne; no network action was attempted.' >&2
    exit 4
    ;;
  rollback|uninstall)
    printf 'status=REQUIRE_CONFIRMATION\n' >&2
    printf 'component=%s\n' "$COMPONENT" >&2
    printf '%s\n' 'reason=This retired guard does not own or manage a live service.' >&2
    printf '%s\n' 'next=Inspect the archived legacy artifact and identify any residual host state before a separately approved recovery.' >&2
    printf '%s\n' 'mutations=NONE' >&2
    exit 5
    ;;
  *)
    printf 'status=FAIL_RECOVERABLE\n' >&2
    printf 'usage=%s {status|verify|start|install|enable|rollback|uninstall}\n' "$0" >&2
    printf '%s\n' 'recovery=Run status or verify for the retirement state; no mutation was attempted.' >&2
    exit 2
    ;;
esac
