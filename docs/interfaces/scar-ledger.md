# SCARLedger

## Purpose

Provide an append-only local evidence ledger for policy-relevant runtime events.

## Inputs

- timestamp
- participant identity
- action
- policy/version
- result and reason
- request identity
- bounded metadata

## Outputs

- immutable event ID
- deterministic serialized event
- integrity hash
- verification result

## Failure behavior

A ledger append failure must not be silently ignored. Protected operations fail closed unless the policy explicitly permits a safe degraded mode. Mutation, truncation, malformed serialization, or hash mismatch is a threat condition.

## Required event fields

```text
event_id
timestamp
participant_id
action
policy_version
result
reason
previous_hash
integrity_hash
```

## Privacy rules

Do not record credentials, session keys, private keys, raw prompts, raw documents, vault contents, or raw private payloads. Use references, classifications, and one-way digests where evidence is necessary.

## Cryptographic profile and migration

- New SCAR events use **BLAKE3-512** over recursively key-sorted canonical JSON.
- New digest fields are raw 128-character lowercase hexadecimal values and include an explicit `hash_algorithm: BLAKE3-512` field.
- Historical entries written before this profile, with no `hash_algorithm` field, are verified as legacy SHA-256 only. They are never rewritten or silently rehashed.
- The first BLAKE3-512 event links to the exact last legacy hash and labels `prev_hash_algorithm: SHA-256`. Subsequent events link to BLAKE3-512 hashes.
- Downgrading to SHA-256 after a BLAKE3-512 event is rejected.
- The separate historical `scar/scar.jsonl` artifact is not rewritten or merged by this logger.

Hash linkage detects modification; it is not a signature or authorization. Signed SCAR verification remains a separate trust operation.
