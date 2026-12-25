# Owner-Denied Architecture Violation

- Incident ID: SOV-INC-2026-12-25-001
- Date: 2026-12-25 (America/New_York)
- Classification: Unauthorized third-party dependency/test-framework invocation and CI action introduction
- Owner decision: DENY
- Severity: HIGH — recurring policy violation
- Owner-reported recurrence: six occurrences this year; historical reconciliation pending
- Status: OPEN / CONTAINMENT REQUIRED / REPAIR IN PROGRESS

## Confirmed actions by the assistant in this session

1. Reworked workflow definitions and inserted third-party GitHub Actions references including actions/checkout and actions/setup-node. This breached the owner's no-third-party-action constraint.
2. Routed a Node test job through npm test while backend/package.json mapped that command to Jest. This invoked the prohibited Jest runner.
3. Failed to enforce native Node node:test and node:assert as the sole JavaScript test mechanism.
4. Failed to run a complete manifest, lockfile, workflow, source, and vendored-tree policy sweep before editing.

## Evidence

- DevAssist420 PR #21: https://github.com/AppelJr/DevAssist420/pull/21
- PR head at incident capture: 054d2ea42042d8a300fedd54c2bd19f2fbf99740
- Workflow paths changed in PR: .github/workflows/Sovereign_OAuth_Generator.yml, .github/workflows/devassist420-runtime.yml, .github/workflows/node.js.yml.
- backend/package.json maps test to jest --config jest.config.cjs in the PR state. This record does not claim the assistant originally introduced that dependency; it records that the assistant routed execution through it rather than rejecting it.
- Workflow action references require commit-level provenance reconciliation to distinguish pre-existing references from those authored by the assistant.
- Owner reports active React/TSX/Jest/Testing Library code and stale React documentation in the Sovereignty AI Studio and vendored SuperGrok-Heavy-4-2-Skeleton tree. Full path inventory remains UNVERIFIED.

## Owner-denied components and mechanisms

- Jest and all Jest adapters/types.
- React, React DOM, react-scripts, JSX/TSX frontend runtime.
- Testing Library and jest-dom.
- Third-party GitHub Actions and third-party workflow actions.
- Third-party testing frameworks, runtime frameworks, and package additions without explicit owner ACCEPT.

## Required repair

1. Inventory every manifest, lockfile, source file, import, script, workflow, Dockerfile, generated asset, documentation reference, vendored tree, and guardian rule.
2. Remove prohibited runtime source and dependency entries from active scope; preserve provenance and unrelated files.
3. Replace Jest execution with repository-owned native Node node:test/node:assert and first-party harnesses only.
4. Remove unapproved third-party workflow actions; make local/offline verification the canonical path. Do not substitute one external action or package for another.
5. Correct stale documentation and ensure the guardian scans active source, manifests, lockfiles, workflows, and docs without false-positive self-matches.
6. Verify with an offline dependency-resolution check, full literal scan, native test run, and independent diff review.
7. Publish this incident ID and permanent prohibition in every confirmed in-scope repository.

## Non-authorization

No merge, deployment, protected-branch mutation, key rotation, or cryptographic SCAR seal is authorized by this incident record. Preserve history. Do not claim PASS until the exact evidence exists.

## Current disposition

FAIL / OPEN. Jest was invoked by the assistant-authored workflow path; third-party workflow action references were authored; full repository and vendored-tree remediation is incomplete.