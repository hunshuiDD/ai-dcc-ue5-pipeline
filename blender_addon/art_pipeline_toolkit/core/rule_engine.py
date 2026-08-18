"""Run the small deterministic Blender rule set."""

from __future__ import annotations

from typing import Any, Mapping

from shared.contracts import make_issue, make_report, validate_metadata

from ..rules.material_rules import check_material
from ..rules.mesh_rules import check_mesh
from ..rules.naming_rules import check_name
from ..rules.skeletal_rules import check_skeletal
from ..rules.transform_rules import check_transform


def run_rules(metadata: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    """Return a shared validation report without changing ``metadata``."""

    errors = validate_metadata(metadata)
    asset_name = str(metadata.get("asset_name", "unknown_asset"))
    if errors:
        issues = [
            make_issue(
                "metadata.schema",
                "error",
                "metadata",
                error,
                expected_value="valid asset_metadata.json",
                fix_level="manual",
                source="blender_rule_engine",
            )
            for error in errors
        ]
        return make_report(asset_name, "blender", "desktop", issues, metadata=metadata)

    asset_type = str(metadata.get("asset_type", "static_mesh"))
    section = config.get("skeletal_mesh" if asset_type == "skeletal_mesh" else "static_mesh", {})
    if not isinstance(section, Mapping):
        section = {}
    prefixes = config.get("naming", {}).get("required_prefixes", {})
    if not isinstance(prefixes, Mapping):
        prefixes = {}
    enabled_rules = config.get("enabled_rules", {})
    if not isinstance(enabled_rules, Mapping):
        enabled_rules = {}

    def is_enabled(category: str) -> bool:
        return bool(enabled_rules.get(category, True))

    issues: list[dict[str, Any]] = []
    for obj in metadata.get("objects", []):
        if not isinstance(obj, Mapping):
            continue
        name = str(obj.get("name", "Unnamed"))
        object_type = str(obj.get("type", "")).lower()
        required_prefix = prefixes.get(asset_type, "")
        if object_type in {"armature", "skeleton"}:
            required_prefix = prefixes.get("armature", required_prefix)
        if is_enabled("naming"):
            issues.extend(check_name(name, str(required_prefix)))
        if is_enabled("transform"):
            issues.extend(check_transform(obj, config.get("transform", {})))
        if object_type in {"mesh", "static_mesh", "skeletal_mesh"}:
            if is_enabled("mesh"):
                issues.extend(check_mesh(obj, section))
            if is_enabled("material"):
                issues.extend(check_material(obj, config.get("material", section)))
        if asset_type == "skeletal_mesh" and is_enabled("skeletal"):
            issues.extend(check_skeletal(obj, section))

    return make_report(asset_name, "blender", "desktop", issues, metadata=metadata)
