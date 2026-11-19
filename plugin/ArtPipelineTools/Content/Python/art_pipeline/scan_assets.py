"""Deterministic report generation and UE5 scan boundary."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from shared.contracts import (
    make_issue,
    make_report,
    read_json,
    validate_metadata,
)


def _config_value(config: Mapping[str, Any], section: str, key: str) -> Any:
    section_value = config.get(section, {})
    if not isinstance(section_value, Mapping):
        return None
    return section_value.get(key)


def _asset_section(metadata: Mapping[str, Any], config: Mapping[str, Any]) -> str:
    asset_type = str(metadata.get("asset_type", "static_mesh"))
    return "skeletal_mesh" if asset_type == "skeletal_mesh" else "static_mesh"


def build_import_report(
    metadata: Mapping[str, Any],
    platform_config: Mapping[str, Any],
    source: str = "dcc.metadata",
) -> dict[str, Any]:
    """Run the small, deterministic subset of UE-facing asset rules."""

    metadata_errors = validate_metadata(metadata)
    asset_name = str(metadata.get("asset_name", "unknown_asset"))
    platform = str(platform_config.get("platform", "unknown"))
    if metadata_errors:
        issues = [
            make_issue(
                rule_id="metadata.schema",
                severity="error",
                category="metadata",
                message=error,
                current_value=None,
                expected_value="valid asset_metadata.json",
                fix_level="manual",
                source="shared.contracts",
            )
            for error in metadata_errors
        ]
        return make_report(
            asset_name=asset_name,
            source=source,
            platform=platform,
            issues=issues,
            metadata=metadata,
        )

    section = _asset_section(metadata, platform_config)
    limits = platform_config.get(section, {})
    if not isinstance(limits, Mapping):
        limits = {}
    issues: list[dict[str, Any]] = []
    objects = metadata.get("objects", [])
    if not objects:
        issues.append(
            make_issue(
                "metadata.objects.empty",
                "warning",
                "metadata",
                "Metadata contains no object statistics; confirm the DCC export.",
                current_value=0,
                expected_value="> 0",
                fix_level="manual",
                source=source,
            )
        )

    for obj in objects:
        if not isinstance(obj, Mapping):
            continue
        name = str(obj.get("name", "Unnamed"))
        triangles = obj.get("triangles", 0)
        max_triangles = limits.get("max_triangles")
        if isinstance(max_triangles, int) and isinstance(triangles, int) and triangles > max_triangles:
            issues.append(
                make_issue(
                    "mesh.triangles.exceeded",
                    "error",
                    "mesh",
                    f"{name} exceeds the {platform} triangle budget.",
                    current_value=triangles,
                    expected_value=max_triangles,
                    fix_level="manual",
                    source=source,
                )
            )

        material_slots = obj.get("material_slots", 0)
        max_slots = limits.get("max_material_slots")
        if isinstance(max_slots, int) and isinstance(material_slots, int) and material_slots > max_slots:
            issues.append(
                make_issue(
                    "mesh.material_slots.exceeded",
                    "warning",
                    "material",
                    f"{name} uses more material slots than the {platform} guideline.",
                    current_value=material_slots,
                    expected_value=max_slots,
                    fix_level="assisted",
                    source=source,
                )
            )

        if section == "skeletal_mesh":
            bone_count = obj.get("bone_count")
            max_bones = limits.get("max_bones")
            if isinstance(max_bones, int) and isinstance(bone_count, int) and bone_count > max_bones:
                issues.append(
                    make_issue(
                        "skeletal.bones.exceeded",
                        "error",
                        "skeletal",
                        f"{name} exceeds the {platform} bone budget.",
                        current_value=bone_count,
                        expected_value=max_bones,
                        fix_level="manual",
                        source=source,
                    )
                )

            morph_targets = obj.get("morph_targets")
            max_morphs = limits.get("max_morph_targets")
            if isinstance(max_morphs, int) and isinstance(morph_targets, int) and morph_targets > max_morphs:
                issues.append(
                    make_issue(
                        "skeletal.morph_targets.exceeded",
                        "warning",
                        "skeletal",
                        f"{name} exceeds the {platform} morph target guideline.",
                        current_value=morph_targets,
                        expected_value=max_morphs,
                        fix_level="manual",
                        source=source,
                    )
                )

    max_texture_size = _config_value(platform_config, "texture", "max_size")
    for texture in metadata.get("textures", []):
        if not isinstance(texture, Mapping):
            continue
        width = texture.get("width")
        height = texture.get("height")
        largest = max(value for value in (width, height) if isinstance(value, int)) if any(
            isinstance(value, int) for value in (width, height)
        ) else None
        if isinstance(max_texture_size, int) and isinstance(largest, int) and largest > max_texture_size:
            issues.append(
                make_issue(
                    "texture.size.exceeded",
                    "warning",
                    "texture",
                    f"{texture.get('name', 'Unnamed')} exceeds the {platform} texture size guideline.",
                    current_value=[width, height],
                    expected_value=max_texture_size,
                    fix_level="assisted",
                    source=source,
                )
            )

    # DCC evidence is not an engine readback or an art approval.
    validation = metadata.get("validation", {})
    dcc_issues = validation.get("issues", [])
    declared_error = isinstance(dcc_issues, list) and any(
        isinstance(item, Mapping) and item.get("severity") == "error"
        for item in dcc_issues
    )
    if (validation.get("passed") is not True or declared_error) and not any(
        item.get("severity") == "error" for item in issues
    ):
        issues.append(make_issue(
            "dcc.validation.not_passed", "error", "metadata",
            "DCC validation has not passed; do not treat this report as approval.",
            current_value=validation.get("passed"), expected_value=True, source=source,
        ))
    review_status = validation.get("status", "")
    if review_status == "pending_human_visual_review":
        issues.append(make_issue(
            "art.review_pending", "warning", "visual",
            "Human visual review and UE validation are pending; this is DCC evidence only.",
            current_value=review_status, expected_value="human_review_completed", source=source,
        ))
    elif review_status in ("rejected", "failed") and not any(
        item.get("severity") == "error" for item in issues
    ):
        issues.append(make_issue(
            "art.review_rejected", "error", "visual", "Asset review is rejected or failed.",
            current_value=review_status, expected_value="human_review_completed", source=source,
        ))

    return make_report(
        asset_name=asset_name,
        source=source,
        platform=platform,
        issues=issues,
        metadata=metadata,
    )


def report_from_metadata_file(
    metadata_path: str | Path,
    platform_config: Mapping[str, Any],
    source: str = "dcc.metadata",
) -> dict[str, Any]:
    return build_import_report(read_json(metadata_path), platform_config, source=source)


def scan_imported_assets(
    asset_paths: list[str],
    unreal_module: Any | None = None,
) -> list[dict[str, Any]]:
    """Load imported UE5 assets as an explicit host-side manual boundary."""

    if unreal_module is None:
        try:
            import unreal  # type: ignore[import-not-found]
        except ModuleNotFoundError as exc:
            raise RuntimeError("UE5 asset scanning requires the Unreal Editor Python host") from exc
    else:
        unreal = unreal_module

    results: list[dict[str, Any]] = []
    for asset_path in asset_paths:
        asset = unreal.EditorAssetLibrary.load_asset(asset_path)
        results.append(
            {
                "asset_path": asset_path,
                "loaded": asset is not None,
                "manual_validation_required": True,
            }
        )
    return results
