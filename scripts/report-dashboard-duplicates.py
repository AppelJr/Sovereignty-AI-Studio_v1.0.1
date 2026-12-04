#!/usr/bin/env python3
"""Inventory dashboard HTML and validate canonical DevAssist420 ownership."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ROOT / "DevAssist420SGHv119.html"
EXCLUDED_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__"}
PATTERNS = {
    "hawking_definition": r"SovereignHawkingChannel\s*=|SovereignHawkingChannel\s*\(",
    "bridge_singleton": r"_SG_BRIDGE_STATUS\s*=|BRIDGE STATUS SINGLETON",
    "bridge_fetch_fallback": r"/error_ping|/chat",
    "duplicate_ws_manager": r"new\s+WebSocket\s*\(|WebSocket\s*=",
    "legacy_local_block": r"Blocked in local/offline mode",
    "truncated_placeholder": r"trimmed for brevity",
}


def html_files() -> list[Path]:
    found: list[Path] = []
    for path in ROOT.rglob("*.html"):
        relative = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            continue
        found.append(path)
    return sorted(found)


def main() -> int:
    files = html_files()
    if CANONICAL not in files:
        print("canonical dashboard missing: DevAssist420SGHv119.html", file=sys.stderr)
        return 1

    print(f"HTML inventory: {len(files)} files")
    failed = False
    for path in files:
        source = path.read_text(encoding="utf-8", errors="ignore")
        counts = {
            name: len(re.findall(pattern, source, flags=re.IGNORECASE))
            for name, pattern in PATTERNS.items()
        }
        print(f"{path.relative_to(ROOT)}: " + ", ".join(
            f"{name}={count}" for name, count in counts.items() if count
        ))
        if path == CANONICAL:
            if counts["truncated_placeholder"]:
                print("canonical dashboard contains a truncated placeholder", file=sys.stderr)
                failed = True
            if counts["hawking_definition"] > 1:
                print("canonical dashboard contains duplicate Hawking definitions", file=sys.stderr)
                failed = True
            if counts["bridge_singleton"] > 1:
                print("canonical dashboard contains duplicate bridge status owners", file=sys.stderr)
                failed = True
            if counts["duplicate_ws_manager"] > 1:
                print("canonical dashboard contains multiple WebSocket managers", file=sys.stderr)
                failed = True
    if failed:
        return 1
    print("dashboard inventory completed; canonical ownership gates passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
