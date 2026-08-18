"""Generate asset fix previews without writing Blender data."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def plan_asset_fixes(
    metadata: Mapping[str, Any],
    repair_guidance: str = "",
    repair_fix_level: str = "assisted",
) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = []
    for obj in metadata.get("objects", []):
        if not isinstance(obj, Mapping):
            continue
        scale = obj.get("scale")
        if isinstance(scale, (list, tuple)) and list(scale) != [1.0, 1.0, 1.0]:
            plan = {
                "asset": obj.get("name", "Unnamed"),
                "action": "apply_transform",
                "changes": {"scale": {"from": list(scale), "to": [1.0, 1.0, 1.0]}},
                "fix_level": repair_fix_level,
            }
            if repair_guidance.strip():
                plan["guidance"] = repair_guidance.strip()
            plans.append(plan)
    return plans


def apply_asset_fixes(plan: Any, bpy_module: Any | None = None) -> None:
    del plan
    if bpy_module is None:
        raise RuntimeError("Applying asset fixes requires explicit Blender host validation")
    raise NotImplementedError("Blender asset writes remain a manual validation step")
