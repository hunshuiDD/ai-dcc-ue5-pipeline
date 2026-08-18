"""Map Blender Add-on Preferences to the deterministic rule configuration."""

from __future__ import annotations

from copy import deepcopy
from collections.abc import Mapping
from typing import Any


RULE_PREFERENCE_DEFAULTS: dict[str, Any] = {
    "use_preferences_rules": True,
    "rule_naming_enabled": True,
    "rule_transform_enabled": True,
    "rule_mesh_enabled": True,
    "rule_material_enabled": True,
    "rule_skeletal_enabled": True,
    "prefix_static_mesh": "SM_",
    "prefix_skeletal_mesh": "SK_",
    "prefix_armature": "",
    "prefix_material": "M_",
    "prefix_texture": "T_",
    "scale_tolerance": 0.001,
    "static_max_triangles": 50000,
    "static_max_material_slots": 6,
    "static_min_uv_layers": 1,
    "skeletal_max_bones": 512,
    "skeletal_max_morph_targets": 100,
    "skeletal_max_material_slots": 6,
    "skeletal_max_triangles": 50000,
    "skeletal_min_uv_layers": 1,
    "material_max_material_slots": 6,
    "repair_guidance": "请在 Blender 中人工确认后再应用建议。",
    "repair_fix_level": "assisted",
}


def _preference_value(preferences: Any, name: str) -> Any:
    if isinstance(preferences, Mapping):
        return preferences.get(name, RULE_PREFERENCE_DEFAULTS[name])
    return getattr(preferences, name, RULE_PREFERENCE_DEFAULTS[name])


def build_preference_rules(
    base_rules: Mapping[str, Any], preferences: Any
) -> dict[str, Any]:
    """Return a copied rule config with Blender preference overrides applied."""

    rules = deepcopy(dict(base_rules))
    enabled = rules.setdefault("enabled_rules", {})
    if not isinstance(enabled, dict):
        enabled = {}
        rules["enabled_rules"] = enabled
    for category in ("naming", "transform", "mesh", "material", "skeletal"):
        enabled[category] = bool(
            _preference_value(preferences, f"rule_{category}_enabled")
        )

    naming = rules.setdefault("naming", {})
    prefixes = naming.setdefault("required_prefixes", {})
    prefixes.update(
        {
            "static_mesh": _preference_value(preferences, "prefix_static_mesh"),
            "skeletal_mesh": _preference_value(preferences, "prefix_skeletal_mesh"),
            "armature": _preference_value(preferences, "prefix_armature"),
            "material": _preference_value(preferences, "prefix_material"),
            "texture": _preference_value(preferences, "prefix_texture"),
        }
    )
    rules.setdefault("transform", {})["scale_tolerance"] = float(
        _preference_value(preferences, "scale_tolerance")
    )
    rules["static_mesh"] = {
        **dict(rules.get("static_mesh", {})),
        "max_triangles": int(
            _preference_value(preferences, "static_max_triangles")
        ),
        "max_material_slots": int(
            _preference_value(preferences, "static_max_material_slots")
        ),
        "min_uv_layers": int(_preference_value(preferences, "static_min_uv_layers")),
    }
    rules["skeletal_mesh"] = {
        **dict(rules.get("skeletal_mesh", {})),
        "max_bones": int(_preference_value(preferences, "skeletal_max_bones")),
        "max_morph_targets": int(
            _preference_value(preferences, "skeletal_max_morph_targets")
        ),
        "max_material_slots": int(
            _preference_value(preferences, "skeletal_max_material_slots")
        ),
        "max_triangles": int(
            _preference_value(preferences, "skeletal_max_triangles")
        ),
        "min_uv_layers": int(
            _preference_value(preferences, "skeletal_min_uv_layers")
        ),
    }
    rules["material"] = {
        **dict(rules.get("material", {})),
        "max_material_slots": int(
            _preference_value(preferences, "material_max_material_slots")
        ),
    }
    return rules
