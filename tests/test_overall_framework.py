from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_tools.explain_report import build_explanation_prompt, explain_report  # noqa: E402
from ai_tools.generate_manual import build_manual  # noqa: E402
from blender_addon.pipeline_export import build_object_metadata, write_export_bundle  # noqa: E402
from shared.contracts import (  # noqa: E402
    make_issue,
    make_metadata,
    make_report,
    read_json,
    validate_metadata,
    validate_report,
)
from ue5.Python.fix_assets import apply_texture_fixes, plan_texture_fixes  # noqa: E402
from ue5.Python.import_assets import discover_export_pairs, import_asset_tasks  # noqa: E402
from ue5.Python.report_bridge import report_to_csv, save_report  # noqa: E402
from ue5.Python.scan_assets import build_import_report  # noqa: E402


class OverallFrameworkTests(unittest.TestCase):
    def test_examples_and_schemas_are_valid_json(self) -> None:
        valid_metadata = read_json(ROOT / "examples/valid_asset/asset_metadata.json")
        invalid_metadata = read_json(ROOT / "examples/invalid_asset/asset_metadata.json")
        valid_report = read_json(ROOT / "examples/valid_asset/validation_report.json")
        invalid_report = read_json(ROOT / "examples/invalid_asset/validation_report.json")

        self.assertEqual(validate_metadata(valid_metadata), [])
        self.assertEqual(validate_metadata(invalid_metadata), [])
        self.assertEqual(validate_report(valid_report), [])
        self.assertEqual(validate_report(invalid_report), [])
        for schema_path in (ROOT / "shared/schemas").glob("*.schema.json"):
            with self.subTest(schema=schema_path.name):
                json.loads(schema_path.read_text(encoding="utf-8"))

    def test_contract_rejects_bad_boundary(self) -> None:
        self.assertTrue(validate_metadata({"schema_version": 1}))
        issue = make_issue(
            "mesh.test",
            "error",
            "mesh",
            "Triangle count is above the test limit.",
            current_value=10,
            expected_value=5,
        )
        report = make_report("SM_Test", "test", "desktop", [issue])
        self.assertFalse(report["passed"])
        self.assertEqual(report["summary"]["error"], 1)
        self.assertEqual(validate_report(report), [])

    def test_blender_metadata_bundle_is_host_independent(self) -> None:
        fake = SimpleNamespace(
            name="SM_Crate",
            type="MESH",
            triangle_count=120,
            material_slots=[object(), object()],
            uv_layers=[object()],
            dimensions=(1.0, 2.0, 3.0),
        )
        self.assertEqual(build_object_metadata(fake)["triangles"], 120)
        with tempfile.TemporaryDirectory() as directory:
            result = write_export_bundle(
                directory,
                "FolderOnly",
                "scene.blend",
                "SM_Crate.fbx",
                [fake],
            )
            metadata_path = Path(result["metadata_path"])
            self.assertTrue(metadata_path.is_file())
            self.assertEqual(metadata_path.name, "SM_Crate.metadata.json")
            self.assertEqual(metadata_path.parent, Path(directory))
            self.assertFalse((Path(directory) / "SM_Crate.fbx").exists())
            self.assertEqual(read_json(metadata_path)["asset_name"], "FolderOnly")
            self.assertEqual(validate_metadata(read_json(metadata_path)), [])

    def test_ue_report_pass_and_fail(self) -> None:
        desktop = read_json(ROOT / "shared/configs/desktop.json")
        mobile = read_json(ROOT / "shared/configs/mobile.json")
        valid_metadata = read_json(ROOT / "examples/valid_asset/asset_metadata.json")
        invalid_metadata = read_json(ROOT / "examples/invalid_asset/asset_metadata.json")

        valid_report = build_import_report(valid_metadata, desktop)
        invalid_report = build_import_report(invalid_metadata, mobile)
        self.assertTrue(valid_report["passed"])
        self.assertFalse(invalid_report["passed"])
        self.assertEqual(invalid_report["summary"]["error"], 1)
        self.assertGreaterEqual(invalid_report["summary"]["warning"], 2)
        self.assertEqual(validate_report(valid_report), [])
        self.assertEqual(validate_report(invalid_report), [])

    def test_export_pair_discovery_and_report_bridge(self) -> None:
        metadata = read_json(ROOT / "examples/valid_asset/asset_metadata.json")
        report = build_import_report(metadata, read_json(ROOT / "shared/configs/desktop.json"))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ready_root = root / "ready_asset"
            ready_root.joinpath("fbx").mkdir(parents=True)
            (ready_root / "fbx" / "ready.fbx").write_bytes(b"placeholder")
            (ready_root / "ready.metadata.json").write_text("{}", encoding="utf-8")
            missing_root = root / "missing_asset"
            missing_root.joinpath("fbx").mkdir(parents=True)
            (missing_root / "fbx" / "missing.fbx").write_bytes(b"placeholder")
            pairs = discover_export_pairs(root)
            by_name = {Path(pair["asset_file"]).name: pair for pair in pairs}
            self.assertTrue(by_name["ready.fbx"]["ready"])
            self.assertFalse(by_name["missing.fbx"]["ready"])
            self.assertIn("metadata.missing", by_name["missing.fbx"]["issues"][0]["rule_id"])
            output = root / "report.json"
            save_report(report, output)
            self.assertEqual(validate_report(read_json(output)), [])
            self.assertIn("asset_name,platform,rule_id", report_to_csv(report))

    def test_texture_fix_is_a_plan_and_not_a_silent_write(self) -> None:
        plan = plan_texture_fixes(
            [
                {"name": "T_Normal", "role": "normal", "srgb": True, "compression": "Default"},
                {"name": "T_Color", "role": "color", "srgb": False, "compression": "Default"},
            ]
        )
        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0]["changes"]["compression"]["to"], "Normalmap")
        with self.assertRaises(PermissionError):
            apply_texture_fixes([], plan)

    def test_ai_layer_explains_overall_report_without_host(self) -> None:
        report = read_json(ROOT / "examples/invalid_asset/validation_report.json")
        explanation = explain_report(report)
        prompt = build_explanation_prompt(report)
        manual = build_manual(report, "Pipeline Demo")
        self.assertIn("mesh.triangles.exceeded", explanation)
        self.assertIn("人工", explanation)
        self.assertIn('"issues"', prompt)
        self.assertIn("Pipeline Demo", manual)
        self.assertIn("texture.size.exceeded", manual)

    def test_host_entry_point_does_not_fake_offline_success(self) -> None:
        with self.assertRaises(RuntimeError):
            import_asset_tasks([], unreal_module=None)

    def test_all_python_sources_parse(self) -> None:
        ignored = {"__pycache__"}
        for path in ROOT.rglob("*.py"):
            if any(part in ignored or part.startswith(".tmp-") for part in path.parts):
                continue
            with self.subTest(path=path.relative_to(ROOT)):
                ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


if __name__ == "__main__":
    unittest.main()
