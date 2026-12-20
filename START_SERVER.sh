#!/usr/bin/env bash
# Sovereignty AI Studio — canonical three-service local runtime.
set -Eeuo pipefail
ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"
PYTHON_BIN="${PYTHON_BIN:-$ROOT_DIR/.venv/bin/python}"
NODE_BIN="${NODE_BIN:-node}"
NODE_VERSION="$("$NODE_BIN" -p 'process.versions.node')" || { echo "ERROR: Node.js runtime is unavailable: $NODE_BIN" >&2; exit 1; }
NODE_MAJOR="${NODE_VERSION%%.*}"
[[ "$NODE_MAJOR" =~ ^[0-9]+$ ]] && (( NODE_MAJOR >= 24 )) || {
  echo "ERROR: Sovereignty AI Studio requires Node.js 24 or newer; found $NODE_VERSION." >&2
  exit 1
}
PY_PORT="${SG_PORT:-9897}"
DASHBOARD_PORT="${PORT:-${STATIC_PORT:-9898}}"
UNIFIED_PORT="${PORT_UNIFIED:-${NODE_BRIDGE_PORT:-9899}}"
NETWORK_MODE="${SG_NETWORK_MODE:-offline}"
REMOTE_NETWORK_REQUESTED="${SG_ENABLE_REMOTE_NETWORK:-0}"
REMOTE_NETWORK_APPROVED="${SG_EXTERNAL_NETWORK_POLICY_APPROVED:-0}"
case "$NETWORK_MODE" in
  local) NETWORK_MODE="offline"; REMOTE_NETWORK_ENABLED=0 ;;
  offline) REMOTE_NETWORK_ENABLED=0 ;;
  hybrid|online)
    if [[ "$REMOTE_NETWORK_REQUESTED" == "1" && "$REMOTE_NETWORK_APPROVED" == "1" ]]; then
      if "$PYTHON_BIN" - "$ROOT_DIR/config/network-policy.json" <<'PY'
import json
import sys
from pathlib import Path

policy = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
if policy.get("require_policy_for_external_network") is not True:
    raise SystemExit("network policy does not require explicit external-network authorization")
if policy.get("loopback_only") is not True or policy.get("allow_lan_bind") is not False:
    raise SystemExit("network policy must retain loopback-only service bindings")
PY
      then
        REMOTE_NETWORK_ENABLED=1
        printf '%s\\n' 'NETWORK_ACCESS=ALLOW_WITH_MANUAL_OWNER_POLICY'
      else
        policy_status=$?
        REMOTE_NETWORK_ENABLED=0
        printf 'status=FAIL_RECOVERABLE\\n' >&2
        printf 'reason=External-network policy validation failed (exit %s); local services will start with remote access disabled.\\n' "$policy_status" >&2
        printf '%s\\n' 'next=Repair config/network-policy.json and rerun with SG_NETWORK_MODE=hybrid or online.'
      fi
    else
      REMOTE_NETWORK_ENABLED=0
      if [[ "$REMOTE_NETWORK_REQUESTED" == "1" ]]; then
        printf '%s\\n' 'status=REQUIRE_CONFIRMATION'
        printf '%s\\n' 'reason=External network was requested without SG_EXTERNAL_NETWORK_POLICY_APPROVED=1.'
        printf '%s\\n' 'next=Obtain explicit owner approval, then set SG_EXTERNAL_NETWORK_POLICY_APPROVED=1; local services will start without remote access.'
      else
        printf '%s\\n' 'NETWORK_ACCESS=DISABLED_BY_DEFAULT_POLICY'
      fi
    fi
    ;;
  *)
    printf 'status=FAIL_RECOVERABLE\\n' >&2
    printf 'reason=Unsupported SG_NETWORK_MODE: %s\\n' "$NETWORK_MODE" >&2
    printf '%s\\n' 'next=Choose offline, hybrid, or online; no service was started.'
    exit 2
    ;;
