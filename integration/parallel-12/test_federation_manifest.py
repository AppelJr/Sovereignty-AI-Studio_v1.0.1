from __future__ import annotations

import json
from pathlib import Path

from jsonschema import validate

HERE = Path(__file__).resolve().parent


def test_manifest_schema_and_twelve_unique_members():
    manifest = json.loads((HERE / "federation-manifest.json").read_text(encoding="utf-8"))
    schema = json.loads((HERE / "federation-manifest.schema.json").read_text(encoding="utf-8"))
    validate(instance=manifest, schema=schema)
    assert len(manifest["members"]) == 12
    assert len({item["id"] for item in manifest["members"]}) == 12
    assert len({item["repository"] for item in manifest["members"]}) == 12


def test_baseline_refs_are_full_commit_shas():
    manifest = json.loads((HERE / "federation-manifest.json").read_text(encoding="utf-8"))
    for item in manifest["members"]:
        assert len(item["baseline_sha"]) == 40
        assert all(c in "0123456789abcdef" for c in item["baseline_sha"])


def test_crypto_profile_schema_and_no_downgrade():
    profile = json.loads((HERE / "crypto-profile.json").read_text(encoding="utf-8"))
    schema = json.loads((HERE / "crypto-profile.schema.json").read_text(encoding="utf-8"))
    validate(instance=profile, schema=schema)
    assert profile["standards"]["primary_signature"]["algorithm"] == "ML-DSA-87"
    assert profile["standards"]["key_encapsulation"]["algorithm"] == "ML-KEM-768"
    assert profile["standards"]["evidence_hash"]["identifier"] == "BLAKE3-512"
    assert profile["provider_policy"]["silent_downgrade"] is False
    assert profile["provider_policy"]["ed25519_substitution_for_ml_dsa"] is False
    assert "owner authorization" in profile["symmetric_primitives"]["hmac"]["forbidden_roles"]


def test_third_party_source_read_only_and_missing_integration_branch_recorded():
    manifest = json.loads((HERE / "federation-manifest.json").read_text(encoding="utf-8"))
    items = {item["id"]: item for item in manifest["members"]}
    assert items["mldsa-native"]["source"] == "pq-code-package/mldsa-native"
    assert items["mldsa-native"]["upstream_write_policy"].startswith("READ_ONLY")
    assert items["neuralscene-ios"]["integration_branch_present"] is False
    assert items["neuralscene-ios"]["baseline_ref"] == "main"


def test_manifest_does_not_authorize_merge_deployment_or_seal():
    manifest = json.loads((HERE / "federation-manifest.json").read_text(encoding="utf-8"))
    gov = manifest["governance"]
    assert gov["main_or_default_branches_modified"] is False
    assert gov["upstream_writes"] is False
    assert gov["merge_state"] == "NOT_AUTHORIZED"
    assert gov["deployment_state"] == "NOT_AUTHORIZED"
    assert gov["seal_state"] == "NOT_READY"


def test_default_branch_protection_field_and_supporting_sha256_object_format():
    manifest = json.loads((HERE / "federation-manifest.json").read_text(encoding="utf-8"))
    assert all(isinstance(item["default_branch_protected"], bool) for item in manifest["members"])
    ulpa = next(item for item in manifest["supporting_repositories"] if item["id"] == "ulpa")
    assert ulpa["object_format"] == "sha256"
    assert len(ulpa["baseline_sha"]) == 64
