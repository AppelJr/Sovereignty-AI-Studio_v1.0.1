# Inference adapter contract

## xAI external provider

The xAI adapter performs a real HTTPS Chat Completions request only when all of these conditions hold:

- The adapter is explicitly enabled.
- An API key and model identifier are supplied at runtime.
- The base URL is HTTPS and contains no embedded credentials, query, or fragment.
- The network policy is explicitly ONLINE, permits external access, and lists the exact host (no wildcard matching).
- A usage recorder is supplied. Without it, the provider call is denied before network access.

Example wiring (the recorder must be the application's connected ULPA implementation):

```js
const { createXaiAdapter } = require('../backend/inference/xai_adapter');

const xai = createXaiAdapter({
  enabled: process.env.XAI_ENABLED === 'true',
  api_key: process.env.XAI_API_KEY,
  base_url: 'https://api.x.ai',
  model: process.env.XAI_MODEL,
  network_policy: {
    mode: process.env.CONNECTIVITY_MODE,
    allow_external: process.env.NET_PERMIT === 'true',
    allowed_hosts: ['api.x.ai']
  },
  usage_recorder: recordUlpaUsage
});
```

Do not put API keys in repository files, SCAR events, logs, or usage receipts.

The adapter records one opaque receipt per attempted provider invocation. The receipt contains provider, model, opaque `question_ref`, input/output token counts, accounting status, and outcome. It never includes prompts, completions, API keys, or raw provider response bodies. A failed or missing usage recorder converts the provider result to `ULPA_RECORD_FAILED`; a successful provider response is not returned as successful when accounting persistence fails.

HTTP authentication, rate-limit, timeout, unavailable-provider, malformed-response, and accounting failures have distinct reason codes. Provider failures do not grant or revoke owner authority.

## Local runtime

The default local runtime does not generate an echo or placeholder model response. It returns `LOCAL_RUNTIME_NOT_CONFIGURED` until a real local model runtime is injected. An injected runtime must return an explicit `{ ok: true, output }` result. No network or provider call is made on the local route.

## Verification boundaries

The Node tests use an injected fetch implementation and a test usage recorder. They verify request construction, host allow-list enforcement, accounting receipts, failure behavior, and the local-runtime boundary. They do not verify a live xAI credential, live network connectivity, ULPA persistence in a deployed service, or a deployed local model runtime.
