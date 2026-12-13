#!/usr/bin/env bash
set -Eeuo pipefail
ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
ACTION="${1:-status}"
case "$ACTION" in
  status|verify)
    printf '%s\n' 'status=LEGACY_ALIAS'
    printf '%s\n' 'canonical_entrypoint=START_SERVER.sh'
    printf '%s\n' 'legacy_unified_server=NOT_STARTED'
    printf '%s\n' 'next=Run start explicitly to launch the canonical three-service runtime.'
    exit 0
    ;;
  start)
    shift
    exec bash "$ROOT_DIR/START_SERVER.sh" "$@"
    ;;
  *)
    printf 'status=FAIL_RECOVERABLE\n' >&2
    printf 'usage=%s {status|verify|start}\n' "$0" >&2
    exit 2
    ;;
esac
