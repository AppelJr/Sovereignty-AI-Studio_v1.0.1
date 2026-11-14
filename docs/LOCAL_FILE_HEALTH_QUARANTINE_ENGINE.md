# Local File Health & Quarantine Engine

## Status

- Scope approved.
- Initial implementation: bounded, offline, read-only inventory and static inspection.
- Runtime verification: not run in this source-only delivery.
- Quarantine, restore, working-copy repair, native iOS Files adapter, requirements-based completion scoring, and signed SCAR adapter: not implemented in this initial slice.

## Architecture

```text
iSH selected root
    -> bounded inventory / SHA-256
    -> static type-aware inspection
    -> exact duplicate grouping
    -> provisional health and coverage metrics
    -> JSON-serializable report
```

The scanner does not execute files, extract archives, access the network, create reports on disk, or mutate source files.

## Limits

```python
EngineConfig(
    max_files=10_000,
    max_depth=32,
    max_file_bytes=64 * 1024 * 1024,
    max_total_bytes=2 * 1024 * 1024 * 1024,
    chunk_bytes=1024 * 1024,
)
```

All limits are configurable and validated as positive. ZIP inspection reads central-directory metadata and performs CRC verification; it does not extract members. ZIP path traversal, extreme expansion ratios, and oversized archives are reported.

## Verdict semantics

- `PASS`: static checks completed without a detected issue.
- `FAIL`: malformed supported text, corrupt ZIP, or unsafe ZIP member detected.
- `NEEDS REVIEW`: unsupported/binary content or a bounded inspection limitation.
- `BLOCKED`: inaccessible, symlinked, out-of-scope, stale, or over-limit input.
- `NOT TESTED`: no runtime test evidence exists.

A successful hash does not establish that a file is safe or production-ready. Exact duplicates are grouped by SHA-256; no winner is inferred.

## Scope and limitations

The report describes only the selected root and paths visible to the process. It does not establish complete iPhone health. The iSH adapter cannot inspect protected iOS locations. A native Files document-picker adapter is a later phase.

The first implementation does not yet bind to `DurableSCARLedger`. Its output is a report object, not a signed audit receipt. A real RootOfTrust verifier/signer must be injected before claiming signed SCAR evidence.

## Verification

The test suite covers duplicate grouping, malformed JSON, symlink refusal, file-count and per-file limits, ZIP traversal, selected-path escape, source immutability, and JSONL parsing. Tests are authored but **not executed** in this delivery.
