"""Expose the requested security cases to the repository-wide test command."""

from __future__ import annotations

import importlib.util
from pathlib import Path


_CASE_PATH = (
    Path(__file__).resolve().parents[1]
    / "agent-operation-safety"
    / "test_cases"
    / "test_sandbox.py"
)
_SPEC = importlib.util.spec_from_file_location("agent_operation_safety_cases", _CASE_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise ImportError(f"Could not load security test cases: {_CASE_PATH}")
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)


def load_tests(loader, tests, pattern):
    return loader.loadTestsFromModule(_MODULE)
