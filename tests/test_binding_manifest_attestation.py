from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

from blake3 import blake3

from scripts.attest_binding_manifest import attest_binding_manifest


class HmacRoot:
    """Test-only root; never use this for production SCAR."""
    def __init__(self, key: bytes = b"test-only-binding-root") -> None:
        self.key = key

    def sign(self, payload: bytes) -> bytes:
        return hmac.new(self.key, payload, hashlib.sha512).digest()

    def verify(self, payload: bytes, signature: bytes) -> bool:
        return hmac.compare_digest(self.sign(payload), signature)


def test_binding_manifest_appends_separate_signed_blake3_scar_event(tmp_path: Path):
    manifest = {
        "manifest_version": "1.0.0",
        "owner": "Appel420",
        "repositories": [
            {
                "repository": "Sovereignty-0ne/Genesis",
                "branch": "integration/genesis-envelope-v2-20261209",
                "commit": "a" * 40,
                "pull_request": 13,
                "pull_request_state": "OPEN_DRAFT",
            }
        ],
        "dependency_edges": [{"from": "Genesis", "to": "GateOne"}],
        "governance": {
            "merge_state": "NOT_AUTHORIZED",
            "deployment_state": "NOT_DEPLOYED",
        },
    }
    manifest_path = tmp_path / "binding-manifest.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    canonical = json.dumps(
        manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    expected_digest = blake3(canonical).hexdigest(length=64)

    digest, sequence = attest_binding_manifest(
        manifest_path,
        owner_identity="owner:device",
        root_provider=HmacRoot(),
        ledger_path=tmp_path / "scar" / "binding.jsonl",
    )

    assert digest == expected_digest
    assert sequence == 0
    rows = [json.loads(line) for line in (tmp_path / "scar" / "binding.jsonl").read_text().splitlines()]
    assert len(rows) == 1
    assert rows[0]["document"]["metadata"]["manifest_digest"] == expected_digest
    assert rows[0]["document"]["metadata"]["manifest_digest_algorithm"] == "BLAKE3-512"
    assert rows[0]["record_version"] == 2
    assert rows[0]["hash_algorithm"] == "BLAKE3-512"
