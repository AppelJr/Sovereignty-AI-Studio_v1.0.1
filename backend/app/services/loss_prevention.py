"""Production invocation accounting for provider-reported usage.

This ledger stores metadata and numeric usage only. It never stores prompts,
completions, credentials, user identifiers, or raw provider responses.
Its SHA-256 chain detects edits; signed SCAR remains the separate authority
and attribution record.
"""
from __future__ import annotations

import fcntl
import hashlib
import hmac
import json
import math
import os
import re
import stat
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

_GENESIS = "0" * 64
_TOKEN_FIELDS = ("input_tokens", "output_tokens", "total_tokens", "discarded_tokens")
_EVENT_TYPES = {
    "PROVIDER_ATTEMPT", "PROVIDER_RESPONSE", "PROVIDER_FAILURE", "PROVIDER_OUTCOME",
}
_USAGE_STATES = {"UNKNOWN", "PARTIAL", "PROVIDER_REPORTED"}
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_REASON = re.compile(r"^[A-Z0-9_]{1,64}$")


class LossPreventionLedgerError(RuntimeError):
    """Raised when the append-only invocation ledger cannot be trusted."""


def _canonical(value: Mapping[str, Any]) -> bytes:
    return json.dumps(
        dict(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _digest(value: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _optional_count(value: Any) -> int | None:
    if type(value) is int and value >= 0:
        return value
    return None


def question_reference(task_id: str, key: bytes) -> str:
    """Return a keyed, opaque correlation reference; never persist task_id."""
    if not isinstance(task_id, str) or not task_id or not isinstance(key, bytes) or not key:
        raise ValueError("task_id and a non-empty authorization key are required")
    return hmac.new(key, task_id.encode("utf-8"), hashlib.sha256).hexdigest()


class LossPreventionLedger:
    """Fsynced, process-locked, hash-chained provider invocation ledger."""

    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        configured = os.environ.get("ULPA_LEDGER_PATH")
        selected = path or configured or "/app/logs/ulpa-invocations.jsonl"
        self.path = Path(selected).expanduser().absolute()
        self.lock_path = self.path.with_name(self.path.name + ".lock")

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        flags = os.O_CREAT | os.O_RDWR
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(self.lock_path, flags, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise LossPreventionLedgerError("loss-prevention lock is not a regular file")
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    @staticmethod
    def _validate(event: Mapping[str, Any]) -> dict[str, Any]:
        allowed = {
            "schema_version", "event_id", "observed_at", "event_type",
            "invocation_ref", "question_ref", "provider", "model", "status",
            "usage_status", "input_tokens", "output_tokens", "total_tokens",
            "discarded_tokens", "latency_ms", "reason_code",
        }
        unknown = set(event) - allowed
        if unknown:
            raise ValueError(f"unknown or content-bearing fields forbidden: {sorted(unknown)}")
        required = {
            "schema_version", "event_id", "observed_at", "event_type",
            "invocation_ref", "question_ref", "provider", "model", "status",
            "usage_status",
        }
        missing = required - set(event)
        if missing:
            raise ValueError(f"missing fields: {sorted(missing)}")
        if event["schema_version"] != "ulpa.invocation.v1":
            raise ValueError("unsupported schema_version")
        if event["event_type"] not in _EVENT_TYPES:
            raise ValueError("unsupported event_type")
        if event["usage_status"] not in _USAGE_STATES:
            raise ValueError("unsupported usage_status")
        for name in ("event_id", "invocation_ref", "provider", "model", "status"):
            value = event[name]
            if not isinstance(value, str) or not value.strip() or len(value) > 160:
                raise ValueError(f"{name} must be a non-empty bounded string")
        if not isinstance(event["question_ref"], str) or not _HEX64.fullmatch(event["question_ref"]):
            raise ValueError("question_ref must be a keyed 64-character hexadecimal reference")
        stamp = event["observed_at"]
        if not isinstance(stamp, str):
            raise ValueError("observed_at must be an ISO-8601 timestamp")
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("observed_at must include a timezone")
        for name in _TOKEN_FIELDS:
            value = event.get(name)
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f"{name} must be a non-negative integer or null")
        latency = event.get("latency_ms")
        if latency is not None and (
            isinstance(latency, bool) or not isinstance(latency, (int, float))
            or not math.isfinite(latency) or latency < 0
        ):
            raise ValueError("latency_ms must be finite and non-negative or null")
        reason = event.get("reason_code")
        if reason is not None and (
            not isinstance(reason, str) or not _REASON.fullmatch(reason)
        ):
            raise ValueError("reason_code must be a bounded uppercase code")
        return dict(event)

    def _read_unlocked(self) -> tuple[list[dict[str, Any]], str]:
        if self.path.is_symlink():
            raise LossPreventionLedgerError("loss-prevention ledger symlink refused")
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return [], _GENESIS
        except OSError as exc:
            raise LossPreventionLedgerError("loss-prevention ledger cannot be read") from exc
        if raw and not raw.endswith(b"\n"):
            raise LossPreventionLedgerError("loss-prevention ledger has an incomplete trailing record")
        previous = _GENESIS
        entries: list[dict[str, Any]] = []
        for number, line in enumerate(raw.splitlines(), 1):
            try:
                entry = json.loads(line.decode("utf-8"))
                if not isinstance(entry, dict) or _canonical(entry) != line:
                    raise ValueError("non-canonical record")
                if entry.get("prev_hash") != previous:
                    raise ValueError("previous hash mismatch")
                entry_hash = entry.get("entry_hash")
                body = {key: value for key, value in entry.items() if key != "entry_hash"}
                if not isinstance(entry_hash, str) or entry_hash != _digest(body):
                    raise ValueError("entry hash mismatch")
                event = {key: value for key, value in body.items() if key != "prev_hash"}
                self._validate(event)
            except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
                raise LossPreventionLedgerError(
                    f"loss-prevention record {number} failed verification: {type(exc).__name__}"
                ) from exc
            entries.append(entry)
            previous = entry_hash
        return entries, previous

    def verify_chain(self) -> dict[str, Any]:
        with self._locked():
            entries, head = self._read_unlocked()
        return {"valid": True, "entries": len(entries), "head_hash": head}

    def append(self, event: Mapping[str, Any]) -> dict[str, Any]:
        clean = self._validate(event)
        body = dict(clean)
        with self._locked():
            entries, previous = self._read_unlocked()
            body["prev_hash"] = previous
            entry = {**body, "entry_hash": _digest(body)}
            encoded = _canonical(entry) + b"\n"
            flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            fd = os.open(self.path, flags, 0o600)
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise LossPreventionLedgerError("loss-prevention path is not a regular file")
                os.fchmod(fd, 0o600)
                view = memoryview(encoded)
                while view:
                    written = os.write(fd, view)
                    if written <= 0:
                        raise OSError("ledger append made no forward progress")
                    view = view[written:]
                os.fsync(fd)
            except Exception as exc:
                if isinstance(exc, LossPreventionLedgerError):
                    raise
                raise LossPreventionLedgerError("loss-prevention append was not durable") from exc
            finally:
                os.close(fd)
        return entry

    @staticmethod
    def _event(
        *, event_type: str, invocation_ref: str, question_ref: str,
        provider: str, model: str, status: str, usage_status: str = "UNKNOWN",
        input_tokens: int | None = None, output_tokens: int | None = None,
        total_tokens: int | None = None, discarded_tokens: int | None = None,
        latency_ms: float | None = None, reason_code: str | None = None,
    ) -> dict[str, Any]:
        return {
            "schema_version": "ulpa.invocation.v1",
            "event_id": uuid.uuid4().hex,
            "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "event_type": event_type,
            "invocation_ref": invocation_ref,
            "question_ref": question_ref,
            "provider": provider,
            "model": model,
            "status": status,
            "usage_status": usage_status,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "discarded_tokens": discarded_tokens,
            "latency_ms": latency_ms,
            "reason_code": reason_code,
        }

    def record_attempt(self, *, invocation_ref: str, question_ref: str,
                       provider: str, model: str) -> dict[str, Any]:
        return self.append(self._event(
            event_type="PROVIDER_ATTEMPT", invocation_ref=invocation_ref,
            question_ref=question_ref, provider=provider, model=model,
            status="ATTEMPT",
        ))

    def record_response(self, *, invocation_ref: str, question_ref: str,
                        provider: str, model: str, input_tokens: Any,
                        output_tokens: Any, total_tokens: Any,
                        latency_ms: Any = None) -> dict[str, Any]:
        input_count = _optional_count(input_tokens)
        output_count = _optional_count(output_tokens)
        total_count = _optional_count(total_tokens)
        if total_count is None and input_count is not None and output_count is not None:
            total_count = input_count + output_count
        usage_status = (
            "PROVIDER_REPORTED" if input_count is not None and output_count is not None
            else "PARTIAL" if input_count is not None or output_count is not None
            else "UNKNOWN"
        )
        latency = latency_ms if (
            isinstance(latency_ms, (int, float)) and not isinstance(latency_ms, bool)
            and math.isfinite(latency_ms) and latency_ms >= 0
        ) else None
        return self.append(self._event(
            event_type="PROVIDER_RESPONSE", invocation_ref=invocation_ref,
            question_ref=question_ref, provider=provider, model=model,
            status="RESPONSE_RECEIVED", usage_status=usage_status,
            input_tokens=input_count, output_tokens=output_count,
            total_tokens=total_count, latency_ms=latency,
        ))

    def record_failure(self, *, invocation_ref: str, question_ref: str,
                       provider: str, model: str, reason_code: str,
                       latency_ms: Any = None) -> dict[str, Any]:
        latency = latency_ms if (
            isinstance(latency_ms, (int, float)) and not isinstance(latency_ms, bool)
            and math.isfinite(latency_ms) and latency_ms >= 0
        ) else None
        return self.append(self._event(
            event_type="PROVIDER_FAILURE", invocation_ref=invocation_ref,
            question_ref=question_ref, provider=provider, model=model,
            status="FAILED", reason_code=reason_code, latency_ms=latency,
        ))

    def record_outcome(self, *, invocation_ref: str, question_ref: str,
                       provider: str, model: str, outcome: str,
                       input_tokens: int | None, output_tokens: int | None,
                       total_tokens: int | None, reason_code: str | None = None) -> dict[str, Any]:
        if outcome not in {"WITHHELD", "RELEASE_AUTHORIZED"}:
            raise ValueError("outcome must be WITHHELD or RELEASE_AUTHORIZED")
        discarded = output_tokens if outcome == "WITHHELD" else (
            0 if output_tokens is not None else None
        )
        return self.append(self._event(
            event_type="PROVIDER_OUTCOME", invocation_ref=invocation_ref,
            question_ref=question_ref, provider=provider, model=model,
            status=outcome, usage_status=(
                "PROVIDER_REPORTED" if input_tokens is not None and output_tokens is not None
                else "PARTIAL" if input_tokens is not None or output_tokens is not None
                else "UNKNOWN"
            ), input_tokens=input_tokens, output_tokens=output_tokens,
            total_tokens=total_tokens, discarded_tokens=discarded,
            reason_code=reason_code,
        ))

    def recent_events(self, limit: int = 50) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        with self._locked():
            entries, _ = self._read_unlocked()
        return entries[-limit:]

    def metrics(self) -> dict[str, Any]:
        with self._locked():
            entries, head = self._read_unlocked()
        by_invocation: dict[str, dict[str, Any]] = {}
        for entry in entries:
            ref = entry["invocation_ref"]
            state = by_invocation.setdefault(ref, {"response": None, "failure": False, "outcome": None})
            if entry["event_type"] == "PROVIDER_RESPONSE":
                state["response"] = entry
            elif entry["event_type"] == "PROVIDER_FAILURE":
                state["failure"] = True
            elif entry["event_type"] == "PROVIDER_OUTCOME":
                state["outcome"] = entry
        responses = [s["response"] for s in by_invocation.values() if s["response"] is not None]
        failures = sum(1 for s in by_invocation.values() if s["failure"])
        outcomes = [s["outcome"] for s in by_invocation.values() if s["outcome"] is not None]
        generated = sum(e["output_tokens"] for e in responses if type(e.get("output_tokens")) is int)
        released = sum(
            e["output_tokens"] for e in outcomes
            if e["status"] == "RELEASE_AUTHORIZED" and type(e.get("output_tokens")) is int
        )
        discarded = sum(
            e["discarded_tokens"] for e in outcomes
            if e["status"] == "WITHHELD" and type(e.get("discarded_tokens")) is int
        )
        known = released + discarded
        return {
            "ledger": {"integrity": "PASS", "entries": len(entries), "head_hash": head},
            "invocations": len(by_invocation),
            "provider_responses": len(responses),
            "provider_failures": failures,
            "generated_output_tokens": generated,
            "released_output_tokens": released,
            "discarded_output_tokens": discarded,
            "discarded_output_ratio": round(discarded / known, 6) if known else None,
            "usage_unknown_invocations": sum(
                1 for s in by_invocation.values()
                if s["failure"] or (
                    s["response"] is not None
                    and s["response"].get("usage_status") != "PROVIDER_REPORTED"
                )
            ),
            "unresolved_outcomes": sum(
                1 for s in by_invocation.values()
                if s["response"] is not None and s["outcome"] is None
            ),
            "savings_claim": "NOT_COMPUTED",
        }


loss_prevention_ledger = LossPreventionLedger()