esac
if [[ "$REMOTE_NETWORK_REQUESTED" != "0" && "$REMOTE_NETWORK_REQUESTED" != "1" ]]; then
  printf 'status=FAIL_RECOVERABLE\\n' >&2
  printf 'reason=SG_ENABLE_REMOTE_NETWORK must be 0 or 1 (got %s).\\n' "$REMOTE_NETWORK_REQUESTED" >&2
  printf '%s\\n' 'next=Set SG_ENABLE_REMOTE_NETWORK=0 or 1 and retry.'
  exit 2
fi
if [[ "$REMOTE_NETWORK_APPROVED" != "0" && "$REMOTE_NETWORK_APPROVED" != "1" ]]; then
  printf 'status=FAIL_RECOVERABLE\\n' >&2
  printf 'reason=SG_EXTERNAL_NETWORK_POLICY_APPROVED must be 0 or 1 (got %s).\\n' "$REMOTE_NETWORK_APPROVED" >&2
  printf '%s\\n' 'next=Set SG_EXTERNAL_NETWORK_POLICY_APPROVED=0 or 1 and retry.'
  exit 2
fi
for port in "$PY_PORT" "$DASHBOARD_PORT" "$UNIFIED_PORT"; do
  [[ "$port" =~ ^[0-9]+$ ]] && (( port >= 1 && port <= 65535 )) || { echo "Invalid service port: $port" >&2; exit 1; }
done
if [[ "$PY_PORT" == "$DASHBOARD_PORT" || "$PY_PORT" == "$UNIFIED_PORT" || "$DASHBOARD_PORT" == "$UNIFIED_PORT" ]]; then
  echo "Refusing duplicate service port assignments." >&2
  exit 1
fi
[[ -x "$PYTHON_BIN" ]] || { echo "Missing local Python runtime: $PYTHON_BIN. Run ./INSTALL.sh first." >&2; exit 1; }
[[ -f "$ROOT_DIR/python3_bridge.py" ]] || { echo "Missing Python bridge entrypoint." >&2; exit 1; }
[[ -f "$ROOT_DIR/server_9898.js" ]] || { echo "Missing dashboard entrypoint server_9898.js." >&2; exit 1; }
[[ -f "$ROOT_DIR/Unified_Server.js" ]] || { echo "Missing unified Node entrypoint Unified_Server.js." >&2; exit 1; }
[[ -f "$ROOT_DIR/node-bridge/devassist420-preload.js" ]] || { echo "Missing DevAssist420 preload." >&2; exit 1; }
[[ -d "$ROOT_DIR/node_modules/ws" ]] || { echo "Missing root ws dependency. Run npm ci." >&2; exit 1; }
[[ -d "$ROOT_DIR/node-bridge/node_modules/express" || -d "$ROOT_DIR/node_modules/express" ]] || { echo "Missing Node bridge dependencies. Run npm ci --prefix node-bridge." >&2; exit 1; }
bash "$ROOT_DIR/scripts/diamond-core-runtime-gate.sh"
"$PYTHON_BIN" - "$PY_PORT" "$DASHBOARD_PORT" "$UNIFIED_PORT" <<'PY'
import socket
import sys

for raw in sys.argv[1:]:
    port = int(raw)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", port))
    except OSError as exc:
        raise SystemExit(f"Port {port} is unavailable; refusing partial startup: {exc}")
    finally:
        sock.close()
