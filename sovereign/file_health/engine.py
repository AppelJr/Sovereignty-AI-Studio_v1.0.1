"""Bounded, offline, read-only file health scanner.

Security invariants:
- Explicit scan root; every selected path must resolve beneath that root.
- No symlink traversal and no execution of inspected content.
- Bounded file count, depth, per-file size, aggregate bytes, text parsing and ZIP metadata.
- Hash only through a no-follow file descriptor; compare fstat before/after hashing.
- A scan is evidence about its reported scope, never a claim about the whole device.
- No writes, moves, deletion, network access, shell execution, or automatic repair.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import tomllib
import zipfile
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


class Verdict(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NEEDS_REVIEW = "NEEDS REVIEW"
    BLOCKED = "BLOCKED"
    NOT_TESTED = "NOT TESTED"


class ScanStatus(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class EngineConfig:
    max_files: int = 10_000
    max_depth: int = 32
    max_file_bytes: int = 64 * 1024 * 1024
    max_total_bytes: int = 2 * 1024 * 1024 * 1024
    chunk_bytes: int = 1024 * 1024
    max_text_bytes: int = 2 * 1024 * 1024
    max_zip_entries: int = 20_000
    max_zip_uncompressed_bytes: int = 512 * 1024 * 1024
    max_zip_ratio: float = 200.0
    excluded_names: tuple[str, ...] = (
        ".git", ".venv", "venv", "node_modules", "__pycache__",
        ".pytest_cache", ".mypy_cache", ".ruff_cache",
    )

    def __post_init__(self) -> None:
        positive = (
            self.max_files, self.max_depth, self.max_file_bytes,
            self.max_total_bytes, self.chunk_bytes, self.max_text_bytes,
            self.max_zip_entries, self.max_zip_uncompressed_bytes,
        )
        if any(value <= 0 for value in positive) or self.max_zip_ratio < 1:
            raise ValueError("all resource limits must be positive; ZIP ratio must be >= 1")


@dataclass
class FileRecord:
    path: str
    name: str
    extension: str
    size_bytes: int | None
    sha256: str | None
    verdict: Verdict
    file_type: str
    evidence: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    duplicate_group: str | None = None
    proposed_destination: str = "needs-review"


@dataclass
class ScanReport:
    schema_version: str
    scan_id: str
    root: str
    status: ScanStatus
    started_at: str
    finished_at: str
    files_seen: int
    files_hashed: int
    bytes_hashed: int
    coverage_percent: float
    records: list[FileRecord]
    duplicate_groups: dict[str, list[str]]
    conflicts: list[dict[str, Any]]
    metrics: dict[str, Any]
    blockers: list[str]
    limitations: list[str]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        for item in data["records"]:
            item["verdict"] = item["verdict"].value
        return data


def _utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _file_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".json", ".jsonl", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".md",
                  ".txt", ".py", ".js", ".mjs", ".cjs", ".ts", ".swift", ".rs",
                  ".c", ".h", ".sh", ".html", ".css", ".xml", ".csv"}:
        return "text"
    if suffix == ".zip":
        return "zip-archive"
    if suffix in {".exe", ".dll", ".so", ".dylib", ".bin", ".elf", ".app"}:
        return "executable-or-binary"
    return "binary-or-unknown"


def _safe_relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _zip_findings(path: Path, config: EngineConfig) -> list[str]:
    findings: list[str] = []
    try:
        with zipfile.ZipFile(path, "r") as archive:
            entries = archive.infolist()
            if len(entries) > config.max_zip_entries:
                return [f"ZIP entry count exceeds limit ({len(entries)})"]
            total = 0
            for entry in entries:
                name = entry.filename.replace("\\", "/")
                member = PurePosixPath(name)
                if member.is_absolute() or ".." in member.parts:
                    findings.append(f"unsafe ZIP member path: {name[:160]}")
                total += entry.file_size
                if total > config.max_zip_uncompressed_bytes:
                    findings.append("ZIP uncompressed size exceeds limit")
                    break
                if entry.file_size and entry.compress_size == 0:
                    findings.append(f"suspicious zero-size compressed member: {name[:160]}")
                elif entry.compress_size and entry.file_size / entry.compress_size > config.max_zip_ratio:
                    findings.append(f"ZIP expansion ratio exceeds limit: {name[:160]}")
            bad_member = archive.testzip()
            if bad_member is not None:
                findings.append(f"ZIP CRC failure: {bad_member[:160]}")
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        findings.append(f"invalid ZIP archive: {type(exc).__name__}: {exc}")
    return findings


def _inspect_text(path: Path, size: int, config: EngineConfig) -> list[str]:
    if size > config.max_text_bytes:
        return ["text inspection skipped: file exceeds text inspection limit"]
    findings: list[str] = []
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return ["text-like extension contains non-UTF-8 data"]
    except OSError as exc:
        return [f"text inspection failed: {type(exc).__name__}"]
    suffix = path.suffix.lower()
    try:
        if suffix == ".json":
            json.loads(text)
        elif suffix == ".toml":
            tomllib.loads(text)
        elif suffix == ".jsonl":
            for line_no, line in enumerate(text.splitlines(), 1):
                if line.strip():
                    json.loads(line)
    except (json.JSONDecodeError, tomllib.TOMLDecodeError) as exc:
        findings.append(f"malformed {suffix[1:]}: {exc}")
    return findings


class FileHealthEngine:
    """Read-only scanner. Instantiate with conservative explicit resource bounds."""

    def __init__(self, config: EngineConfig | None = None) -> None:
        self.config = config or EngineConfig()

    def scan(self, root: str | os.PathLike[str],
             selected_paths: Iterable[str | os.PathLike[str]] | None = None) -> ScanReport:
        import uuid
        started = _utc_now()
        scan_id = str(uuid.uuid4())
        root_path = Path(root).expanduser().resolve(strict=True)
        if not root_path.is_dir():
            raise ValueError("scan root must be an existing directory")

        if selected_paths is None:
            candidates: list[Path] = []
            for current, dirs, names in os.walk(root_path, topdown=True, followlinks=False):
                current_path = Path(current)
                depth = len(current_path.relative_to(root_path).parts)
                dirs[:] = sorted(
                    name for name in dirs
                    if name not in self.config.excluded_names
                    and not (current_path / name).is_symlink()
                )
                if depth >= self.config.max_depth:
                    dirs[:] = []
                for name in sorted(names):
                    candidates.append(current_path / name)
                    if len(candidates) > self.config.max_files:
                        break
                if len(candidates) > self.config.max_files:
                    break
        else:
            candidates = []
            for raw in selected_paths:
                supplied = Path(raw)
                candidate = supplied if supplied.is_absolute() else root_path / supplied
                # Resolve parent only; do not resolve through a symlink file.
                try:
                    resolved_parent = candidate.parent.resolve(strict=True)
                    resolved_parent.relative_to(root_path)
                except (OSError, ValueError):
                    candidates.append(candidate)
                    continue
                candidates.append(resolved_parent / candidate.name)

        records: list[FileRecord] = []
        duplicate_buckets: dict[str, list[str]] = defaultdict(list)
        blockers: list[str] = []
        limitations: list[str] = [
            "Only the selected root and accessible descendants are covered.",
            "Content is inspected statically; no file is executed.",
            "Native iOS protected locations are outside this adapter's visibility.",
        ]
        files_seen = files_hashed = bytes_hashed = 0
        partial = False

        for candidate in candidates:
            if files_seen >= self.config.max_files:
                blockers.append("maximum file count reached")
                partial = True
                break
            files_seen += 1
            try:
                relative = _safe_relative(candidate, root_path)
            except ValueError:
                records.append(FileRecord(str(candidate), candidate.name, candidate.suffix.lower(),
                    None, None, Verdict.BLOCKED, "unknown", errors=["path escapes scan root"]))
                blockers.append("one or more selected paths escaped the scan root")
                partial = True
                continue

            try:
                info = candidate.lstat()
            except OSError as exc:
                records.append(FileRecord(relative, candidate.name, candidate.suffix.lower(),
                    None, None, Verdict.BLOCKED, _file_type(candidate),
                    errors=[f"stat failed: {type(exc).__name__}: {exc}"]))
                partial = True
                continue

            if stat.S_ISLNK(info.st_mode):
                records.append(FileRecord(relative, candidate.name, candidate.suffix.lower(),
                    info.st_size, None, Verdict.BLOCKED, "symlink",
                    errors=["symlink is not followed or inspected"]))
                partial = True
                continue
            if not stat.S_ISREG(info.st_mode):
                records.append(FileRecord(relative, candidate.name, candidate.suffix.lower(),
                    info.st_size, None, Verdict.NEEDS_REVIEW, "special-file",
                    errors=["non-regular filesystem object skipped"]))
                partial = True
                continue
            if info.st_size > self.config.max_file_bytes:
                records.append(FileRecord(relative, candidate.name, candidate.suffix.lower(),
                    info.st_size, None, Verdict.BLOCKED, _file_type(candidate),
                    errors=["file exceeds per-file byte limit"]))
                partial = True
                continue
            if bytes_hashed + info.st_size > self.config.max_total_bytes:
                records.append(FileRecord(relative, candidate.name, candidate.suffix.lower(),
                    info.st_size, None, Verdict.BLOCKED, _file_type(candidate),
                    errors=["aggregate scan byte limit reached"]))
                blockers.append("aggregate byte limit reached")
                partial = True
                continue

            digest = hashlib.sha256()
            try:
                flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                fd = os.open(candidate, flags)
                try:
                    before = os.fstat(fd)
                    if not stat.S_ISREG(before.st_mode):
                        raise OSError("opened object is not a regular file")
                    if (before.st_dev, before.st_ino, before.st_size) != (
                        info.st_dev, info.st_ino, info.st_size
                    ):
                        raise OSError("file changed between discovery and open")
                    while True:
                        chunk = os.read(fd, self.config.chunk_bytes)
                        if not chunk:
                            break
                        digest.update(chunk)
                        bytes_hashed += len(chunk)
                    after = os.fstat(fd)
                    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns
                    ):
                        raise OSError("file changed during hashing")
                finally:
                    os.close(fd)
            except OSError as exc:
                records.append(FileRecord(relative, candidate.name, candidate.suffix.lower(),
                    info.st_size, None, Verdict.BLOCKED, _file_type(candidate),
                    errors=[f"hash failed or stale: {type(exc).__name__}: {exc}"]))
                partial = True
                continue

            sha = digest.hexdigest()
            files_hashed += 1
            duplicate_buckets[sha].append(relative)
            kind = _file_type(candidate)
            evidence = [f"SHA-256:{sha}", "file remained stable during hashing"]
            errors: list[str] = []
            if kind == "text":
                errors.extend(_inspect_text(candidate, info.st_size, self.config))
            elif kind == "zip-archive":
                errors.extend(_zip_findings(candidate, self.config))
            elif kind == "executable-or-binary":
                evidence.append("static metadata/hash only; execution prohibited")
            verdict = Verdict.FAIL if any(
                error.startswith(("malformed ", "invalid ZIP", "ZIP CRC failure", "unsafe ZIP",
                                  "ZIP expansion", "suspicious zero-size"))
                for error in errors
            ) else Verdict.NEEDS_REVIEW if errors or kind in {"executable-or-binary", "binary-or-unknown"} else Verdict.PASS
            records.append(FileRecord(relative, candidate.name, candidate.suffix.lower(),
                info.st_size, sha, verdict, kind, evidence, errors))

        duplicate_groups: dict[str, list[str]] = {}
        for digest, paths in duplicate_buckets.items():
            if len(paths) > 1:
                duplicate_groups[digest] = sorted(paths)
                for record in records:
                    if record.sha256 == digest:
                        record.duplicate_group = digest
                        record.proposed_destination = "duplicate-review"

        conflicts = [
            {"kind": "exact_duplicate", "sha256": digest, "paths": paths,
             "winner": None, "reason": "identical bytes; no preferred version inferred"}
            for digest, paths in sorted(duplicate_groups.items())
        ]
        coverage = round((files_hashed / files_seen) * 100, 2) if files_seen else 0.0
        if files_seen == 0:
            blockers.append("no files were successfully discovered in the requested scope")
        if any(record.verdict in {Verdict.FAIL, Verdict.BLOCKED} for record in records):
            integrity = 0
        else:
            integrity = round(100 * files_hashed / files_seen) if files_seen else 0
        conflict_score = max(0, 100 - min(100, len(conflicts) * 5))
        readiness_blockers = bool(blockers) or any(
            record.verdict in {Verdict.FAIL, Verdict.BLOCKED, Verdict.NOT_TESTED}
            for record in records
        )
        # Completion cannot be calculated without a requirements/test manifest.
        completion_score = None
        production_readiness = "BLOCKED" if readiness_blockers else "NOT TESTED"
        score = round(
            integrity * .30 + conflict_score * .20 + 0 * .25 + 75 * .15 + 0 * .10
        )
        if readiness_blockers:
            production_readiness = "FAIL"
        status = ScanStatus.BLOCKED if not records else ScanStatus.PARTIAL if partial else ScanStatus.COMPLETE
        return ScanReport(
            schema_version="1.0.0", scan_id=scan_id, root=str(root_path),
            status=status, started_at=started, finished_at=_utc_now(),
            files_seen=files_seen, files_hashed=files_hashed, bytes_hashed=bytes_hashed,
            coverage_percent=coverage, records=records,
            duplicate_groups=duplicate_groups, conflicts=conflicts,
            metrics={
                "health_score": integrity,
                "completion_score": completion_score,
                "coverage_percent": coverage,
                "production_readiness": production_readiness,
                "overall_score": score,
                "score_weights": {
                    "integrity_security": 0.30, "version_conflicts": 0.20,
                    "test_production_readiness": 0.25, "organization_recovery": 0.15,
                    "evidence_audit": 0.10,
                },
                "score_caveat": "provisional inventory score; requirements, tests, recovery and signed audit are not yet verified",
            },
            blockers=blockers, limitations=limitations,
        )
