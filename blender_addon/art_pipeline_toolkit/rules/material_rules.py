"""Material assignment checks."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..core.issue import issue


def check_material(obj: Mapping[str, Any], config: Mapping[str, Any] | None = None) -> list[dict]:
    del config
    materials = obj.get("materials")
    if not isinstance(materials, list):
        return []
    if any(not isinstance(name, str) or not name.strip() for name in materials):
        return [
            issue(
                "material.name.empty",
                "warning",
                "material",
                f"{obj.get('name', 'Unnamed')} has an unnamed material slot",
                fix_level="manual",
            )
        ]
    return []
