from __future__ import annotations

import sys
import tempfile
import unittest
from os import environ
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile
import subprocess


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from blender_addon.art_pipeline_toolkit.host_export import (  # noqa: E402
    build_output_paths,
    export_validation_documents,
    format_summary,
    validate_scene,
)
from blender_addon.art_pipeline_toolkit.operators.fix_asset import plan_asset_fixes  # noqa: E402
from shared.contracts import read_json, validate_metadata, validate_report  # noqa: E402
from tools.package_blender_addon import build_package  # noqa: E402


class SingleAddonPipelineTests(unittest.TestCase):
    def test_only_art_pipeline_toolkit_declares_a_blender_addon(self) -> None:
        addon_entry = (
            ROOT / "blender_addon/art_pipeline_toolkit/__init__.py"
        ).read_text(encoding="utf-8")
        backend_entry = (
            ROOT / "DccTool/dcc_export_tool/__init__.py"
        ).read_text(encoding="utf-8")
        panel_source = (
            ROOT / "blender_addon/art_pipeline_toolkit/ui/main_panel.py"
        ).read_text(encoding="utf-8")
        self.assertIn("bl_info", addon_entry)
        self.assertNotIn("bl_info", backend_entry)
        self.assertNotIn("DccTool", panel_source)
        self.assertIn("export_documents", panel_source)
        self.assertIn("Export Documents", panel_source)
        self.assertIn("export_objects", panel_source)
        self.assertIn("Export Objects Only", panel_source)
        self.assertIn("plan_fixes", panel_source)
        self.assertIn("Preview Fixes", panel_source)
        self.assertIn("explain_ai", panel_source)
        self.assertIn("AI Explain", panel_source)
        self.assertIn("format_summary(result, include_paths=False)", panel_source)
        self.assertIn("object_scope", panel_source)
        self.assertIn("fbx_apply_unit_scale", panel_source)
        self.assertIn("gltf_binary", panel_source)
        self.assertIn("document_csv", panel_source)
        self.assertIn("template_list", panel_source)
        self.assertIn("result_lines", panel_source)

    def test_format_summary_keeps_all_report_issues(self) -> None:
        summary = format_summary(
            {
                "report": {
                    "summary": {"error": 1, "warning": 10},
                    "issues": [
                        {"severity": "warning", "message": f"warning {index}"}
                        for index in range(10)
                    ],
                },
                "exports": [],
            }
        )

        self.assertIn("warning 0", summary)
        self.assertIn("warning 9", summary)

    def test_toolkit_fix_plan_is_preview_only(self) -> None:
        plan = plan_asset_fixes(
            {
                "objects": [{"name": "SM_Crate", "scale": [2.0, 1.0, 1.0]}],
            }
        )
        self.assertEqual(plan[0]["action"], "apply_transform")
        self.assertEqual(plan[0]["changes"]["scale"]["to"], [1.0, 1.0, 1.0])

    def test_toolkit_fix_plan_accepts_preference_guidance(self) -> None:
        plan = plan_asset_fixes(
            {
                "objects": [{"name": "SM_Crate", "scale": [2.0, 1.0, 1.0]}],
            },
            repair_guidance="请先确认对象变换。",
            repair_fix_level="manual",
        )
        self.assertEqual(plan[0]["guidance"], "请先确认对象变换。")
        self.assertEqual(plan[0]["fix_level"], "manual")

    def test_validation_only_returns_preliminary_result(self) -> None:
        objects = [
            SimpleNamespace(
                name="SM_Crate",
                type="MESH",
                triangle_count=120,
                material_slots=[object()],
                uv_layers=[object()],
                scale=(1.0, 1.0, 1.0),
            )
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = validate_scene(
                objects,
                "CharacterFolder",
                "crate.blend",
                directory,
                formats=("fbx", "obj"),
            )
            self.assertTrue(result["report"]["passed"])
            self.assertEqual(result["exports"], [])
            self.assertNotIn("Report:", format_summary(result))
            self.assertEqual(result["paths"]["asset_root"].name, "CharacterFolder")
            self.assertEqual(result["paths"]["metadata"].name, "SM_Crate.metadata.json")
            self.assertEqual(result["paths"]["export_paths"]["fbx"].name, "SM_Crate.fbx")
            self.assertFalse(Path(result["paths"]["metadata"]).exists())
            self.assertFalse(Path(result["paths"]["report"]).exists())
            self.assertFalse(Path(result["paths"]["csv"]).exists())
            self.assertFalse(Path(result["paths"]["export_paths"]["fbx"]).exists())

    def test_validation_accepts_in_memory_preference_rules(self) -> None:
        objects = [
            SimpleNamespace(
                name="Chair",
                type="MESH",
                triangle_count=120,
                material_slots=[object()],
                uv_layers=[object()],
                scale=(1.0, 1.0, 1.0),
            )
        ]
        rules = read_json(
            ROOT / "blender_addon/art_pipeline_toolkit/config/default_rules.json"
        )
        rules["enabled_rules"] = {
            "naming": False,
            "transform": True,
            "mesh": True,
            "material": True,
            "skeletal": True,
        }

        with tempfile.TemporaryDirectory() as directory:
            result = validate_scene(
                objects,
                "RuleFolder",
                "chair.blend",
                directory,
                rules_config=rules,
            )

        self.assertNotIn(
            "naming.prefix",
            {issue["rule_id"] for issue in result["report"]["issues"]},
        )

    def test_document_export_writes_detailed_artifacts(self) -> None:
        objects = [
            SimpleNamespace(
                name="SM_Crate",
                type="MESH",
                triangle_count=120,
                material_slots=[object()],
                uv_layers=[object()],
                scale=(1.0, 1.0, 1.0),
            )
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = export_validation_documents(
                objects,
                "DocumentFolder",
                "crate.blend",
                directory,
                formats=("fbx", "obj"),
            )
            self.assertIn("documents", result)
            self.assertIn("report:", format_summary(result, include_paths=True))
            self.assertEqual(result["paths"]["asset_root"].name, "DocumentFolder")
            self.assertEqual(result["paths"]["report"].name, "SM_Crate.validation_report.json")
            self.assertEqual(validate_metadata(read_json(result["documents"]["metadata"])), [])
            self.assertEqual(validate_report(read_json(result["documents"]["report"])), [])
            self.assertTrue(Path(result["documents"]["csv"]).is_file())
            self.assertFalse(Path(result["paths"]["export_paths"]["fbx"]).exists())

    def test_empty_selection_is_blocked_before_host_export(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = validate_scene([], "SM_Empty", "empty.blend", directory)
            self.assertFalse(result["report"]["passed"])
            self.assertIn(
                "selection.empty",
                {issue["rule_id"] for issue in result["report"]["issues"]},
            )

    def test_unknown_formats_do_not_create_unexpected_paths(self) -> None:
        paths = build_output_paths("exports", "SM_Crate", ("fbx", "abc", "fbx"))
        self.assertEqual(tuple(paths["export_paths"]), ("fbx",))

    def test_gltf_option_changes_output_extension(self) -> None:
        paths = build_output_paths(
            "exports",
            "SM_Crate",
            ("gltf",),
            export_options={"gltf": {"binary": False}},
        )
        self.assertTrue(str(paths["export_paths"]["gltf"]).endswith(".gltf"))

    def test_multiple_objects_use_original_name_and_count(self) -> None:
        paths = build_output_paths(
            "exports",
            "FolderOnly",
            ("fbx",),
            objects=[SimpleNamespace(name="SM_Chair"), SimpleNamespace(name="SM_Table")],
        )
        self.assertEqual(paths["export_paths"]["fbx"].name, "SM_Chair_and_2_objects.fbx")
        self.assertEqual(paths["asset_root"].name, "FolderOnly")

    def test_document_options_limit_written_files(self) -> None:
        objects = [
            SimpleNamespace(
                name="SM_Crate",
                type="MESH",
                triangle_count=120,
                material_slots=[object()],
                uv_layers=[object()],
                scale=(1.0, 1.0, 1.0),
            )
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = export_validation_documents(
                objects,
                "SM_Crate",
                "crate.blend",
                directory,
                document_options={"metadata": True, "report": False, "csv": False},
            )
            self.assertEqual(tuple(result["documents"]), ("metadata",))
            self.assertTrue(Path(result["paths"]["metadata"]).is_file())
            self.assertFalse(Path(result["paths"]["report"]).exists())
            self.assertFalse(Path(result["paths"]["csv"]).exists())

    def test_objects_only_document_options_write_no_documents(self) -> None:
        objects = [
            SimpleNamespace(
                name="SM_Crate",
                type="MESH",
                triangle_count=120,
                material_slots=[object()],
                uv_layers=[object()],
                scale=(1.0, 1.0, 1.0),
            )
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = export_validation_documents(
                objects,
                "ObjectFolder",
                "crate.blend",
                directory,
                document_options={"metadata": False, "report": False, "csv": False},
            )
            self.assertEqual(result["documents"], {})
            self.assertFalse(Path(result["paths"]["metadata"]).exists())
            self.assertFalse(Path(result["paths"]["report"]).exists())
            self.assertFalse(Path(result["paths"]["csv"]).exists())

    def test_release_zip_is_one_self_contained_blender_addon(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = build_package(Path(directory) / "Art_Pipeline_Toolkit_Blender.zip")
            with ZipFile(output) as archive:
                names = set(archive.namelist())
                archive.extractall(Path(directory) / "installed")

            roots = {name.split("/", 1)[0] for name in names}
            self.assertEqual(roots, {"art_pipeline_toolkit"})
            self.assertIn("art_pipeline_toolkit/__init__.py", names)
            self.assertIn(
                "art_pipeline_toolkit/_runtime/shared/contracts.py",
                names,
            )
            self.assertIn(
                "art_pipeline_toolkit/_runtime/blender_addon/pipeline_export.py",
                names,
            )
            self.assertIn(
                "art_pipeline_toolkit/_runtime/ue5/Python/report_bridge.py",
                names,
            )
            self.assertIn("art_pipeline_toolkit/operators/validate_asset.py", names)
            self.assertIn("art_pipeline_toolkit/operators/fix_asset.py", names)
            self.assertIn("art_pipeline_toolkit/operators/explain_asset.py", names)
            self.assertIn("art_pipeline_toolkit/operators/export_asset.py", names)
            self.assertIn("art_pipeline_toolkit/rules/mesh_rules.py", names)
            self.assertIn(
                "art_pipeline_toolkit/_runtime/ai_tools/deepseek_responses.py",
                names,
            )
            self.assertIn(
                "art_pipeline_toolkit/_runtime/ai_tools/prompts/issue_explanation.txt",
                names,
            )
            self.assertFalse(any("/integration/" in name for name in names))
            self.assertFalse(any(name.endswith(".pyc") for name in names))
            self.assertFalse(any(name.startswith("art_pipeline_toolkit/DccTool") for name in names))

            installed_root = Path(directory) / "installed"
            clean_env = environ.copy()
            clean_env.pop("PYTHONPATH", None)
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import art_pipeline_toolkit.operators.explain_asset; "
                    "import ai_tools.deepseek_responses; print('ok')",
                ],
                cwd=installed_root,
                env=clean_env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(result.stdout.strip(), "ok")


if __name__ == "__main__":
    unittest.main()
