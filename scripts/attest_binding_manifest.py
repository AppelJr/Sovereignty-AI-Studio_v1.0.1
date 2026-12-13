#!/usr/bin/env python3
"""Append a signed SCAR binding event for the cross-repository manifest.

No key is generated or loaded from a file by this script. A trusted local
root-of-trust provider is injected through SOVEREIGN_ROOT_PROVIDER.
"""
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path
from typing import Any

from blake3 import blake3

from sovereign.scar.durable import DurableSCARLedger
from sovereign.scar.ledger import EventClass, SCARActor

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "integration" / "parallel-12" / "binding-manifest.json"


def load_root_provider() -> Any:
    spec = os.environ.get("SOVEREIGN_ROOT_PROVIDER", "")
    if not spec or ":" not in spec:
        raise RuntimeError("SOVEREIGN_ROOT_PROVIDER=module:factory is required")
    module_name, factory_name = spec.split(":", 1)
    module = importlib.import_module(module_name)
    factory = getattr(module, factory_name)
    provider = factory()
    if not callable(getattr(provider, "sign", None)) or not callable(getattr(provider, "verify", None)):
        raise RuntimeError("root provider must expose sign(bytes) and verify(bytes, signature)")
    return provider


def attest_binding_manifest(
    manifest_path: Path,
    *,
    owner_identity: str,
    root_provider: Any,
    ledger_path: Path,
) -> tuple[str, int]:
    if manifest_path.is_symlink():
        raise ValueError("binding manifest must not be a symlink")
    path = manifest_path.resolve(strict=True)
    if not path.is_file():
        raise ValueError("binding manifest must be a regular non-symlink file")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("manifest_version") != "1.0.0":
        raise ValueError("unsupported binding manifest version")
    canonical = json.dumps(
        manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    digest = blake3(canonical).hexdigest(length=64)
    repositories = [
        {
            "repository": item["repository"],
            "head_repository": item.get("head_repository"),
            "branch": item["branch"],
            "commit": item["commit"],
            "pull_request": item.get("pull_request"),
            "pull_request_state": item.get("pull_request_state"),
        }
        for item in manifest.get("repositories", [])
    ]
    edges = manifest.get("dependency_edges", [])
    ledger = DurableSCARLedger(
        "studio-binding-manifest",
        owner_identity,
        root_provider,
        ledger_path,
    )
    event = ledger.append_event(
        "REPOSITORY_BINDING_MANIFEST",
        actor=SCARActor.SYSTEM,
        event_class=EventClass.SECURITY,
        capability_id="repository.binding",
        metadata={
            "manifest_version": manifest["manifest_version"],
            "manifest_digest_algorithm": "BLAKE3-512",
            "manifest_digest": digest,
            "owner": owner_identity,
            "repositories": repositories,
            "dependency_edges": edges,
            "merge_state": manifest.get("governance", {}).get("merge_state"),
            "deployment_state": manifest.get("governance", {}).get("deployment_state"),
        },
    )
    if not ledger.verify_chain():
        raise RuntimeError("independent SCAR chain verification failed after append")
    return digest, event.sequence


def main() -> int:
    owner_identity = os.environ.get("SOVEREIGN_OWNER_ID", "")
    if not owner_identity:
        print("BLOCKED: SOVEREIGN_OWNER_ID is required", file=sys.stderr)
        return 2
    try:
        provider = load_root_provider()
        ledger_path = Path(os.environ.get(
            "SOVEREIGN_BINDING_SCAR_PATH",
            str(Path.home() / ".sovereignty-ai-studio" / "binding-scar-v2-blake3.jsonl"),
        )).expanduser()
        digest, sequence = attest_binding_manifest(
            DEFAULT_MANIFEST,
            owner_identity=owner_identity,
            root_provider=provider,
            ledger_path=ledger_path,
        )
    except Exception as exc:
        print(f"BLOCKED: binding manifest SCAR attestation failed: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(f"PASS: binding manifest SCAR event appended; sequence={sequence}; blake3-512={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
