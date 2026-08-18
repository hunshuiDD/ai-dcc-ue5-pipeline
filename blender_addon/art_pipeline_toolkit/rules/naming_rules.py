"""Naming checks."""

from __future__ import annotations

import re

from ..core.issue import issue


def check_name(name: str, required_prefix: str = "") -> list[dict]:
    issues: list[dict] = []
    if not name.strip():
        return [issue("naming.empty", "error", "naming", "Asset name is empty")]
    if re.search(r"\s", name):
        issues.append(issue("naming.whitespace", "warning", "naming", f"{name} contains whitespace"))
    if required_prefix and not name.startswith(required_prefix):
        issues.append(
            issue(
                "naming.prefix",
                "error",
                "naming",
                f"{name} does not use the required prefix {required_prefix}",
                current_value=name,
                expected_value=f"{required_prefix}...",
            )
        )
    return issues
