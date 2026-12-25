#!/usr/bin/env python3
"""First-party offline Python test runner.

Runs unittest.TestCase suites and plain zero-argument test functions using only
the Python standard library. Pytest imports, decorators, fixtures, and fixture-
parameterized functions are reported BLOCKED until migrated to unittest/native
test functions. No package is installed and no network access is performed.
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import inspect
import json
import sys
import traceback
import unittest
from pathlib import Path

FORBIDDEN = ("import pytest", "from pytest", "pytest.", "@pytest")


def load_module(path: Path):
    name = "native_test_" + "_".join(path.with_suffix("").parts[-3:])
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load test module")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", nargs="?", default="tests")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(json.dumps({"status": "BLOCKED", "reason": "test root missing", "root": str(root)}))
        return 2

    report = {"status": "PASS", "runner": "sovereignty-native-python", "executed": [], "blocked": [], "failures": []}
    loader = unittest.TestLoader()
    runner = unittest.TextTestRunner(verbosity=2)

    for path in sorted(root.rglob("test_*.py")):
        if any(part in {".git", ".venv", "venv", "__pycache__", "external", "node_modules"} for part in path.parts):
            continue
        source = path.read_text(encoding="utf-8", errors="replace")
        if any(token in source for token in FORBIDDEN):
            report["blocked"].append({"file": str(path), "reason": "third-party pytest import/API/decorator remains"})
            continue
        try:
            module = load_module(path)
        except Exception:
            report["failures"].append({"file": str(path), "error": traceback.format_exc()})
            continue

        suite = loader.loadTestsFromModule(module)
        case_count = suite.countTestCases()
        if case_count:
            result = runner.run(suite)
            if not result.wasSuccessful():
                report["failures"].append({"file": str(path), "reason": "unittest suite failed", "tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)})
            else:
                report["executed"].append({"file": str(path), "tests_run": result.testsRun, "kind": "unittest"})

        for name, value in sorted(vars(module).items()):
            if not name.startswith("test_") or not inspect.isfunction(value):
                continue
            signature = inspect.signature(value)
            if signature.parameters:
                report["blocked"].append({"file": str(path), "test": name, "reason": "fixture parameters must be migrated to explicit unittest setup"})
                continue
            try:
                if inspect.iscoroutinefunction(value):
                    asyncio.run(value())
                else:
                    value()
                report["executed"].append({"file": str(path), "test": name, "kind": "native-function"})
            except Exception:
                report["failures"].append({"file": str(path), "test": name, "error": traceback.format_exc()})

    if report["blocked"] or report["failures"] or not report["executed"]:
        report["status"] = "FAIL" if report["failures"] else "BLOCKED"
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
