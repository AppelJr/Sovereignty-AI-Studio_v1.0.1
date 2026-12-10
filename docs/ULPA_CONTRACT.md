# Universal Loss Prevention Audit (ULPA)

Status: first integration contract, not a certification claim.

ULPA attaches an evidence-ready record to each governed Studio pipeline decision. It records operation, actor, task, outcome, model attribution, enumerations, measured resources, and waste-prevention assessment. It is embedded in existing SCAR event details so the SCAR hash chain binds the ULPA record.

## Model attribution
Every ULPA record and each attached enumeration carries provider/model attribution:
- \`INVOKED\`: exact provider ID and model ID are mandatory.
- \`NOT_INVOKED\`: model ID must be null; provider identifies the selected boundary (for example \`xai\`, \`local\`, or \`none\`).
- \`UNKNOWN\`: use only when evidence cannot establish whether invocation occurred. This is not a PASS condition.

Never substitute a model family guess, marketing label, or this audit assistant's model for the runtime model actually invoked. This audit and code-authoring session used GPT-6; that does not mean the Studio runtime invoked GPT-6.

## Waste inventory
Every record contains all controlled categories:
- duplicate_work
- unnecessary_model_invocation
- context_overrun
- retry_exhaustion
- idle_compute
- network_egress
- unbounded_output
- failed_dispatch
- stale_artifact
- duplicate_storage
- unauthorized_execution
- evidence_gap
- dependency_drift
- license_provenance_gap
- test_coverage_gap

States: \`MEASURED\`, \`AVOIDED\`, \`NOT_MEASURED\`, \`NOT_APPLICABLE\`. Unknown quantities remain null. Zero is reserved for measured zero. Avoided quantities require evidence; ULPA does not infer savings.

## Resource counters
Supported counters: duration_ms, input_tokens, output_tokens, input_bytes, output_bytes, network_bytes, storage_bytes, memory_bytes. Missing measurements remain null.

## Evidence and limits
ULPA record hashes use SHA3-512 with domain separation. When embedded in Studio SCAR details, SCAR's own chain hash binds the ULPA record. Neither hash proves identity, truth, authorization, or external model invocation by itself. Provider invocation evidence must come from the actual adapter/transport.

The first implementation adds the ULPA record factory and tests. Runtime integration must supply exact provider-returned model metadata. Do not mark the full 16-repository stack operational until each repository has its own CI and end-to-end evidence.
