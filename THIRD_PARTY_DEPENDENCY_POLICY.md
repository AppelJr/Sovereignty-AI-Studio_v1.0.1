# Third-Party Dependency and Runtime Prohibition

**Owner decision: DENY. Zero tolerance.**

This repository must not introduce or execute third-party testing frameworks, UI frameworks, build adapters, or workflow actions without explicit, scoped owner ACCEPT.

## Explicitly prohibited

- Jest, Testing Library, jest-dom, @types/jest, and all Jest integrations.
- React, React DOM, react-scripts, JSX/TSX runtime source, and React development servers.
- Third-party GitHub Actions referenced by workflow uses directives.
- New third-party packages or transitive dependency trees without explicit owner ACCEPT.

## Required native mechanisms

- JavaScript tests: Node.js built-in node:test and node:assert, plus repository-owned first-party harnesses.
- Runtime: native Node.js APIs and the existing Sovereignty-owned runtime architecture.
- Offline checks: repository-owned deterministic scripts that require no package installation or network access.
- Dependency inventory: inspect package manifests, every lockfile, vendored manifests, and resolved dependency trees.

## Enforcement

- Fail closed on forbidden package names in manifests and lockfiles.
- Fail closed on forbidden imports, file extensions, dev-server scripts, and workflow action references in active scope.
- Include vendored copies and nested repositories in the inventory.
- Distinguish guardian detector literals from active runtime use without excluding whole source directories.
- A clean lint run is not evidence of dependency absence.
- No substitution of another third-party tool is permitted as a workaround.

## Authority

Only the Human Owner can ACCEPT an exception. Provider/model/tool recommendations do not grant authority. No dependency or action may be added on inference, convenience, CI convention, or assumed permission.

Incident reference: SOV-INC-2026-12-25-001.