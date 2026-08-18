"""Issue helpers for Blender-side deterministic rules."""

from __future__ import annotations

from typing import Any

from shared.contracts import make_issue


def issue(
    rule_id: str,
    severity: str,
    category: str,
    message: str,
    current_value: Any = None,
    expected_value: Any = None,
    fix_level: str = "manual",
) -> dict[str, Any]:
    return make_issue(
        rule_id,
        severity,
        category,
        message,
        current_value,
        expected_value,
        fix_level,
        source="blender_rule_engine",
    )
