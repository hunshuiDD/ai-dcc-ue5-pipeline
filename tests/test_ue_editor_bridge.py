from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ue5.Python.editor_bridge import (  # noqa: E402
    discover_exports,
    ai_explain_report,
    generate_repair_plan,
    import_ready_assets,
    initialize,
    open_reports,
)


class _FakeTask:
    def __init__(self) -> None:
        self.filename = ""
        self.destination_path = ""
        self.destination_name = ""
        self.replace_existing = False
        self.automated = False
        self.save = False
        self.imported_object_paths: list[str] = []


class _FakeAssetTools:
    def import_asset_tasks(self, tasks: list[_FakeTask]) -> None:
        for task in tasks:
            task.imported_object_paths = [
                f"{task.destination_path}/{task.destination_name}"
            ]


class _FakeAssetToolsHelpers:
    @staticmethod
    def get_asset_tools() -> _FakeAssetTools:
        return _FakeAssetTools()


class _FakeUnreal:
    AssetImportTask = _FakeTask
    AssetToolsHelpers = _FakeAssetToolsHelpers


class UEEditorBridgeTests(unittest.TestCase):
    def test_initialize_returns_widget_fields(self) -> None:
        result = initialize()
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "Ready")

    def test_discovery_uses_current_blender_output_layout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            asset_root = root / "SM_Crate"
            asset_root.joinpath("fbx").mkdir(parents=True)
            asset_root.joinpath("fbx", "SM_Crate.fbx").write_bytes(b"fbx")
            asset_root.joinpath("SM_Crate.metadata.json").write_text(
                "{}", encoding="utf-8"
            )

            result = discover_exports(root)

            self.assertTrue(result["ok"])
            self.assertEqual(result["ready_count"], 1)
            self.assertEqual(result["blocked_count"], 0)
            self.assertIn("[READY] SM_Crate.fbx", result["result_text"])

    def test_import_ready_assets_returns_imported_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            asset_root = root / "SM_Crate"
            asset_root.joinpath("fbx").mkdir(parents=True)
            asset_root.joinpath("fbx", "SM_Crate.fbx").write_bytes(b"fbx")
            asset_root.joinpath("SM_Crate.metadata.json").write_text(
                "{}", encoding="utf-8"
            )

            result = import_ready_assets(root, "/Game/Test", _FakeUnreal)

            self.assertTrue(result["ok"])
            self.assertEqual(result["imported_count"], 1)
            self.assertEqual(result["imported_paths"], ["/Game/Test/SM_Crate"])

    def test_open_report_and_repair_plan_return_scrollable_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report_path = root / "SM_HeroGate.validation_report.json"
            shutil.copyfile(
                ROOT / "examples/invalid_asset/validation_report.json", report_path
            )
            before = sorted(path.name for path in root.iterdir())

            opened = open_reports(root)
            planned = generate_repair_plan(root)

            self.assertTrue(opened["ok"])
            self.assertEqual(opened["report_count"], 1)
            self.assertIn("Asset: SM_HeroGate", opened["result_text"])
            self.assertIn("mesh.triangles.exceeded", opened["result_text"])
            self.assertEqual(planned["plan_count"], 3)
            self.assertIn("75000 -> 20000", planned["result_text"])
            self.assertEqual(before, sorted(path.name for path in root.iterdir()))

    def test_ai_explain_report_requires_one_report_and_does_not_write_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report_path = root / "SM_HeroGate.validation_report.json"
            shutil.copyfile(ROOT / "examples/invalid_asset/validation_report.json", report_path)
            before = report_path.read_text(encoding="utf-8")

            with patch(
                "ai_tools.deepseek_responses.explain_with_deepseek",
                return_value="只读 AI 解释",
            ):
                result = ai_explain_report(root)

            self.assertTrue(result["ok"])
            self.assertEqual(result["status"], "Completed")
            self.assertEqual(result["result_text"], "只读 AI 解释")
            self.assertEqual(before, report_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
