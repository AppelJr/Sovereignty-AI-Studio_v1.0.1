# Installation and runtime binding

1. Install the repository package and declared dependencies.
2. Construct the canonical SCAR ledger with the production root-of-trust signer.
3. Replace the process-memory-only ledger with a persistence-backed implementation that exposes:
   - `record(kind, actor, payload, event_class)`
   - `events`
   - `verify_chain() -> True`
   - `durable is True`
4. Inject the actual live registry provider.
5. Inject the Sovereignty-AI-Gate authorization verifier.
6. Inject two independent review verifiers through the review-of-review adapter.
7. Construct `AIModelWatcher`, then `WatcherAdapter`.
8. Inject `WatcherAdapter` into `SovereignBridge`.
9. Run the focused tests and full repository CI.
10. Do not enable production routing while any dependency or test is NOT_RUN, BLOCKED, or UNPROVEN.

The bridge refuses inference when no watcher adapter is injected. The current in-repository SCARLedger intentionally reports `durable=False`; it can prove in-process chain consistency but not restart persistence.
