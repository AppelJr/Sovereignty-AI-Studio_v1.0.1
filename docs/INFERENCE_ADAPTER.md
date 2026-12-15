# Inference adapter contract

## xAI external provider

The xAI adapter performs a real HTTPS Chat Completions request only when all of these conditions hold:

- The adapter is explicitly enabled.
- An API key and model identifier are supplied at runtime.
- The base URL is HTTPS and contains no embedded credentials, query, or fragment.
- The network policy is explicitly ONLINE, permits external access, and lists the exact host (no wildcard matching).
- A usage recorder is supplied. Without it, the provider call is denied before network access.

Example pipeline wiring (the pipeline persists the provider receipt to its SCAR ledger before returning the provider output):

```js
const { createSovereigntyPipeline } = require('../backend/integration/sovereignty_pipeline');

const pipeline = createSovereigntyPipeline({
  statePath: process.env.CANONICAL_STATE_PATH,
  scarPath: process.env.SCAR_LEDGER_PATH,
  ownerId: process.env.OWNER_ID,
  xai: {
    enabled: process.env.XAI_ENABLED === 'true',
    api_key: process.env.XAI_API_KEY,
    base_url: 'https://api.x.ai',
    model: process.env.XAI_MODEL,
    network_policy: {
      mode: process.env.CONNECTIVITY_MODE,
      allow_external: process.env.NET_PERMIT === 'true',
      allowed_hosts: ['api.x.ai']
    }
  }
});
```

Do not put API keys in repository files, SCAR events, logs, or usage receipts.

The adapter records one opaque ULPA v1.1 receipt per attempted provider invocation. When constructed through createSovereigntyPipeline, the pipeline supplies a SCAR-backed ULPA recorder automatically; direct createXaiAdapter use still requires the caller to provide a durable recorder. The receipt contains provider, model, opaque `question_ref`, input/output token counts, accounting status, and outcome. It never includes prompts, completions, API keys, or raw provider response bodies. A failed or missing usage recorder converts the provider result to `ULPA_RECORD_FAILED`; a successful provider response is not returned as successful when accounting persistence fails.

HTTP authentication, rate-limit, timeout, unavailable-provider, malformed-response, and accounting failures have distinct reason codes. Provider failures do not grant or revoke owner authority.

## Local runtime

The default local runtime does not generate an echo or placeholder model response. It returns `LOCAL_RUNTIME_NOT_CONFIGURED` until a real local model runtime is injected. An injected runtime must return an explicit `{ ok: true, output }` result. No network or provider call is made on the local route.


## Evidence cryptography boundary

The ULPA v1.1 record hash in this repository currently uses SHA3-512. The local SCAR JSONL chain currently uses SHA-256. Neither is BLAKE3, neither establishes signer identity, and the local SCAR logger does not create ML-DSA-87 or Ed25519 signatures. Do not describe these records as signed or BLAKE3-verified.

## Verification boundaries

The Node tests use an injected fetch implementation and a test usage recorder. They verify request construction, host allow-list enforcement, opaque question references, exactly-one ULPA v1.1 receipt, local SCAR persistence-before-return under a mocked provider call, failure behavior, and the local-runtime boundary. They do not verify a live xAI credential, live network connectivity, ULPA persistence in a deployed service, or a deployed local model runtime.
