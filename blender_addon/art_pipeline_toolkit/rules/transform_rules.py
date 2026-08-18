"""Transform checks."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..core.issue import issue


def check_transform(obj: Mapping[str, Any], config: Mapping[str, Any] | None = None) -> list[dict]:
    config = config or {}
    tolerance = float(config.get("scale_tolerance", 0.001))
    scale = obj.get("scale")
    if not isinstance(scale, (list, tuple)) or len(scale) != 3:
        return []
    if any(abs(float(value) - 1.0) > tolerance for value in scale):
        return [
            issue(
                "transform.scale.unapplied",
                "warning",
                "transform",
                f"{obj.get('name', 'Unnamed')} has unapplied scale",
                current_value=list(scale),
                expected_value=[1.0, 1.0, 1.0],
                fix_level="assisted",
            )
        ]
    return []
