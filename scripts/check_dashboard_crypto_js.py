#!/usr/bin/env python3
"""Syntax-check dashboard crypto modules and inline module script with Node.js."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
if NODE is None:
    print("status=NOT_RUN")
    print("reason=Node.js is unavailable.")
    print("next=Run this gate in the Node.js CI environment.")
    raise SystemExit(2)

sources = [
    ROOT / "apps" / "dashboards" / "blake3_wasm.js",
    ROOT / "apps" / "dashboards" / "mldsa_wasm.js",
]
html_path = ROOT / "apps" / "dashboards" / "il6_control_dashboard.html"
html = html_path.read_text(encoding="utf-8")
inline_modules = re.findall(
    r'<script\s+type=["\']module["\']\s*>(.*?)</script>',
    html,
    flags=re.IGNORECASE | re.DOTALL,
)
if not inline_modules:
    print("status=FAIL")
    print(f"reason=No inline module script found in {html_path}")
    raise SystemExit(1)

for source_path in sources:
    source = source_path.read_text(encoding="utf-8")
    result = subprocess.run(
        [NODE, "--check", "--input-type=module"],
        input=source,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        print(f"status=FAIL")
        print(f"file={source_path}")
        raise SystemExit(result.returncode)
    print(f"status=PASS file={source_path.relative_to(ROOT)}")

for index, source in enumerate(inline_modules, start=1):
    result = subprocess.run(
        [NODE, "--check", "--input-type=module"],
        input=source,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        print("status=FAIL")
        print(f"file={html_path} inline_module={index}")
        raise SystemExit(result.returncode)
    print(f"status=PASS file={html_path.relative_to(ROOT)} inline_module={index}")
