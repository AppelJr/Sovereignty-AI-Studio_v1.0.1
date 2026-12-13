#!/usr/bin/env bash
set -Eeuo pipefail
ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
ACTION="${1:-status}"
case "$ACTION" in
  status|verify)
    printf '%s\n' 'status=RETIRED_LEGACY_RUNTIME'
    printf '%s\n' 'canonical_entrypoint=START_SERVER.sh'
    printf '%s\n' 'legacy_security_backend=NOT_STARTED'
    printf '%s\n' 'next=Run INSTALL.sh to verify dependencies, then invoke start explicitly.'
    exit 0
    ;;
  start)
    shift
    printf '%s\n' 'status=STARTING_CANONICAL_RUNTIME'
    exec bash "$ROOT_DIR/START_SERVER.sh" "$@"
    ;;
  legacy-security-backend)
    printf '%s\n' 'status=DENY_UNVERIFIED'
    printf '%s\n' 'reason=The legacy 8443 security backend has no verified supervisor contract.'
    printf '%s\n' 'next=Integrate it into the canonical START_SERVER.sh supervisor with health, shutdown, and SCAR tests before activation.'
    exit 4
    ;;
  *)
    printf 'status=FAIL_RECOVERABLE\n' >&2
    printf 'usage=%s {status|verify|start|legacy-security-backend}\n' "$0" >&2
    exit 2
    ;;
esac
