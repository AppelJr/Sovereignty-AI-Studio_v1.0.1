<!-- Current UI status: native HTML/CSS/JavaScript only. Legacy React runtime and development server are not active runtime. -->
# Sovereignty AI Studio — Native Quick Reference

## Runtime boundary

- Frontend: static HTML, CSS, and JavaScript under `frontend/public/`.
- No React, JSX, TSX, frontend package manifest, or frontend dependency install.
- No development server on port 3000.
- Browser UI is presentation only. It cannot authorize protected operations.

## Start

```bash
./START_SERVER.sh
```

Open the local dashboard:

```
http://127.0.0.1:9898/
```

Canonical service ports are documented in `PORT_ALLOCATION.md`.

## Owner-controlled verification

```bash
node frontend/scripts/verify-sovereign-frontend.js
python3 guard/sovereign-guard.py .
python3 scripts/guardian_minimal.py
python3 scripts/sg_sanitize_audit.py
python3 scripts/native_test_runner.py tests
```

The native test runner fails closed on tests that still import pytest or require third-party fixtures. A blocked test is not a pass.

## Alerts API

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/alerts/` | Create alert |
| GET | `/api/v1/alerts/` | List alerts |
| GET | `/api/v1/alerts/stats` | Statistics |
| GET | `/api/v1/alerts/{id}` | Read alert |
| PATCH | `/api/v1/alerts/{id}/read` | Mark read |
| PATCH | `/api/v1/alerts/{id}/dismiss` | Dismiss |
| POST | `/api/v1/alerts/mark-read` | Bulk mark read |
| WS | `/api/v1/alerts/ws/{user_id}` | Alert event stream |

## Native WebSocket example

```javascript
const socket = new WebSocket('ws://127.0.0.1:9898/api/v1/alerts/ws/1');
socket.addEventListener('message', (event) => {
  const message = JSON.parse(event.data);
  if (message.type === 'alert') {
    console.info('Alert received', message.data);
  }
});
```

## Frontend files

- `frontend/public/index.html`
- `frontend/public/device-family-tree.js`
- `frontend/public/device-family-tree.css`
- `frontend/public/code-narration.js`
- `frontend/public/code-narration-ui.js`

No package manager is required to serve the static frontend.
