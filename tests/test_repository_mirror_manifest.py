import json
from scripts.validate_repository_mirror_manifest import MANIFEST, validate

def test_manifest_has_seventy_unique_repositories():
    records = json.loads(MANIFEST.read_text())["repositories"]
    assert len(records) == 70
    assert len({r["name"] for r in records}) == 70

def test_manifest_source_distribution_is_twenty_plus_fifty():
    owners = [r["source_owner"] for r in json.loads(MANIFEST.read_text())["repositories"]]
    assert owners.count("AppelJr") == 20
    assert owners.count("Sovereignty-0ne") == 50

def test_all_targets_are_explicitly_unmirrored():
    for r in json.loads(MANIFEST.read_text())["repositories"]:
        assert r["target_observed"] is False
        assert r["mirror_status"] == "NOT_MIRRORED_TARGET_ABSENT"
        assert r["refs_verified"] is False
        assert r["history_verified"] is False
        assert r["tags_verified"] is False

def test_sync_and_auto_merge_are_disabled():
    policy = json.loads(MANIFEST.read_text())["policy"]
    assert policy["bidirectional_sync_enabled"] is False
    assert policy["auto_merge_enabled"] is False
    assert policy["enable_sync_only_after_all_70_mirrors_verified"] is True

def test_manifest_validator_accepts_snapshot():
    assert validate(json.loads(MANIFEST.read_text())) == []
