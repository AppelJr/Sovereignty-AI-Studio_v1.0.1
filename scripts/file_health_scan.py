#!/usr/bin/env python3
"""iSH-friendly CLI for the offline, read-only file health engine.

Examples:
  python3 scripts/file_health_scan.py --root ./Sovereignty-AI-Studio
  python3 scripts/file_health_scan.py --root ./project --path README.md --path src
  python3 scripts/file_health_scan.py --root ./project --max-files 5000

JSON is written to stdout only. No report files are created. The CLI never
executes inspected content or performs file mutations.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Permit direct execution from a repository checkout without package installation.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sovereign.file_health import EngineConfig, FileHealthEngine, ScanStatus  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Offline read-only file health scan")
    parser.add_argument("--root", required=True, help="Existing directory to scan")
    parser.add_argument(
        "--path", action="append", default=None,
        help="Optional path relative to --root (repeatable); defaults to recursive scan",
    )
    parser.add_argument("--max-files", type=int, default=10_000)
    parser.add_argument("--max-depth", type=int, default=32)
    parser.add_argument("--max-file-bytes", type=int, default=64 * 1024 * 1024)
    parser.add_argument("--max-total-bytes", type=int, default=2 * 1024 * 1024 * 1024)
    parser.add_argument("--chunk-bytes", type=int, default=1024 * 1024)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = EngineConfig(
            max_files=args.max_files,
            max_depth=args.max_depth,
            max_file_bytes=args.max_file_bytes,
            max_total_bytes=args.max_total_bytes,
            chunk_bytes=args.chunk_bytes,
        )
        report = FileHealthEngine(config).scan(Path(args.root), args.path)
        print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
        return 0 if report.status is ScanStatus.COMPLETE and not report.blockers else 2
    except (OSError, ValueError) as exc:
        print(json.dumps({
            "status": "BLOCKED",
            "error": f"{type(exc).__name__}: {exc}",
        }, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
