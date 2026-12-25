<!-- Current UI status: native HTML/CSS/JavaScript. Legacy React frontend is not active runtime. -->
# Live Alerts System - Usage Guide

## Overview

The Live Alerts System provides real-time notifications for security events, system status, and user-defined alerts across the Sovereignty AI Studio platform.

## Architecture

### Backend (Python/FastAPI)
- **WebSocket Server**: Real-time bidirectional communication
- **REST API**: CRUD operations for alerts
- **Database**: PostgreSQL with SQLAlchemy ORM
- **TTS Integration**: Piper for audio notifications

### Active UI integration (native HTML/CSS/JavaScript)
The active dashboard is a static browser surface. React/TypeScript frontend source is legacy material and must not be treated as an active runtime.
- **Header Badge**: Unread count indicator

## Alert Types

### Standard Types
- `info` - Informational messages
- `warning` - Warning messages requiring attention
- `error` - Error notifications
- `system` - System-level alerts
- `security` - General security alerts

### Security-Specific Types
- `debugger_touch` - Debugger attachment detected
- `chain_break` - Integrity chain violation
- `lie_detected` - Truth verification failure
- `override_spoken` - Forbidden command detected
- `yuva9v_tripped` - Emergency shutdown protocol

## Severity Levels

- **low**: Informational, auto-closes after 5 seconds
- **medium**: Requires acknowledgment, auto-closes after 10 seconds
- **high**: Important, requires manual dismissal
- **critical**: Urgent, persistent until dismissed, pulsing animation

## API Reference

### Create Alert

**Endpoint:** `POST /api/v1/alerts/`

**Parameters:**
- `speak` (query, optional): Enable TTS for the alert

**Request Body:**
```json
{
  "type": "security",
  "title": "Unauthorized Access",
  "message": "Multiple failed login attempts detected from IP 192.168.1.100",
  "severity": "high",
  "source": "auth_module",
  "action_url": "/security/logs",
  "metadata": "{\"ip\": \"192.168.1.100\", \"attempts\": 5}"
}
```

**Response:**
```json
{
  "id": 42,
  "user_id": 1,
  "type": "security",
  "title": "Unauthorized Access",
  "message": "Multiple failed login attempts...",
  "severity": "high",
  "source": "auth_module",
  "is_read": false,
  "is_dismissed": false,
  "created_at": "2026-02-12T22:00:00Z",
  "read_at": null,
  "dismissed_at": null
}
```

### Get Alerts

**Endpoint:** `GET /api/v1/alerts/`

**Query Parameters:**
- `skip` (int): Number of alerts to skip for pagination
- `limit` (int): Maximum number of alerts to return (1-100)
- `unread_only` (bool): Return only unread alerts
- `alert_type` (string): Filter by alert type

**Example:**
```bash
GET /api/v1/alerts/?unread_only=true&limit=20
```

### Get Alert Statistics

**Endpoint:** `GET /api/v1/alerts/stats`

**Response:**
```json
{
  "total": 150,
  "unread": 12,
  "by_type": {
    "security": 45,
    "system": 30,
    "info": 75
  },
  "by_severity": {
    "critical": 5,
    "high": 20,
    "medium": 75,
    "low": 50
  }
}
```

### Mark Alert as Read

**Endpoint:** `PATCH /api/v1/alerts/{alert_id}/read`

### Dismiss Alert

**Endpoint:** `PATCH /api/v1/alerts/{alert_id}/dismiss`

### Mark Multiple as Read

**Endpoint:** `POST /api/v1/alerts/mark-read`

**Request Body:**
```json
[1, 2, 3, 4, 5]
```

## WebSocket API

### Connection

Connect to: `wss://<your-origin>/api/node/api/v1/alerts/ws/{user_id}` (optional) or use HTTP polling endpoints only.

### Message Types

**Incoming Alert:**
```json
{
  "type": "alert",
  "data": {
    "id": 42,
    "title": "Security Alert",
    "message": "...",
    ...
  }
}
```

**System Alert:**
```json
{
  "type": "system_alert",
  "data": {
    "id": 43,
    "title": "System Maintenance",
    ...
  }
}
```

**Alert Update:**
```json
{
  "type": "alert_update",
  "data": {
    "alert_id": 42,
    "action": "read"  // or "dismissed"
  }
}
```

### Keep-Alive

Send `"ping"` to keep the connection alive. Server responds with `"pong"`.

## Native frontend integration

The active browser surface is static HTML/CSS/JavaScript. It does not import a component framework or use framework hooks.

- Static entry: `frontend/public/index.html`
- Alerts are consumed through the documented HTTP endpoints.
- WebSocket messages are read with the browser's native `WebSocket` API.
- Browser events are presentation only; they never grant authorization or mutate protected state.

Example read-only alert subscription:

```javascript
const socket = new WebSocket('ws://127.0.0.1:9898/api/v1/alerts/ws/1');
socket.addEventListener('message', (event) => {
  const message = JSON.parse(event.data);
  if (message.type === 'alert') {
    console.info('New alert', message.data);
  }
});
```

Do not add a frontend package manifest, third-party UI runtime, development server, or framework-specific test setup.
