"""Static mesh checks."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..core.issue import issue


def check_mesh(obj: Mapping[str, Any], config: Mapping[str, Any]) -> list[dict]:
    issues: list[dict] = []
    triangles = obj.get("triangles", 0)
    max_triangles = config.get("max_triangles")
    if isinstance(max_triangles, int) and isinstance(triangles, int) and triangles > max_triangles:
        issues.append(
            issue(
                "mesh.triangles.exceeded",
                "error",
                "mesh",
                f"{obj.get('name', 'Unnamed')} exceeds the triangle budget",
                current_value=triangles,
                expected_value=max_triangles,
            )
        )
    slots = obj.get("material_slots", 0)
    max_slots = config.get("max_material_slots")
    if isinstance(max_slots, int) and isinstance(slots, int) and slots > max_slots:
        issues.append(
            issue(
                "mesh.material_slots.exceeded",
                "warning",
                "mesh",
                f"{obj.get('name', 'Unnamed')} exceeds the material slot guideline",
                current_value=slots,
                expected_value=max_slots,
                fix_level="assisted",
            )
        )
    min_uv_layers = config.get("min_uv_layers", 0)
    uv_layers = obj.get("uv_layers", 0)
    if isinstance(min_uv_layers, int) and isinstance(uv_layers, int) and uv_layers < min_uv_layers:
        issues.append(
            issue(
                "mesh.uv_layers.missing",
                "error",
                "mesh",
                f"{obj.get('name', 'Unnamed')} has too few UV layers",
                current_value=uv_layers,
                expected_value=min_uv_layers,
            )
        )
    return issues
