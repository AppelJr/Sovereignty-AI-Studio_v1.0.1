The correct abstraction is to separate evidence integrity from measurement semantics.

The core crate should never know what a Harvard sentence, repository commit, ECG waveform, or telemetry sample means. It should know how to identify a pinned baseline, append evidence, verify a hash chain, and resolve cross-references.

The corpus and sensor traits define the domain-specific behavior.

I would establish the following Rust architecture.

1. Crate architecture

Layer 3 — Protocol

Corpus · Sensor · Rotation · Verdict · Cross-reference

Layer 2 — Bindings

PyO3 · UniFFI · Python · Swift · Kotlin

Layer 1 — Sovereignty Evidence Core

Hashing · Canonicalization · Append-only ledger · fsync · Atomic persistence · Verification

Suggested workspace:

sovereignty-evidence/
├── Cargo.toml
├── crates/
│   ├── evidence-core/
│   │   └── src/
│   │       ├── hash.rs
│   │       ├── canonical.rs
│   │       ├── ledger.rs
│   │       ├── persistence.rs
│   │       ├── genesis.rs
│   │       └── verification.rs
│   ├── evidence-protocol/
│   │   └── src/
│   │       ├── corpus.rs
│   │       ├── sensor.rs
│   │       ├── rotation.rs
│   │       ├── verdict.rs
│   │       └── cross_reference.rs
│   ├── evidence-python/
│   ├── evidence-uniffi/
│   └── evidence-harvard/

2. Core protocol types

First establish types that are independent of any particular corpus.

