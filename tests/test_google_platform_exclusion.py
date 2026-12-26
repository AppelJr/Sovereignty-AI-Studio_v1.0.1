"""Regression guards for the prohibited Google YouTube platform path."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_youtube_connector_module_is_absent() -> None:
    assert not (ROOT / "platform_connectors" / "youtube.py").exists()


def test_compose_does_not_inject_youtube_credentials() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "YOUTUBE_API_KEY" not in compose
    assert "YOUTUBE_STREAM_ID" not in compose


def test_platform_agent_does_not_register_youtube() -> None:
    manager = (ROOT / "agents" / "platform_agent" / "platform_manager.py").read_text(encoding="utf-8")
    assert "YouTubeConnector" not in manager
    assert 'connectors["youtube"]' not in manager


def test_example_environment_does_not_advertise_youtube_key() -> None:
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "YOUTUBE_API_KEY" not in example
    assert "YOUTUBE_STREAM_ID" not in example


def test_google_remains_denied_by_provider_policy() -> None:
    policy = json.loads(
        (ROOT / "config" / "provider-policy.v1.1.json").read_text(encoding="utf-8")
    )
    assert policy["unknown_provider"] == "DENY"
    assert "google" in policy["default_block"]
    assert "google" in policy["blocked_providers"]
