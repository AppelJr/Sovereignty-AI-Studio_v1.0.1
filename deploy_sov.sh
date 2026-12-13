#!/usr/bin/env bash
set -Eeuo pipefail
ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ACTION="${1:-status}"
case "$ACTION" in
  status|verify)
    printf '%s\n' 'status=NOT_RUN'
    printf '%s\n' 'component=legacy-deploy-alias'
    printf '%s\n' 'next=Review infra/deploy_scripts/deploy.sh; deployment requires OWNER_APPROVED_DEPLOY=1.'
    exit 0
    ;;
  deploy)
    if [[ "${OWNER_APPROVED_DEPLOY:-0}" != "1" ]]; then
      printf '%s\n' 'status=REQUIRE_CONFIRMATION' >&2
      printf '%s\n' 'reason=Explicit owner approval is required before changing running services.' >&2
      printf '%s\n' 'next=Review the deployment plan and set OWNER_APPROVED_DEPLOY=1 before retrying.' >&2
      exit 5
    fi
    shift
    exec bash "$ROOT_DIR/infra/deploy_scripts/deploy.sh" "$@"
    ;;
  *)
    printf 'status=FAIL_RECOVERABLE\n' >&2
    printf 'usage=%s {status|verify|deploy}\n' "$0" >&2
    printf '%s\n' 'recovery=Use status to inspect the entry point or deploy with explicit OWNER_APPROVED_DEPLOY=1.' >&2
    exit 2
    ;;
esac
