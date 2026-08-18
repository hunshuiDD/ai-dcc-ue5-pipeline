from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from blender_addon.art_pipeline_toolkit.operators.validate_asset import validate_asset  # noqa: E402
from blender_addon.art_pipeline_toolkit.operators.export_asset import export_asset  # noqa: E402
from blender_addon.art_pipeline_toolkit.operators.explain_asset import (  # noqa: E402
    explain_validation_report,
)
from blender_addon.art_pipeline_toolkit.core.preferences import (  # noqa: E402
    RULE_PREFERENCE_DEFAULTS,
    build_preference_rules,
)
from blender_addon.art_pipeline_toolkit.core.rule_engine import run_rules  # noqa: E402
from blender_addon.art_pipeline_toolkit.rules.naming_rules import check_name  # noqa: E402


class BlenderToolkitTests(unittest.TestCase):
    def test_naming_rule(self) -> None:
        issues = check_name("Chair", "SM_")
        self.assertEqual(issues[0]["rule_id"], "naming.prefix")

    def test_validation_runs_without_bpy(self) -> None:
        report = validate_asset(
            {
                "schema_version": 1,
                "asset_name": "SM_Chair",
                "asset_type": "static_mesh",
                "source_file": "chair.blend",
                "export_file": "chair.fbx",
                "objects": [
                    {
                        "name": "SM_Chair",
                        "type": "MESH",
                        "triangles": 100,
                        "material_slots": 1,
                        "uv_layers": 1,
                    }
                ],
                "validation": {},
            }
        )
        self.assertTrue(report["passed"])

    def test_default_armature_prefix_is_optional(self) -> None:
        report = validate_asset(
            {
                "schema_version": 1,
                "asset_name": "SK_Character",
                "asset_type": "skeletal_mesh",
                "source_file": "character.blend",
                "export_file": "character.fbx",
                "objects": [
                    {
                        "name": "CharacterRig",
                        "type": "ARMATURE",
                        "bone_count": 1,
                    }
                ],
                "validation": {},
            }
        )

        self.assertEqual(RULE_PREFERENCE_DEFAULTS["prefix_armature"], "")
        self.assertNotIn(
            "naming.prefix", {item["rule_id"] for item in report["issues"]}
        )

    def test_preferences_override_rules_without_mutating_base_config(self) -> None:
        base_rules = {
            "naming": {"required_prefixes": {"static_mesh": "SM_"}},
            "static_mesh": {"max_triangles": 50000},
        }
        preferences = {
            "rule_naming_enabled": False,
            "rule_transform_enabled": True,
            "rule_mesh_enabled": True,
            "rule_material_enabled": True,
            "rule_skeletal_enabled": True,
            "prefix_static_mesh": "PROP_",
            "prefix_skeletal_mesh": "SK_",
            "prefix_armature": "RIG_",
            "prefix_material": "M_",
            "prefix_texture": "T_",
            "scale_tolerance": 0.01,
            "static_max_triangles": 1000,
            "static_max_material_slots": 4,
            "static_min_uv_layers": 1,
            "skeletal_max_bones": 64,
            "skeletal_max_morph_targets": 20,
            "skeletal_max_material_slots": 4,
            "skeletal_max_triangles": 1000,
            "skeletal_min_uv_layers": 1,
            "material_max_material_slots": 4,
        }

        rules = build_preference_rules(base_rules, preferences)

        self.assertEqual(rules["naming"]["required_prefixes"]["static_mesh"], "PROP_")
        self.assertEqual(rules["static_mesh"]["max_triangles"], 1000)
        self.assertFalse(rules["enabled_rules"]["naming"])
        self.assertEqual(base_rules["static_mesh"]["max_triangles"], 50000)

    def test_disabled_preference_rule_is_not_reported(self) -> None:
        metadata = {
            "schema_version": 1,
            "asset_name": "SM_Chair",
            "asset_type": "static_mesh",
            "source_file": "chair.blend",
            "export_file": "chair.fbx",
            "objects": [
                {
                    "name": "Chair",
                    "type": "MESH",
                    "triangles": 100,
                    "material_slots": 1,
                    "uv_layers": 1,
                }
            ],
            "validation": {},
        }
        rules = build_preference_rules(
            {
                "naming": {"required_prefixes": {"static_mesh": "SM_"}},
                "static_mesh": {"max_triangles": 50000, "max_material_slots": 6, "min_uv_layers": 1},
            },
            {"rule_naming_enabled": False},
        )

        report = run_rules(metadata, rules)

        self.assertNotIn("naming.prefix", {issue["rule_id"] for issue in report["issues"]})

    def test_export_entry_point_does_not_require_bpy_for_bundle_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = export_asset(
                [],
                directory,
                "SM_Empty",
                "empty.blend",
                perform_fbx_export=False,
            )
            metadata_path = Path(result["metadata_path"])
            self.assertTrue(metadata_path.is_file())
            self.assertEqual(metadata_path.parent.name, "SM_Empty")
            self.assertEqual(metadata_path.name, "export.metadata.json")

    def test_ai_explanation_bridge_is_read_only_and_injectable(self) -> None:
        report = {
            "asset_name": "SM_Crate",
            "summary": {"error": 1},
            "issues": [{"rule_id": "mesh.triangles.exceeded"}],
        }
        captured = []

        explanation = explain_validation_report(
            report,
            explainer=lambda value: captured.append(value) or "请人工减面。",
        )

        self.assertEqual(explanation, "请人工减面。")
        self.assertEqual(captured, [report])
        self.assertEqual(report["issues"][0]["rule_id"], "mesh.triangles.exceeded")


if __name__ == "__main__":
    unittest.main()
