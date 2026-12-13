# Legacy SuperGrok security-stack launcher

**Status: RETIRED_LEGACY_RUNTIME — historical reference only.**

The previous launcher installed packages into the system Python environment, suppressed installation and health-check errors, and started a separate security backend and Node bridge outside the canonical runtime supervisor. It is preserved below for audit. Use the canonical START_SERVER.sh entry point after the verified INSTALL.sh setup.

---

#!/bin/bash
set -e
echo "=== SuperGrok Security Stack ==="
echo ""

# 1. Check Python deps
pip install fastapi uvicorn pydantic --quiet --break-system-packages 2>/dev/null

# 2. Start security backend on 8443
echo "► Starting security backend on :8443"
cd "$(dirname "$0")"
python3 security_backend.py &
BACKEND_PID=$!
echo "  PID: $BACKEND_PID"
sleep 1

# 3. Health check
if curl -s http://127.0.0.1:8443/health >/dev/null 2>&1; then
  echo "  ✅ Backend healthy"
else
  echo "  ⚠️  Backend not responding (check port 8443)"
fi

# 4. Start canonical node bridge on :9899
if [ -f "../../node-bridge/server.js" ]; then
  echo "► Starting node bridge (node-bridge/server.js) on :9899"
  node ../../node-bridge/server.js &
  BRIDGE_PID=$!
  echo "  PID: $BRIDGE_PID"
fi

echo ""
echo "► Open: SuperGrok_v13_SECURED.html"
echo ""
echo "Press Ctrl+C to stop all services"

# Save PIDs for cleanup
echo "$BACKEND_PID" > .pids
[ -n "$BRIDGE_PID" ] && echo "$BRIDGE_PID" >> .pids

wait
