# ULPA dashboard connection

The `DevAssist420SGHv119.html` page loads `ulpa-dashboard.js`. The dashboard server exposes an authenticated, read-only proxy to the canonical ULPA API.

## Runtime topology

```text
iPhone / browser
  │ same-origin GET /api/ulpa/*
  ▼
Studio server_9898.js :9898
  │ server-side Bearer token; loopback only
  ▼
ULPA API :9896
  │ strict AuditEvent allowlist
  ▼
ULPA HashChainLedger (JSONL, SHA-256 chain)
```

The dashboard never receives the ULPA bearer token. The proxy accepts only GET requests to the fixed status, ledger, comparison, and events routes. It refuses non-loopback upstream hosts and does not forward browser-supplied authorization headers.

## Start

Start the ULPA service as documented in `AI-SI-Universal-Loss-Prevention-Audit/docs/STUDIO-DASHBOARD-INTEGRATION.md`. In the Studio repository shell, load the same private token without printing it and start the dashboard:

```sh
export ULPA_API_HOST=127.0.0.1
export ULPA_API_PORT=9896
export ULPA_API_TOKEN="$(cat /absolute/path/to/AI-SI-Universal-Loss-Prevention-Audit/.ulpa-api-token)"
npm run dashboard
```

Do not print or commit the token. The UI adds an `ULPA` item to the bottom bar.

## Evidence semantics

- API unavailable: `NOT_CONNECTED`.
- No ledger file: integrity `NOT_RUN`, not PASS.
- Existing verified hash chain: integrity `VALID`; this is not signer authentication.
- Broken chain: `QUARANTINE`; no automatic repair.
- Model comparison includes only events accepted by ULPA's five-dimension invocation verifier.
- Missing numeric measurements display as `UNKNOWN`, never zero.
- Provider adapters, billing reconciliation, and signed SCAR remain their explicit source-reported states. The dashboard does not promote them to PASS.

The current Studio xAI adapter returns `CALL_NOT_IMPLEMENTED`; therefore this UI does not claim a live provider route. A real provider call site must use the ULPA `ProviderInvocationRecorder`, supply an independent evidence verifier, and use authoritative per-invocation evidence before any record can qualify for verified comparison.