PY
export PIPER_MODEL="${PIPER_MODEL:-$ROOT_DIR/models/en_US-lessac-medium.onnx}"
export PIPER_DIR="${PIPER_DIR:-$ROOT_DIR/piper-tts}"
export SG_NETWORK_MODE="$NETWORK_MODE"
export SG_HOST="127.0.0.1"
export DASHBOARD_HOST="127.0.0.1"
export UNIFIED_HOST="127.0.0.1"
export NODE_BRIDGE_HOST="127.0.0.1"
export SG_DEVICE_MODE="${SG_DEVICE_MODE:-ghost}"
export SG_ENABLE_REMOTE_NETWORK="$REMOTE_NETWORK_ENABLED"
export SG_ALLOW_BACKGROUND_POLLING="0"
export SG_ENABLE_WEBSOCKET="${SG_ENABLE_WEBSOCKET:-0}"
export SG_ENABLE_SSE="${SG_ENABLE_SSE:-0}"
export NO_PROXY="127.0.0.1,localhost,::1"
export no_proxy="$NO_PROXY"
export SG_RUNTIME_OWNER="DevAssist420SGHv119.html"
export SOVEREIGN_PYTHON_EXECUTABLE="${SOVEREIGN_PYTHON_EXECUTABLE:-$PYTHON_BIN}"
: "${HOME:?HOME is required for the sovereign state root}"
export SOVEREIGN_STATE_ROOT="${SOVEREIGN_STATE_ROOT:-$HOME/Admin/On Device Memory Storage}"
"$PYTHON_BIN" - "$HOME" "$SOVEREIGN_STATE_ROOT" <<'PY'
from pathlib import Path
import sys

home = Path(sys.argv[1]).resolve()
root = Path(sys.argv[2]).expanduser()
if not root.is_absolute() or ".." in root.parts:
    raise SystemExit("Refusing relative or traversal SOVEREIGN_STATE_ROOT.")
for ancestor in (root, *root.parents):
    if ancestor.exists() and ancestor.is_symlink():
        raise SystemExit("Refusing symlink in SOVEREIGN_STATE_ROOT.")
resolved = root.resolve()
if resolved in (Path("/"), home):
    raise SystemExit("Refusing unsafe SOVEREIGN_STATE_ROOT.")
PY
umask 077
mkdir -p -- "$SOVEREIGN_STATE_ROOT/state" "$SOVEREIGN_STATE_ROOT/audit"
for state_dir in "$SOVEREIGN_STATE_ROOT/state" "$SOVEREIGN_STATE_ROOT/audit"; do
  [[ -d "$state_dir" && ! -L "$state_dir" ]] || { echo "Unsafe sovereign state directory: $state_dir" >&2; exit 1; }
  chmod 700 "$state_dir"
