#!/usr/bin/env bash
# Sovereignty AI Studio — Deployment Script
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

# Deployment is never implicit. Read-only verification remains available without approval.
if [[ "${OWNER_APPROVED_DEPLOY:-0}" != "1" ]]; then
  printf 'status=REQUIRE_CONFIRMATION\\n' >&2
  printf '%s\\n' 'reason=This script changes running services and requires explicit owner approval.' >&2
  printf '%s\\n' 'next=Review the deployment diff and risks, then set OWNER_APPROVED_DEPLOY=1 for an approved deployment.' >&2
  printf '%s\\n' 'no_deployment_started=true' >&2
  exit 5
fi

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

# Detect compose command (supports both docker compose and docker-compose)
if command -v docker; then
  if docker compose version; then
    COMPOSE="docker compose"
  elif command -v docker-compose; then
    docker-compose version
    COMPOSE="docker-compose"
  else
    COMPOSE=""
  fi
else
  COMPOSE=""
fi

# ── Prerequisites check ──────────────────────────────────────────────────────
check_prerequisites() {
  log "Checking prerequisites..."
  if ! command -v docker; then die "docker is required but not installed; install Docker and rerun."; fi
  [[ -n "${COMPOSE}" ]] || die "docker compose / docker-compose is required but not installed"
  log "Prerequisites OK (using: ${COMPOSE})"
}

# ── Environment setup ────────────────────────────────────────────────────────
setup_env() {
  log "Setting up environment..."
  cd "${REPO_ROOT}"

  if [[ ! -f .env ]]; then
    if [[ -f .env.example ]]; then
      cp .env.example .env
      log "Created .env from .env.example — please review and set secrets before production use"
    else
      log "No .env.example found — using default docker-compose environment"
    fi
  fi
}

# ── Database init ────────────────────────────────────────────────────────────
init_database() {
  log "Waiting for database to be ready..."
  local retries=30
  until ${COMPOSE} exec -T db pg_isready -U postgres; do
    retries=$((retries - 1))
    [[ $retries -le 0 ]] && die "Database did not become ready in time"
    sleep 2
  done
  log "Database ready. Applying schema..."
  if ${COMPOSE} exec -T db psql -U postgres -d creativeflow_db \
    -f /dev/stdin < "${REPO_ROOT}/backend/db/schema.sql"; then
    log "Database schema applied"
  else
    schema_status=$?
    log "FAIL_RECOVERABLE: schema application failed (exit ${schema_status}); deployment stopped before service startup."
    log "next=Inspect the database error and make schema.sql idempotent or reconcile the database state, then rerun."
    exit "${schema_status}"
  fi
}

# ── Build & Start ────────────────────────────────────────────────────────────
start_services() {
  log "Building and starting services..."
  cd "${REPO_ROOT}"

  PULL_MODE="${PULL_MODE:-required}"
  case "$PULL_MODE" in
    required)
      if ${COMPOSE} pull; then
        log "Registry image pull completed."
      else
        pull_status=$?
        log "FAIL_RECOVERABLE: registry pull failed (exit ${pull_status}); local build was not started."
        log "next=Check registry credentials and network, or explicitly set PULL_MODE=local-build to build from checked-out sources."
        exit "${pull_status}"
      fi
      ;;
    local-build)
      if [[ "${OWNER_APPROVED_LOCAL_BUILD:-0}" != "1" ]]; then
        log "REQUIRE_CONFIRMATION: PULL_MODE=local-build also requires OWNER_APPROVED_LOCAL_BUILD=1."
        log "next=Review local source state and explicitly authorize a local build before retrying."
        exit 5
      fi
      log "ALLOW_WITH_APPROVAL: owner explicitly authorized PULL_MODE=local-build."
      ;;
    *)
      die "PULL_MODE must be required or local-build (got: $PULL_MODE)"
      ;;
  esac
  ${COMPOSE} build --parallel
  ${COMPOSE} up -d --remove-orphans

  log "Services started. Checking health..."
  sleep 5

  # Health check
  local max_attempts=12
  local attempt=1
  until curl --fail --show-error http://localhost:9899/health; do
    attempt=$((attempt + 1))
    [[ $attempt -gt $max_attempts ]] && {
      log "Health check failed. Showing logs:"
      ${COMPOSE} logs --tail=50
      die "Services did not become healthy"
    }
    log "Waiting for services to be healthy (attempt ${attempt}/${max_attempts})..."
    sleep 5
  done

  log "All services healthy!"
}

# ── Status ───────────────────────────────────────────────────────────────────
show_status() {
  echo ""
  echo "══════════════════════════════════════════════════"
  echo "  Sovereignty AI Studio — Running"
  echo "══════════════════════════════════════════════════"
  echo "  API Gateway:  http://localhost:9899"
  echo "  Health:       http://localhost:9899/health"
  echo "══════════════════════════════════════════════════"
  ${COMPOSE} ps
}

# ── Teardown ─────────────────────────────────────────────────────────────────
teardown() {
  log "Stopping all services..."
  cd "${REPO_ROOT}"
  ${COMPOSE} down --remove-orphans
  log "All services stopped"
}

# ── Main ─────────────────────────────────────────────────────────────────────
main() {
  local cmd="${1:-up}"

  case "$cmd" in
    up|start|deploy)
      check_prerequisites
      setup_env
      start_services
      init_database
      show_status
      ;;
    down|stop)
      teardown
      ;;
    restart)
      teardown
      start_services
      init_database
      show_status
      ;;
    status)
      cd "${REPO_ROOT}"
      ${COMPOSE} ps
      ;;
    logs)
      cd "${REPO_ROOT}"
      ${COMPOSE} logs -f "${2:-}"
      ;;
    *)
      echo "Usage: $0 {up|down|restart|status|logs [service]}"
      exit 1
      ;;
  esac
}

main "$@"
