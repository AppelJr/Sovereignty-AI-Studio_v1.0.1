#!/usr/bin/env python3
"""Validate the 70-repository mirror manifest; performs no GitHub operations."""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[1] / "governance" / "repository-mirror-manifest.json"

def validate(document: dict) -> list[str]:
    errors = []
    if document.get("schema") != "sovereignty.repository-mirror-manifest.v1":
        errors.append("schema mismatch")
    baseline = document.get("baseline", {})
    if baseline.get("expected_unique_repositories") != 70:
        errors.append("expected repository count must be 70")
    if baseline.get("exact_name_overlap_count") != 0:
        errors.append("exact-name overlap count mismatch")
    records = document.get("repositories")
    if not isinstance(records, list) or len(records) != 70:
        errors.append("manifest must contain exactly 70 repositories")
        return errors
    names = [r.get("name") for r in records if isinstance(r, dict)]
    if len(names) != 70 or len(set(names)) != 70:
        errors.append("repository names must be unique")
    owners = Counter(r.get("source_owner") for r in records if isinstance(r, dict))
    if owners != Counter({"AppelJr": 20, "Sovereignty-0ne": 50}):
        errors.append("source distribution must be 20 + 50")
    for r in records:
        if not isinstance(r, dict):
            errors.append("invalid repository record")
            continue
        name, source, target = r.get("name"), r.get("source_owner"), r.get("target_owner")
        expected = "Sovereignty-0ne" if source == "AppelJr" else "AppelJr" if source == "Sovereignty-0ne" else None
        if target != expected:
            errors.append(f"invalid counterpart owner: {name}")
        if r.get("source_repository") != f"{source}/{name}":
            errors.append(f"source path mismatch: {name}")
        if r.get("target_repository") != f"{target}/{name}":
            errors.append(f"target path mismatch: {name}")
        if r.get("target_observed") is not False or r.get("mirror_status") != "NOT_MIRRORED_TARGET_ABSENT":
            errors.append(f"target state is not accurately marked absent: {name}")
        for field in ("refs_verified", "history_verified", "tags_verified", "bidirectional_sync_enabled"):
            if r.get(field) is not False:
                errors.append(f"{field} must remain false: {name}")
    if any(r.get("name") == "demo-repository" for r in records if isinstance(r, dict)):
        errors.append("demo repository must not be part of the 70")
    policy = document.get("policy", {})
    if policy.get("force_push") is not False or policy.get("auto_merge_enabled") is not False:
        errors.append("force push and auto-merge must remain disabled")
    if policy.get("bidirectional_sync_enabled") is not False:
        errors.append("bidirectional sync must remain disabled")
    if policy.get("enable_sync_only_after_all_70_mirrors_verified") is not True:
        errors.append("sync must require all 70 mirrors verified")
    execution = document.get("execution", {})
    if execution.get("repository_creation") != "NOT_PERFORMED" or execution.get("git_mirror") != "NOT_PERFORMED":
        errors.append("do not claim unperformed mirror operations")
    return errors

def main() -> int:
    document = json.loads(MANIFEST.read_text(encoding="utf-8"))
    errors = validate(document)
    print(json.dumps({"manifest_validation":"FAIL" if errors else "PASS","repository_count":len(document.get("repositories", [])),"mirror_execution":document.get("execution", {}).get("git_mirror"),"sync_enabled":document.get("policy", {}).get("bidirectional_sync_enabled"),"errors":errors}, indent=2))
    return 1 if errors else 0

if __name__ == "__main__":
    raise SystemExit(main())
