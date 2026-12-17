from __future__ import annotations

import json
import os

import pytest

from app.services.loss_prevention import (
    LossPreventionLedger,
    LossPreventionLedgerError,
    question_reference,
)


def refs():
    return {
        "invocation_ref": "a" * 32,
        "question_ref": question_reference("task-123", b"owner-gate-verification-key"),
        "provider": "openai",
        "model": "gpt-exact-model-id",
    }


def test_provider_response_and_release_are_accounted(tmp_path):
    ledger = LossPreventionLedger(tmp_path / "ulpa.jsonl")
    values = refs()
    ledger.record_attempt(**values)
    ledger.record_response(
        **values, input_tokens=120, output_tokens=40, total_tokens=160,
        latency_ms=18.5,
    )
    ledger.record_outcome(
        **values, outcome="RELEASE_AUTHORIZED", input_tokens=120,
        output_tokens=40, total_tokens=160,
    )

    metrics = ledger.metrics()
    assert metrics["ledger"]["integrity"] == "PASS"
    assert metrics["invocations"] == 1
    assert metrics["provider_responses"] == 1
    assert metrics["generated_output_tokens"] == 40
    assert metrics["released_output_tokens"] == 40
    assert metrics["discarded_output_tokens"] == 0
    assert metrics["discarded_output_ratio"] == 0.0
    assert metrics["savings_claim"] == "NOT_COMPUTED"


def test_withheld_output_is_measured_as_discarded(tmp_path):
    ledger = LossPreventionLedger(tmp_path / "ulpa.jsonl")
    values = refs()
    ledger.record_response(
        **values, input_tokens=200, output_tokens=75, total_tokens=275,
    )
    ledger.record_outcome(
        **values, outcome="WITHHELD", input_tokens=200,
        output_tokens=75, total_tokens=275, reason_code="JUDGE_NON_PASS",
    )
    metrics = ledger.metrics()
    assert metrics["generated_output_tokens"] == 75
    assert metrics["discarded_output_tokens"] == 75
    assert metrics["released_output_tokens"] == 0
    assert metrics["discarded_output_ratio"] == 1.0


def test_missing_provider_usage_remains_unknown_not_zero(tmp_path):
    ledger = LossPreventionLedger(tmp_path / "ulpa.jsonl")
    values = refs()
    ledger.record_response(
        **values, input_tokens=None, output_tokens=None, total_tokens=None,
    )
    metrics = ledger.metrics()
    assert metrics["generated_output_tokens"] == 0
    assert metrics["usage_unknown_invocations"] == 1
    assert metrics["discarded_output_ratio"] is None


def test_failure_usage_is_unknown_not_zero(tmp_path):
    ledger = LossPreventionLedger(tmp_path / "ulpa.jsonl")
    ledger.record_failure(**refs(), reason_code="HTTP_503")
    metrics = ledger.metrics()
    assert metrics["provider_failures"] == 1
    assert metrics["usage_unknown_invocations"] == 1


def test_content_bearing_fields_are_rejected(tmp_path):
    ledger = LossPreventionLedger(tmp_path / "ulpa.jsonl")
    event = {
        **ledger._event(
            event_type="PROVIDER_ATTEMPT", **refs(), status="ATTEMPT"
        ),
        "prompt": "must never be retained",
    }
    with pytest.raises(ValueError, match="content-bearing"):
        ledger.append(event)


def test_question_reference_is_keyed_and_does_not_equal_task_id():
    first = question_reference("task-123", b"key-one")
    second = question_reference("task-123", b"key-two")
    assert len(first) == 64
    assert first != second
    assert "task-123" not in first


def test_chain_detects_modified_record(tmp_path):
    path = tmp_path / "ulpa.jsonl"
    ledger = LossPreventionLedger(path)
    ledger.record_response(
        **refs(), input_tokens=2, output_tokens=3, total_tokens=5,
    )
    document = json.loads(path.read_text().splitlines()[0])
    document["output_tokens"] = 999
    path.write_text(json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n")
    with pytest.raises(LossPreventionLedgerError):
        ledger.metrics()


def test_symlink_ledger_path_is_rejected(tmp_path):
    target = tmp_path / "target.jsonl"
    target.write_text("")
    link = tmp_path / "linked.jsonl"
    link.symlink_to(target)
    ledger = LossPreventionLedger(link)
    with pytest.raises(LossPreventionLedgerError, match="symlink"):
        ledger.verify_chain()


def test_ledger_file_is_owner_read_write_only(tmp_path):
    path = tmp_path / "ulpa.jsonl"
    ledger = LossPreventionLedger(path)
    ledger.record_attempt(**refs())
    assert os.stat(path).st_mode & 0o777 == 0o600