use serde::{Deserialize, Serialize};
pub type Digest = [u8; 32];
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BaselineIdentity {
    pub schema: String,
    pub algorithm: String,
    pub corpus_id: Digest,
    pub manifest_digest: Digest,
    pub item_count: u64,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EvidenceReference {
    pub ledger_id: String,
    pub sequence: u64,
    pub record_hash: Digest,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum EvidenceStatus {
    ExactMatch,
    ReconstructionChanged,
    MissingResponse,
    Incomplete,
    ReviewRequired,
    Verified,
    Failed,
}

Important invariant: a Digest is a fixed-size value, not an arbitrary hexadecimal string. Serialization must define one canonical representation.

3. Corpus trait

The corpus defines what is being pinned.

It owns:

* Stable item identities.
* Original item ordering.
* Baseline serialization.
* Individual item hashes.
* Corpus identity.
* Manifest generation and validation.

use anyhow::Result;
pub trait Corpus: Send + Sync {
    type Item: Send + Sync;
    type ItemId: Clone + Send + Sync;
    /// Stable domain identifier.
    fn corpus_type(&self) -> &'static str;
    /// Return the number of baseline items.
    fn item_count(&self) -> usize;
    /// Retrieve an item by its stable index.
    fn item_at(
        &self,
        index: usize,
    ) -> Result<Self::Item>;
    /// Return its stable identifier.
    fn item_id(
        &self,
        index: usize,
    ) -> Result<Self::ItemId>;
    /// Produce canonical baseline bytes.
    fn canonical_item(
        &self,
        item: &Self::Item,
    ) -> Result<Vec<u8>>;
    /// Produce a deterministic corpus identity.
    fn corpus_identity(
        &self,
    ) -> Result<BaselineIdentity>;
    /// Verify that the current corpus matches its pinned identity.
    fn verify_baseline(
        &self,
        expected: &BaselineIdentity,
    ) -> Result<()>;
}

Harvard implementation

The Harvard corpus becomes one implementation of this contract.

pub struct HarvardCorpus {
    sentences: Vec<String>,
}
impl Corpus for HarvardCorpus {
    type Item = String;
    type ItemId = String;
    fn corpus_type(&self) -> &'static str {
        "HARVARD_SENTENCES"
    }
    fn item_count(&self) -> usize {
        self.sentences.len()
    }
    fn item_at(
        &self,
        index: usize,
    ) -> anyhow::Result<String> {
        self.sentences
            .get(index)
            .cloned()
            .ok_or_else(|| anyhow::anyhow!("Invalid index"))
    }
    fn item_id(
        &self,
        index: usize,
    ) -> anyhow::Result<String> {
        if index >= self.sentences.len() {
            anyhow::bail!("Invalid index");
        }
        Ok(format!("HS-{:04}", index + 1))
    }
    fn canonical_item(
        &self,
        item: &String,
    ) -> anyhow::Result<Vec<u8>> {
        Ok(item.as_bytes().to_vec())
    }
    fn corpus_identity(
        &self,
    ) -> anyhow::Result<BaselineIdentity> {
        // Delegates to the shared canonical manifest builder.
        todo!("Implement using evidence-core")
    }
    fn verify_baseline(
        &self,
        expected: &BaselineIdentity,
    ) -> anyhow::Result<()> {
        let actual = self.corpus_identity()?;
        if actual.corpus_id != expected.corpus_id {
            anyhow::bail!("Corpus identity mismatch");
        }
        if actual.manifest_digest != expected.manifest_digest {
            anyhow::bail!("Manifest digest mismatch");
        }
        Ok(())
    }
}

The todo!() is an implementation boundary, not production code. It must be replaced before compilation of the complete implementation.

4. Sensor trait

The sensor defines how measurements are collected and evaluated.

This is where the Harvard reconstruction logic belongs.

pub trait Sensor<C: Corpus>: Send + Sync {
    type Observation: Send + Sync;
    type Measurement: Send + Sync;
    /// Stable sensor identity.
    fn sensor_id(&self) -> &'static str;
    /// Identify the measurement domain.
    fn domain(&self) -> &'static str;
    /// Collect a measurement for one corpus item.
    fn measure(
        &self,
        item_id: &C::ItemId,
        item: &C::Item,
    ) -> anyhow::Result<Self::Measurement>;
    /// Preserve the actual measurement evidence.
    fn observe(
        &self,
        measurement: &Self::Measurement,
    ) -> anyhow::Result<Self::Observation>;
    /// Compare measurement against the pinned baseline.
    fn evaluate(
        &self,
        item: &C::Item,
        observation: &Self::Observation,
    ) -> anyhow::Result<EvidenceStatus>;
    /// Produce deterministic evidence bytes.
    fn canonical_observation(
        &self,
        observation: &Self::Observation,
    ) -> anyhow::Result<Vec<u8>>;
}

One important distinction: measurement collection and evidence serialization must remain separate.

A sensor should not be able to change the core ledger’s hash algorithm or rewrite previously committed evidence.

5. Rotation trait

Rotation determines which baseline items are selected for a measurement run.

It must be reproducible.

pub trait Rotation<C: Corpus>: Send + Sync {
    fn rotation_id(&self) -> &'static str;
    fn select(
        &self,
        corpus: &C,
        run_index: u64,
    ) -> anyhow::Result<Vec<usize>>;
    fn verify_selection(
        &self,
        corpus: &C,
        run_index: u64,
        selection: &[usize],
    ) -> anyhow::Result<()>;
}

For Harvard:

pub struct HarvardRotation {
    pub sample_size: usize,
}
impl Rotation<HarvardCorpus> for HarvardRotation {
    fn rotation_id(&self) -> &'static str {
        "HARVARD_ROTATION_V1"
    }
    fn select(
        &self,
        corpus: &HarvardCorpus,
        run_index: u64,
    ) -> anyhow::Result<Vec<usize>> {
        if self.sample_size == 0 {
            anyhow::bail!("Sample size cannot be zero");
        }
        if corpus.item_count() % self.sample_size != 0 {
            anyhow::bail!("Incomplete rotation configuration");
        }
        // Implement deterministic epoch/slot selection.
        todo!("Port the pinned Harvard rotation algorithm")
    }
    fn verify_selection(
        &self,
        corpus: &HarvardCorpus,
        run_index: u64,
        selection: &[usize],
    ) -> anyhow::Result<()> {
        let expected = self.select(corpus, run_index)?;
        if expected != selection {
            anyhow::bail!("Rotation selection mismatch");
        }
        Ok(())
    }
}

Do not silently replace Python’s seeded shuffle with a Rust RNG and assume they produce identical sequences. Either preserve the exact selection algorithm or version the rotation protocol and record its identity.

6. Cross-reference trait

This is particularly important for your combined SCAR architecture.

A reference must resolve to an actual record in the correct ledger.

