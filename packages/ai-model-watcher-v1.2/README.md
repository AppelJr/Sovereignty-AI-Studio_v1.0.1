# AI Model Watcher v1.2

Versioned repository package for assistant-side model activity observation and fail-closed model routing.

## Entry points

- `watchers.ai_model_watcher.AIModelWatcher`
- `bridge.watcher_adapter.WatcherAdapter`
- `ai_core.model_registry.ModelRegistryDocument`
- `sovereign.scar.ledger.SCARLedger.record`

## Scope

The watcher records exact model identity, request correlation ID, inference start, response latency, sanitized model error codes, registry resolution, and authorization/review decisions. It does not record user identity, prompts, response bodies, or message payloads.

## Required runtime dependencies

- Live model registry provider.
- Sovereignty-AI-Gate authorization verifier.
- Independent Layer 1 and Layer 2 review verifier.
- SCAR recorder with a valid append receipt and chain verification.
- Durable SCAR persistence. The repository's current SCARLedger is process-memory-only; it is not accepted for production routing.
- Exact provider ID mapping from the registry to the bridge provider implementation.

## Fail-closed behavior

No exact advertised model, failed model, stale registry, missing Gate receipt, missing independent review, missing durable SCAR, malformed receipt, or failed SCAR append means routing is denied. The bridge adapter records inference start before provider invocation and records completion or sanitized failure afterward.

## Offline fallback

The company-owned offline fallback is disabled. Its approval ID, approver, and actual RFC 3339 UTC approval timestamp remain null/PENDING. The watcher never manufactures an approval timestamp or advertises the fallback as a live registry model.

## Install

This package is integrated into the repository's existing Python modules. Install the repository's declared runtime and test dependencies, then configure the injected runtime dependencies at application startup. Do not enable production routing until durable SCAR and real Gate/review verifiers are connected and tested.

## Verification status

Repository source has been added. Tests must be executed in CI. This package does not claim production readiness or durable ledger behavior.
