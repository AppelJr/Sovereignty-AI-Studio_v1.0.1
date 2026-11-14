from __future__ import annotations

import json
from pathlib import Path

from scripts.file_health_scan import main


def test_cli_emits_json_to_stdout_without_creating_report_files(
    tmp_path: Path, capsys
) -> None:
    (tmp_path / "note.txt").write_text("local-only", encoding="utf-8")
    code = main(["--root", str(tmp_path)])
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert code == 0
    assert report["files_hashed"] == 1
    assert not list(tmp_path.glob("*.json"))


def test_cli_rejects_invalid_resource_limits(tmp_path: Path, capsys) -> None:
    code = main(["--root", str(tmp_path), "--max-files", "0"])
    captured = capsys.readouterr()
    assert code == 2
    assert '"status": "BLOCKED"' in captured.err