done
export SOVEREIGN_STATE_PATH="${SOVEREIGN_STATE_PATH:-$SOVEREIGN_STATE_ROOT/state/canonical.json}"
export SCAR_PATH="${SCAR_PATH:-$SOVEREIGN_STATE_ROOT/audit/devassist420-device.jsonl}"
export SOVEREIGNTY_CONTINUITY_LEDGER="${SOVEREIGNTY_CONTINUITY_LEDGER:-$SOVEREIGN_STATE_ROOT/Sovereignty AI/continuity/checkpoints.jsonl}"
export CORS_ORIGIN="${CORS_ORIGIN:-http://127.0.0.1:$DASHBOARD_PORT}"
pids=()
cleanup() {
  local original_status=$?
  local service_status
  trap - EXIT INT TERM
  printf '%s\n' "Stopping canonical local services..."
  for pid in "${pids[@]:-}"; do
    if kill -0 "$pid"; then
      if kill "$pid"; then
        printf 'STOP_SIGNAL_SENT pid=%s\n' "$pid"
      else
        service_status=$?
        printf 'FAIL_RECOVERABLE: kill pid=%s exited %s\n' "$pid" "$service_status" >&2
        if [[ "$original_status" -eq 0 ]]; then original_status="$service_status"; fi
      fi
    else
      printf 'INFO: pid=%s is no longer signalable; checking its exit status\n' "$pid"
    fi
  done
  for pid in "${pids[@]:-}"; do
    if wait "$pid"; then
      service_status=0
    else
      service_status=$?
    fi
    case "$service_status" in
      0|143)
        printf 'SERVICE_STOPPED pid=%s exit=%s\n' "$pid" "$service_status"
        ;;
      127)
        printf 'SERVICE_WAIT_NOT_AVAILABLE pid=%s exit=%s\n' "$pid" "$service_status" >&2
        if [[ "$original_status" -eq 0 ]]; then original_status="$service_status"; fi
        ;;
      *)
        printf 'SERVICE_EXITED pid=%s exit=%s\n' "$pid" "$service_status" >&2
        if [[ "$original_status" -eq 0 ]]; then original_status="$service_status"; fi
        ;;
    esac
  done
  exit "$original_status"
}
trap cleanup EXIT INT TERM
SG_PORT="$PY_PORT" SG_HOST=127.0.0.1 SG_NETWORK_MODE="$NETWORK_MODE" SG_DEVICE_MODE="$SG_DEVICE_MODE" SG_ENABLE_REMOTE_NETWORK="$SG_ENABLE_REMOTE_NETWORK" SG_ALLOW_BACKGROUND_POLLING="$SG_ALLOW_BACKGROUND_POLLING" SG_ENABLE_WEBSOCKET="$SG_ENABLE_WEBSOCKET" SG_ENABLE_SSE="$SG_ENABLE_SSE" "$PYTHON_BIN" "$ROOT_DIR/python3_bridge.py" &
pids+=("$!")
PORT_UNIFIED="$UNIFIED_PORT" NODE_BRIDGE_PORT="$UNIFIED_PORT" UNIFIED_HOST=127.0.0.1 SG_BRIDGE_HTTP_URL="http://127.0.0.1:$PY_PORT" CORS_ORIGIN="$CORS_ORIGIN" SG_NETWORK_MODE="$NETWORK_MODE" SG_DEVICE_MODE="$SG_DEVICE_MODE" SG_ENABLE_REMOTE_NETWORK="$SG_ENABLE_REMOTE_NETWORK" SG_ALLOW_BACKGROUND_POLLING="$SG_ALLOW_BACKGROUND_POLLING" SG_ENABLE_WEBSOCKET="$SG_ENABLE_WEBSOCKET" SG_ENABLE_SSE="$SG_ENABLE_SSE" "$NODE_BIN" "$ROOT_DIR/Unified_Server.js" &
pids+=("$!")
PORT="$DASHBOARD_PORT" PORT_UNIFIED="$UNIFIED_PORT" DASHBOARD_HOST=127.0.0.1 "$NODE_BIN" "$ROOT_DIR/server_9898.js" &
pids+=("$!")
# Do not print a green runtime status until all service health contracts answer.
"$PYTHON_BIN" - "$PY_PORT" "$DASHBOARD_PORT" "$UNIFIED_PORT" "$ROOT_DIR" "$SOVEREIGNTY_CONTINUITY_LEDGER" <<'PY'
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

python_port, dashboard_port, unified_port = map(int, sys.argv[1:4])
root_dir = Path(sys.argv[4])
ledger_path = Path(sys.argv[5])
roadmap_path = root_dir / "roadmap" / "sovereignty-production-roadmap.json"
checkpoint_script = root_dir / "scripts" / "continuity_checkpoint.py"

def read_json(url):
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=2) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {url}")
        return json.loads(response.read().decode("utf-8"))

def read_ok(url):
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=2) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {url}")
        return response.status

last_error = None
for attempt in range(30):
    try:
        python_health = read_json(f"http://127.0.0.1:{python_port}/api/health")
        dashboard_status = read_ok(f"http://127.0.0.1:{dashboard_port}/")
        devassist420 = read_json(f"http://127.0.0.1:{unified_port}/api/devassist420/status")
        break
    except (OSError, RuntimeError, ValueError, urllib.error.URLError) as exc:
        last_error = exc
        if attempt == 29:
            raise SystemExit(f"BLOCKED: local service health contract did not pass: {type(exc).__name__}")
        time.sleep(1)
else:
    raise SystemExit(f"BLOCKED: local service health contract did not pass: {type(last_error).__name__}")

