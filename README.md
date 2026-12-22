

## Provider-Machine Accountability Contract — 2026-12-22

### Acting principal

AI-assistant-initiated project operations MUST identify the acting machine principal as:

```text
principal_type: provider-machine
principal_id: provider-machine:openai/chatgpt
display_label: Provider Machine
human_owner: Derek (owner authority; not the machine signer)
github_actor: AppelJr
```

The provider-machine label makes the assistant's operational responsibility explicit. It is not a human identity, owner authority, GitHub account, or claim that the assistant holds the owner's private key.

### Three independent identity dimensions

1. **Identity** — which principal executed the operation (`provider-machine:openai/chatgpt`).
2. **Authorization** — which owner decision and policy granted the exact capability, scope, branch, and time window.
3. **Provenance** — which provider/model, runtime, tool, repository, branch, commit, and evidence produced the result.

Never collapse these dimensions into one signer field. DevAssist420 coordinates; it does not grant authority. Human Owner remains final authority.

### Mandatory machine-action evidence

Every state-changing provider-machine action MUST emit a durable append-only action receipt. Minimum fields:

- record type and schema version;
- provider-machine principal ID and display label;
- provider and exact model ID (or explicit `UNAVAILABLE`);
- action/tool and target resource;
- repository, branch, base SHA, and resulting commit SHA where applicable;
- owner authorization reference, policy version, capability, scope, expiry/revocation state;
- provenance reference and UTC timestamp;
- result using `PASS`, `FAIL`, `NOT_RUN`, `BLOCKED`, or `UNPROVEN`;
- digest and signature metadata only when actually computed and independently verified.

No prompts, completions, secrets, private keys, or private-vault contents may enter the operational receipt. ULPA records invocation accounting separately and uses opaque question references.

### Provider-machine key lifecycle

The provider-machine principal has a reserved role identity, but its signing key is currently **NOT_PROVISIONED**.

- Generate a separate keypair inside the authorized runtime/HSM/enclave.
- Never reuse the Human Owner's Ed25519 key.
- Never commit a private key or place it in documentation.
- Register the public key, fingerprint, algorithm, key ID, validity period, revocation state, and verifier policy.
- Until independent verification succeeds, machine receipts MUST remain marked unsigned/unsealed.

### Owner-supplied seal evidence

The owner supplied a December 22, 2026 device transcript reporting SHA3-512 hashing and successful OpenSSH Ed25519 verification for the artifact (`file` namespace), SCAR receipt (`scar` namespace), and final seal manifest (`scar` namespace). The reported final manifest digest is:

```text
2bea057829a468bd92f502bcd94bc44896c4d211ffea8caa86d27a67672c749cb0306353c278da80a501715ad5b6f4ec7e6d88a352db081ebfe1b4bcf0ce8471
```

The owner signer is reported as `Derek`, fingerprint `SHA256:SJnfIL40HIANkOq52twnHOpAkPMvfVTppFPN8hfDRq0`. This evidence authenticates only the named owner artifacts. It does not provision or authenticate the separate provider-machine key and does not establish runtime-wide SCAR signing.

### Current implementation status

This contract is documented. Runtime-wide action interception, durable provider-machine receipts, provider-machine key generation/registration, signed receipt verification, and independent SCAR anchoring remain **NOT_IMPLEMENTED / NOT_PROVISIONED** until demonstrated by code and tests. Dashboard projections are derived views and MUST NOT create authorization or claim verification by themselves.
