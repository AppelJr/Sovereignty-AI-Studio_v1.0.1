#!/usr/bin/env python3
"""Repository-owned no-fly guard.

Scans active source, manifests, lockfiles, workflows, frontend/vendor trees,
scripts, and documentation. Only the detector and explicit policy/incident
records are exempt from literal self-matching; no whole source/docs directory
is excluded. Uses Python standard library only and never mutates files.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv",
    ".pytest_cache", ".mypy_cache", "dist", "build", "coverage",
}
SKIP_FILES = {
    "scripts/native_test_runner.py",
    "frontend/scripts/verify-sovereign-frontend.js",
    "guard/sovereign-guard.py",
    "scripts/guardian_minimal.py",
    "scripts/sg_sanitize_audit.py",
    "PLATFORM.json",
    "THIRD_PARTY_DEPENDENCY_POLICY.md",
    "INCIDENTS/2026-12-25-OWNER-DENIED-THIRD-PARTY-DEPENDENCY-RECURRENCE.md",
}
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip",
    ".gz", ".bin", ".wasm", ".ttf", ".woff", ".woff2", ".mp4", ".mov",
}
CODE_PATTERNS = [
    (re.compile(r"""(?:from|import)\s+['"]react['"]""", re.I), "React import"),
    (re.compile(r"\breact-dom\b", re.I), "React DOM runtime"),
    (re.compile(r"\breact-scripts\b|create-react-app", re.I), "React scaffold/runtime"),
    (re.compile(r"@testing-library/(?:react|jest-dom)|@types/jest", re.I), "Testing Library/Jest package"),
    (re.compile(r"""(^|[\s"'])jest([\s"']|$)|jest\.config|jest\.setup""", re.I), "Jest runner/config"),
    (re.compile(r"REACT_APP_[A-Z0-9_]+|react-scripts\s+start|localhost:3000", re.I), "React dev-server configuration"),
    (re.compile(r'"(?:react|react-dom|react-scripts|jest|@testing-library/react|@testing-library/jest-dom|@types/jest)"\s*:', re.I), "Forbidden manifest dependency"),
    (re.compile(r"\b(?:pytest|pytest-asyncio|flake8|pylint|ruff|mypy|njsscan|pip-audit)\b", re.I), "Forbidden third-party test or lint tool"),
    (re.compile(r'"node_modules/(?:react|react-dom|react-scripts|jest|@testing-library/react|@testing-library/jest-dom|@types/jest)"', re.I), "Forbidden lockfile package"),
]
DOC_TERMS = re.compile(r"\bReact\b|\.tsx\b|\.jsx\b|\bJest\b|@testing-library|\bpytest\b|\bflake8\b|\bpylint\b|\bruff\b|\bmypy\b|\bpip-audit\b|\bnjsscan\b", re.I)
DOC_ARCHIVE_MARKERS = re.compile(r"legacy|archived|archive-only|historical|not active runtime|prohibited|owner-denied", re.I)
WORKFLOW_ACTION = re.compile(r"^\s*(?:-\s*)?uses\s*:\s*(?!\./)", re.M)


def relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def text_file(path: Path) -> str | None:
    if path.suffix.lower() in BINARY_SUFFIXES:
        return None
    try:
        if path.stat().st_size > 2_000_000:
            return None
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def scan(root: Path) -> list[tuple[str, int, str, str]]:
    hits: list[tuple[str, int, str, str]] = []
    for directory, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if name not in SKIP_DIRS)
        for filename in sorted(filenames):
            path = Path(directory) / filename
            rel = relative(root, path)
            if rel in SKIP_FILES:
                continue
            content = text_file(path)
            if content is None:
                continue

            suffix = path.suffix.lower()
            is_workflow = ".github/workflows/" in rel and suffix in {".yml", ".yaml"}
            is_manifest = filename in {
                "package.json", "package-lock.json", "npm-shrinkwrap.json",
                "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb",
            }
            is_code = suffix in {".js", ".cjs", ".mjs", ".ts", ".tsx", ".jsx", ".py", ".swift", ".rs", ".html", ".css", ".scss", ".json", ".yaml", ".yml"}

            if suffix in {".tsx", ".jsx"}:
                hits.append((rel, 1, "Forbidden source extension", suffix))
            if is_workflow:
                for match in WORKFLOW_ACTION.finditer(content):
                    line = content.count("\n", 0, match.start()) + 1
                    hits.append((rel, line, "Third-party workflow action", match.group(0).strip()))

            # Active code/config/manifests are scanned literally.
            if is_code or is_manifest:
                for pattern, label in CODE_PATTERNS:
                    for match in pattern.finditer(content):
                        line = content.count("\n", 0, match.start()) + 1
                        hits.append((rel, line, label, match.group(0)))

            # Documentation is scanned for stale active-runtime claims. A
            # document explicitly marked legacy/archive/historical is retained
            # as evidence but not treated as an active runtime declaration.
            if suffix in {".md", ".txt", ".mmd"}:
                header = "\n".join(content.splitlines()[:12])
                if not DOC_ARCHIVE_MARKERS.search(header):
                    for match in DOC_TERMS.finditer(content):
                        line = content.count("\n", 0, match.start()) + 1
                        hits.append((rel, line, "Unmarked legacy frontend/test-framework documentation", match.group(0)))

    return hits


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    hits = scan(root)
    if hits:
        print("FAIL — forbidden runtime or unmarked legacy references:")
        for path, line, label, match in hits:
            print(f"  {path}:{line} [{label}] match={match!r}")
        print(f"TOTAL_FAILURES={len(hits)}")
        return 1
    print("PASS — no forbidden runtime or unmarked legacy references.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