inference = devassist420.get("inference") or {}
readiness = devassist420.get("readiness") or {}
print("CONTROL_PLANE=ONLINE")
print(f"PYTHON_BRIDGE={python_health.get('status', 'UNKNOWN').upper()}")
print(f"DASHBOARD_HTTP={dashboard_status}")
print(f"DEVASSIST420_STATUS={str(devassist420.get('status', 'UNKNOWN')).upper()}")
print(f"INFERENCE={str(inference.get('state', 'UNKNOWN')).upper()}")
print(f"DEVASSIST420_READY={bool(readiness.get('ready'))}")
blockers = list(readiness.get("blockers") or [])
if "SIGNATURE_VERIFIER_NOT_CONFIGURED" not in blockers:
    blockers.append("SIGNATURE_VERIFIER_NOT_CONFIGURED")

verify_command = [
    sys.executable, str(checkpoint_script), "verify",
    "--roadmap", str(roadmap_path), "--ledger", str(ledger_path)
]
verified = subprocess.run(verify_command, capture_output=True, text=True, check=False)
try:
    checkpoint_report = json.loads(verified.stdout)
except (ValueError, TypeError):
    raise SystemExit("BLOCKED: continuity checkpoint verification produced no valid JSON")

checkpoint_status = checkpoint_report.get("status")
if checkpoint_status == "UNPERSISTED_SEED":
    checkpoint_id = "SOVEREIGNTY-BOOTSTRAP-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    create_command = [
        sys.executable, str(checkpoint_script), "create",
        "--id", checkpoint_id,
        "--next-action", "Connect the governed runtime and verify owner/device trust anchors before resuming.",
        "--roadmap", str(roadmap_path), "--ledger", str(ledger_path)
    ]
    for blocker in blockers:
        create_command.extend(["--blocker", str(blocker)])
    created = subprocess.run(create_command, capture_output=True, text=True, check=False)
    if created.returncode != 0:
        raise SystemExit("BLOCKED: initial continuity checkpoint could not be persisted")
    verified = subprocess.run(verify_command, capture_output=True, text=True, check=False)
    try:
        checkpoint_report = json.loads(verified.stdout)
    except (ValueError, TypeError):
        raise SystemExit("BLOCKED: persisted continuity checkpoint could not be verified")
    if verified.returncode != 0 or checkpoint_report.get("status") != "PASS":
        raise SystemExit("BLOCKED: persisted continuity ledger failed verification")
    checkpoint_status = "CREATED_AND_VERIFIED"
elif checkpoint_status == "PASS" and verified.returncode == 0:
    checkpoint_status = "VERIFIED"
else:
    raise SystemExit(f"BLOCKED: continuity checkpoint state is {checkpoint_status or 'UNKNOWN'}")

print("BLOCKERS=" + (",".join(str(item) for item in blockers) if blockers else "NONE"))
print(f"CHECKPOINT_STATUS={checkpoint_status}")
print(f"CHECKPOINT_RESUME_ALLOWED={bool(checkpoint_report.get('resume_allowed'))}")
PY

echo "Canonical Sovereignty AI Studio control plane is online."
echo "  Python:    ws://127.0.0.1:$PY_PORT"
echo "  Dashboard: http://127.0.0.1:$DASHBOARD_PORT/"
echo "  Unified:   http://127.0.0.1:$UNIFIED_PORT"
echo "  UI WS:     ws://127.0.0.1:$DASHBOARD_PORT/ws/ui"
echo "  DevAssist420: http://127.0.0.1:$UNIFIED_PORT/api/devassist420/status"
echo "  mode:      $SG_DEVICE_MODE / $SG_NETWORK_MODE"
echo "  diamond_core: PASS (contract gate executed)"
echo "  inference:  status reported by the live local bridge; DEGRADED is not PASS"
echo "Press Ctrl+C to stop."
wait -n "${pids[@]}"
exit $?
