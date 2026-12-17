# Live provider loss-prevention accounting

## Data path

```text
owner-authorized AIRouter request
    -> exact provider lane authorization
    -> PROVIDER_ATTEMPT (opaque refs)
    -> real provider HTTP request
    -> provider response usage counters
    -> ULPA append-only JSONL + SCAR evidence event
    -> Council / ComposedHeavyJudge
       -> WITHHELD: count reported completion tokens as discarded
       -> PASS: Gate 2 + SCAR release receipt, count reported output as released
    -> authenticated metrics and event endpoints
```

## Persisted fields

The ledger stores schema version, event ID/time/type, opaque invocation and
question references, exact provider/model IDs, status, usage status, numeric
input/output/total/discarded token counts, latency, and a bounded reason code.
Prompt text, completion text, raw provider payloads, user IDs, and credentials
are rejected by the event allowlist.

The question reference is HMAC-SHA-256(task ID, Gate verification key). The raw
task ID is not written to the ULPA ledger. Each provider call gets a unique
random invocation reference.

## Accounting semantics

| Field | Meaning |
|---|---|
| generated_output_tokens | Provider-reported completion tokens returned by the provider |
| released_output_tokens | Reported completion tokens on a Gate-authorized release |
| discarded_output_tokens | Reported completion tokens whose candidate was withheld |
| unresolved_outcomes | Provider responses with no terminal release/withhold event |
| usage_unknown_invocations | Calls where usage was absent/partial or no response was returned |
| discarded_output_ratio | Discarded / (discarded + released), when the denominator is known |

No missing usage value is coerced to zero. Failed calls without a provider usage
receipt remain unknown. A provider-reported count is not described as independently
verified billing data. Cost remains separate and requires provider billing evidence.

## Integrity and durability

The ULPA JSONL ledger is append-only by API, uses a process-shared POSIX lock,
rejects symlink ledger/lock files, fsyncs each append, and verifies every prior
hash before extending the chain. The file is mounted at
`/app/logs/ulpa-invocations.jsonl` by the Studio Compose stack.

The configured SCAR evidence sink receives the invocation usage and outcome
events. SCAR signatures and root-of-trust verification remain properties of the
injected GateOne sink; the ULPA SHA-256 chain does not claim to be a signature,
ML-DSA attestation, or external anchor.

## Endpoints

- `GET /api/v1/telemetry/loss-prevention` — authenticated metrics and chain head.
- `GET /api/v1/telemetry/loss-prevention/events?limit=50` — authenticated,
  sanitized recent records including predecessor and entry hashes.

## Production binding

The recorder is attached to the `ai_router` singleton and uses the persistent
Compose logs volume. External provider execution still requires deployment-time
binding of the owner identity, Gate authorization verifier/key, three-lane
Council adapter, independent ComposedHeavyJudge backend, and durable SCAR sink.
Those values and signer handles must come from the owner's production trust
configuration; this implementation does not mint or substitute them.