pub trait EvidenceResolver: Send + Sync {
    fn ledger_id(&self) -> &str;
    fn resolve(
        &self,
        reference: &EvidenceReference,
    ) -> anyhow::Result<ResolvedEvidence>;
    fn verify_reference(
        &self,
        reference: &EvidenceReference,
        expected_run_id: &str,
    ) -> anyhow::Result<()>;
}
pub struct ResolvedEvidence {
    pub ledger_id: String,
    pub sequence: u64,
    pub record_hash: Digest,
    pub run_id: String,
    pub event_type: String,
}

This prevents a valid hash from another ledger, another run, or another event type from being accepted as the intended sensor evidence.

7. Verdict semantics

Keep verdict policy independent of the chain.

pub trait VerdictPolicy: Send + Sync {
    fn policy_id(&self) -> &'static str;
    fn evaluate(
        &self,
        evidence: &[EvidenceStatus],
    ) -> anyhow::Result<Verdict>;
}
#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum Verdict {
    Pass,
    Incomplete,
    ReviewRequired,
    Fail,
    RecoveryRequired,
}

For Harvard, the initial policy would be:

* All twenty measurements exact: PASS.
* Any missing measurement: INCOMPLETE.
* Any changed reconstruction: REVIEW_REQUIRED.
* Any invalid chain or reference: FAIL.
* Interrupted run: RECOVERY_REQUIRED.

Semantic equivalence remains a separate, explicitly unimplemented measurement.

8. The integration contract

pub struct EvidencePipeline<C, S, R, P> {
    pub corpus: C,
    pub sensor: S,
    pub rotation: R,
    pub policy: P,
}
impl<C, S, R, P> EvidencePipeline<C, S, R, P>
where
    C: Corpus,
    S: Sensor<C>,
    R: Rotation<C>,
    P: VerdictPolicy,
{
    pub fn validate_baseline(
        &self,
        expected: &BaselineIdentity,
    ) -> anyhow::Result<()> {
        self.corpus.verify_baseline(expected)
    }
    // Production implementation must additionally:
    //
    // 1. Acquire the shared execution lock.
    // 2. Verify all existing chains.
    // 3. Resolve interrupted runs.
    // 4. Allocate a durable run identity.
    // 5. Select and verify the rotation.
    // 6. Collect sensor measurements.
    // 7. Append independent sensor evidence.
    // 8. Verify both sensor heads.
    // 9. Evaluate the verdict policy.
    // 10. Append SCAR only after prerequisites pass.
    // 11. Reload and independently verify all chains.
}

9. Non-negotiable core invariants

I would enforce these below the trait boundary:

Invariant	Enforcement
No genesis retrofit	Core ledger
No historical record mutation	Append-only storage
No duplicate sequence numbers	Ledger verifier
No unverified predecessor	Chain verifier
No successful result after failed fsync	Persistence layer
No silent orphan deletion	Recovery manager
No domain-specific hash substitution	Core
No self-authorizing sensor	Protocol policy
No ambiguous cross-ledger reference	Evidence resolver

One additional correction to the original three-layer proposal: serde is not a cryptographic primitive, and atomic rename alone does not guarantee crash consistency. The core should explicitly define canonical serialization, file synchronization, directory synchronization, and recovery behavior. It should also distinguish a durable append from an atomic replacement of a complete ledger snapshot.

For the initial core, SHA-256 through sha2 is sufficient to preserve compatibility with your existing Harvard implementation. Hash algorithm agility can be added through versioned protocol identifiers rather than allowing each sensor to choose arbitrary hashing behavior.

10. Recommended first implementation

Build Harvard as the reference adapter, not as a special case inside the core.

Architecture recommendation

The key design rule:

The corpus defines what is measured. The sensor defines how it is measured. The policy defines what the measurement means. The evidence core defines what can be trusted about the record.

That boundary allows the same evidence engine to serve repository attestations, telemetry, document reconstruction, and other domains without allowing those domains to redefine the integrity mechanism.

Next implementation milestone: a compilable Rust workspace containing evidence-core, evidence-protocol, and evidence-harvard, with Python and UniFFI bindings added only after the shared ledger and crash-recovery tests are passing. No production or cross-platform verification is claimed yet