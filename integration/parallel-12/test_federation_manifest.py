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
    for item in manifest["members"]:
        assert item["repository_url"] == f"https://github.com/{item['repository']}"
        assert item["baseline_commit_url"] == f"https://github.com/{item['repository']}/commit/{item['baseline_sha']}"
        assert item["open_pr_urls"] == [
            f"https://github.com/{item['repository']}/pull/{number}"
            for number in item["open_prs"]
        ]
        for evidence in item["ci_evidence"]:
            if "run_id" in evidence:
                assert evidence["url"] == (
                    f"https://github.com/{item['repository']}/actions/runs/{evidence['run_id']}"
                )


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
    assert profile["ulpa_accounting"]["profile_id"] == "ULPA-BLAKE3-256-V1"
    assert profile["ulpa_accounting"]["output_bits"] == 256
    assert profile["ulpa_accounting"]["separate_from_scar"] is True
    assert profile["ulpa_accounting"]["legacy_policy"].startswith("READ_VERIFY_ONLY")


def test_third_party_source_read_only_and_neuralscene_integration_branch_recorded():
    manifest = json.loads((HERE / "federation-manifest.json").read_text(encoding="utf-8"))
    items = {item["id"]: item for item in manifest["members"]}
    assert items["mldsa-native"]["source"] == "pq-code-package/mldsa-native"
    assert items["mldsa-native"]["upstream_write_policy"].startswith("READ_ONLY")
    assert items["neuralscene-ios"]["integration_branch_present"] is True
    assert items["neuralscene-ios"]["baseline_ref"] == "integration/parallel-12"


def test_manifest_records_owner_merge_without_authorizing_deployment_or_seal():
    manifest = json.loads((HERE / "federation-manifest.json").read_text(encoding="utf-8"))
    gov = manifest["governance"]
    assert gov["main_or_default_branches_modified"] is True
    assert gov["upstream_writes"] is False
    assert gov["merge_state"] == "OWNER_ACTION_RECORDED_GENESIS_PR_10_MERGED"
    assert gov["deployment_state"] == "NOT_AUTHORIZED"
    assert gov["seal_state"] == "NOT_READY"
    assert len(gov["merge_events"]) == 1
    assert gov["merge_events"][0]["repository"] == "AppelJr/Genesis"
    assert gov["merge_events"][0]["pull_request"] == 10
    assert gov["merge_events"][0]["assistant_merge_action"] is False


def test_default_branch_protection_field_and_supporting_sha256_object_format():
    manifest = json.loads((HERE / "federation-manifest.json").read_text(encoding="utf-8"))
    assert all(isinstance(item["default_branch_protected"], bool) for item in manifest["members"])
    ulpa = next(item for item in manifest["supporting_repositories"] if item["id"] == "ulpa")
    assert ulpa["object_format"] == "sha256"
    assert len(ulpa["baseline_sha"]) == 64
    assert ulpa["ledger_hash_profile"] == "ULPA-BLAKE3-256-V1"
    assert ulpa["legacy_ledger_policy"].startswith("SHA-256 records READ_VERIFY_ONLY")
    assert ulpa["ci_status"] == "PASS"
    assert ulpa["baseline_sha"] == ulpa["ci_evidence"][0]["head_sha"]
    assert all(item["conclusion"] == "success" for item in ulpa["ci_evidence"])
    assert {item["head_sha"] for item in ulpa["ci_evidence"]} == {ulpa["baseline_sha"]}

def test_canonical_repository_names_and_current_pr_inventory():
    manifest = json.loads((HERE / "federation-manifest.json").read_text(encoding="utf-8"))
    items = {item["id"]: item for item in manifest["members"]}
    assert items["model-router"]["repository"] == "AppelJr/Grok-4.8-ChatGPT-6.3-Claude-5.6-Skeleton"
    assert items["iso-unc-ai"]["repository"] == "AppelJr/ISO-UNC-AI"
    assert items["git-sovereign"]["repository"] == "AppelJr/GitSovereign"
    assert items["devassist420"]["repository"] == "AppelJr/DevAssist420"
    assert items["gateone"]["open_prs"] == [32, 30]
    assert items["devassist420"]["open_prs"] == [33, 32, 31, 30]
    assert items["risk-engine"]["ci_status"] == "UNPROVEN"
    assert items["risk-engine"]["default_branch_ci_status"] == "BLOCKED"
    assert items["devassist420"]["ci_status"] == "FAIL"
    assert items["devassist420"]["integration_status"] == "BLOCKED_MAIN_RUNTIME_FAIL_TRACKED_NODE_MODULES_AND_PR31_CONFLICT"
    assert any("8,228 tracked backend/node_modules" in note for note in items["devassist420"]["integration_notes"])
    assert any("60-slot pipeline registry" in note for note in items["devassist420"]["integration_notes"])
    assert items["model-router"]["integration_status"] == "MAIN_CI_PASS_PROVIDER_ROUTER_RUNTIME_UNPROVEN"
    assert items["git-sovereign"]["ci_status"] == "BLOCKED"
    assert items["git-sovereign"]["integration_status"] == "SSDF_WATCHDOG_BLOCKED_42_TASKS_NOT_PASS_PR_RECONCILIATION_REQUIRED"
    assert any(
        item.get("watchdog_result") == "BLOCKED" and item.get("task_not_pass_count") == 42
        for item in items["git-sovereign"]["ci_evidence"]
    )
    assert items["risk-engine"]["integration_status"] == "INTEGRATION_CI_STARTUP_FAILURE_REPEATED_ZERO_JOBS_STARTED"
    assert all(item["jobs_started"] == 0 for item in items["risk-engine"]["ci_evidence"] if "jobs_started" in item)
    assert items["risk-engine"]["baseline_sha"] == items["risk-engine"]["integration_branch_sha"]
    assert all(item["url"].endswith(f"/actions/runs/{item['run_id']}") for item in items["risk-engine"]["ci_evidence"])
    assert items["neuralscene-ios"]["ci_status"] == "PASS"
    assert items["neuralscene-ios"]["core_ci_status"] == "PASS"
    assert items["neuralscene-ios"]["native_ios_build_status"] == "NOT_RUN"
    assert items["studio"]["ci_status"] == "PASS"
    assert items["studio"]["integration_status"] == "BRANCH_CI_PASS_PRODUCTION_RUNTIME_BLOCKED"
    assert all(item["conclusion"] == "success" for item in items["studio"]["ci_evidence"])
    assert {item["head_sha"] for item in items["studio"]["ci_evidence"]} == {
        "c248c001fc118b2ae49042d38842b2b04d9c8d87"
    }

def test_registry_mirrors_manifest_pins_and_clickable_pr_links():
    manifest = json.loads((HERE / "federation-manifest.json").read_text(encoding="utf-8"))
    registry = json.loads((HERE / "registry.json").read_text(encoding="utf-8"))
    registry_items = {item["id"]: item for item in registry["repositories"]}
    for item in manifest["members"]:
        mirrored = registry_items[item["id"]]
        assert mirrored["repo"] == item["repository"]
        assert mirrored["baseline_sha"] == item["baseline_sha"]
        assert mirrored["open_prs"] == item["open_prs"]
        assert mirrored["open_pr_urls"] == item["open_pr_urls"]
        assert mirrored["repository_url"] == item["repository_url"]
        assert mirrored["baseline_commit_url"] == item["baseline_commit_url"]
