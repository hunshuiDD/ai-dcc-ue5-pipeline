"""Skeletal mesh checks."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..core.issue import issue


def check_skeletal(obj: Mapping[str, Any], config: Mapping[str, Any]) -> list[dict]:
    issues: list[dict] = []
    bones = obj.get("bone_count")
    max_bones = config.get("max_bones")
    if isinstance(max_bones, int) and isinstance(bones, int) and bones > max_bones:
        issues.append(
            issue(
                "skeletal.bones.exceeded",
                "error",
                "skeletal",
                f"{obj.get('name', 'Unnamed')} exceeds the bone budget",
                current_value=bones,
                expected_value=max_bones,
            )
        )
    morphs = obj.get("morph_targets")
    max_morphs = config.get("max_morph_targets")
    if isinstance(max_morphs, int) and isinstance(morphs, int) and morphs > max_morphs:
        issues.append(
            issue(
                "skeletal.morph_targets.exceeded",
                "warning",
                "skeletal",
                f"{obj.get('name', 'Unnamed')} exceeds the morph target guideline",
                current_value=morphs,
                expected_value=max_morphs,
                fix_level="manual",
            )
        )
    return issues
