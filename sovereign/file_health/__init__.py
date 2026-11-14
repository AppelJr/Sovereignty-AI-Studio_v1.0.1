"""Offline file health inspection primitives.

This package never executes inspected content and never mutates source files.
"""
from .engine import (
    EngineConfig,
    FileHealthEngine,
    ScanReport,
    ScanStatus,
    Verdict,
)

__all__ = [
    "EngineConfig",
    "FileHealthEngine",
    "ScanReport",
    "ScanStatus",
    "Verdict",
]
