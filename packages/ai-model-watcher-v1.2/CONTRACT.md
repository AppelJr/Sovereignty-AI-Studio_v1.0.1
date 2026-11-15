# AI Model Watcher & Review-of-Review Contract v1.2

## Authority

The watcher is an observer and routing gate. It is not an authorization authority. Gate authorization and independent review receipts are mandatory inputs. Human Owner authority remains outside the watcher.

## Observed subject

The subject is assistant-side model activity: exact model selection/resolution, inference start, response completion, and model errors. User identity and user content are not watcher telemetry.

## Evidence contract

Every material decision calls `scar.record(kind=..., actor=..., payload=...)`. The returned receipt must contain a non-empty event hash and the SCAR chain must verify. A failed append or invalid receipt blocks the protected operation.

## Privacy

Permitted telemetry fields are limited to model ID, provider ID, registry ID, request correlation ID, policy/approval references, reviewer IDs, evidence references, bounded latency, and sanitized error code. Prompts, responses, raw message bodies, credentials, and user identity telemetry are prohibited.

## Registry

Only fresh, schema-valid registry advertisements are eligible. Model identity matching is exact. No fuzzy matching, static model catalog, or implicit model substitution is allowed.

## Offline fallback

The company fallback is a separate policy route, not a live registry advertisement. It is disabled until a real approval record supplies approval_id, approved_by, and immutable approved_at_utc. The timestamp must be a valid RFC 3339 UTC timestamp copied from the actual approval record. Runtime-generated approval timestamps are prohibited.

## Durability boundary

The current repository SCARLedger stores events in process memory. It exposes a record adapter and chain verification but is not durable across process restarts. Therefore the watcher denies model routing unless the injected SCAR implementation explicitly reports durable=true. This is a deliberate production gate, not a claim that persistence is already implemented.

## Status

Specification and source integration only. Runtime credentials, signer verification, durable persistence, Gate verifier, independent reviewers, and CI execution remain separate acceptance gates.
