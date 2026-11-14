from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

import pytest

from sovereign.file_health import EngineConfig, FileHealthEngine, ScanStatus, Verdict


def test_exact_duplicates_group_without_selecting_winner(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("same", encoding="utf-8")
    (tmp_path / "b.txt").write_text("same", encoding="utf-8")
    report = FileHealthEngine().scan(tmp_path)
    assert len(report.duplicate_groups) == 1
    assert report.conflicts[0]["winner"] is None
    assert report.conflicts[0]["kind"] == "exact_duplicate"


def test_malformed_json_fails(tmp_path: Path) -> None:
    (tmp_path / "bad.json").write_text('{"broken":', encoding="utf-8")
    report = FileHealthEngine().scan(tmp_path)
    assert report.records[0].verdict is Verdict.FAIL
    assert any("malformed json" in item for item in report.records[0].errors)


def test_symlink_is_blocked_and_not_followed(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    (tmp_path / "link.txt").symlink_to(outside)
    report = FileHealthEngine().scan(tmp_path)
    assert report.records[0].verdict is Verdict.BLOCKED
    assert report.records[0].sha256 is None


def test_file_limit_returns_partial(tmp_path: Path) -> None:
    for name in ("a", "b", "c"):
        (tmp_path / name).write_text(name, encoding="utf-8")
    report = FileHealthEngine(EngineConfig(max_files=2)).scan(tmp_path)
    assert report.status is ScanStatus.PARTIAL
    assert report.files_seen == 2
    assert report.blockers


def test_per_file_size_limit_blocks(tmp_path: Path) -> None:
    (tmp_path / "large.txt").write_bytes(b"x" * 32)
    report = FileHealthEngine(EngineConfig(max_file_bytes=8)).scan(tmp_path)
    assert report.records[0].verdict is Verdict.BLOCKED
    assert report.files_hashed == 0


def test_zip_traversal_member_is_reported_without_extraction(tmp_path: Path) -> None:
    archive_path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../escape.txt", "payload")
    report = FileHealthEngine().scan(tmp_path)
    record = next(item for item in report.records if item.name == "unsafe.zip")
    assert record.verdict is Verdict.FAIL
    assert any("unsafe ZIP member" in item for item in record.errors)
    assert not (tmp_path.parent / "escape.txt").exists()


def test_selected_path_escape_is_blocked(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.bin"
    outside.write_bytes(b"outside")
    report = FileHealthEngine().scan(tmp_path, ["../outside.bin"])
    assert report.records[0].verdict is Verdict.BLOCKED
    assert report.records[0].sha256 is None


def test_scan_does_not_modify_source_file(tmp_path: Path) -> None:
    source = tmp_path / "keep.txt"
    source.write_text("immutable", encoding="utf-8")
    before = source.read_bytes()
    FileHealthEngine().scan(tmp_path)
    assert source.read_bytes() == before


def test_jsonl_validates_each_nonempty_line(tmp_path: Path) -> None:
    (tmp_path / "events.jsonl").write_text('{"ok":true}\n{bad}\n', encoding="utf-8")
    report = FileHealthEngine().scan(tmp_path)
    assert report.records[0].verdict is Verdict.FAIL
