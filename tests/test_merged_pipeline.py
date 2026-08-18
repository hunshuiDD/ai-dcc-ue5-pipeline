from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from blender_addon.art_pipeline_toolkit.integration.legacy import (  # noqa: E402
    preflight_issues,
    write_shared_artifacts,
)
from shared.contracts import read_json, validate_metadata, validate_report  # noqa: E402
from DccTool.dcc_export_tool.adapters.base import (  # noqa: E402
    FORMAT_FBX,
    SceneObject,
)
from DccTool.dcc_export_tool.core import load_default_config, pipeline  # noqa: E402


class _Adapter:
    def __init__(self, objects: list[SceneObject], scene_file: str = "scene.blend") -> None:
        self.objects = objects
        self.scene_file = scene_file
        self.export_calls = 0

    def get_host_name(self) -> str:
        return "mock"

    def get_host_version(self) -> str:
        return "1.0"

    def get_current_user(self) -> str:
        return "tester"

    def get_selected_objects(self) -> list[SceneObject]:
        return list(self.objects)

    def get_all_objects(self) -> list[SceneObject]:
        return list(self.objects)

    def get_object_transform(self, obj: SceneObject) -> dict:
        return {
            "scale": obj.native.get("scale", (1.0, 1.0, 1.0)),
            "rotation": (0.0, 0.0, 0.0),
            "position": (0.0, 0.0, 0.0),
        }

    def get_skeleton_roots(self, objs: list[SceneObject]) -> list[SceneObject]:
        return [obj for obj in objs if obj.obj_type == "armature"]

    def get_bones(self, root: SceneObject) -> list[SceneObject]:
        return list(root.native.get("bones", []))

    def get_materials(self, obj: SceneObject) -> list:
        return list(obj.native.get("materials", []))

    def get_texture_paths(self, material: dict) -> list[str]:
        return list(material.get("textures", []))

    def get_scene_unit_scale(self) -> float:
        return 1.0

    def get_scene_file_path(self) -> str:
        return self.scene_file

    def select_objects(self, objs: list[SceneObject]) -> None:
        del objs

    def capabilities(self) -> set[str]:
        return {FORMAT_FBX}

    def export(self, fmt: str, filepath: str, options: dict) -> bool:
        del fmt, options
        self.export_calls += 1
        Path(filepath).write_text("mock export", encoding="utf-8")
        return True


def _mesh(name: str, triangles: int) -> SceneObject:
    return SceneObject(
        native={
            "name": name,
            "type": "MESH",
            "triangle_count": triangles,
            "material_slots": [object()],
            "uv_layers": [object()],
            "scale": (1.0, 1.0, 1.0),
            "materials": [],
        },
        name=name,
        obj_type="mesh",
    )


def _armature(name: str) -> SceneObject:
    return SceneObject(
        native={"name": name, "type": "ARMATURE", "bones": [], "scale": (1.0, 1.0, 1.0)},
        name=name,
        obj_type="armature",
    )


class MergedPipelineTests(unittest.TestCase):
    def test_preflight_translates_shared_budget_issue_to_legacy_check(self) -> None:
        adapter = _Adapter([_mesh("SM_OverBudget", 60000), _armature("RIG_OverBudget")])
        issues = preflight_issues(adapter, adapter.objects, "SM_OverBudget", load_default_config())

        self.assertIn("mesh.triangles.exceeded", {issue.code for issue in issues})

    def test_pipeline_hook_blocks_and_writes_shared_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = load_default_config()
            config["output"]["root"] = directory
            objects = [_mesh("SM_OverBudget", 60000), _armature("RIG_OverBudget")]
            adapter = _Adapter(objects)

            report = pipeline.run_export(
                adapter,
                config,
                "SM_OverBudget",
                [FORMAT_FBX],
                preflight_hook=preflight_issues,
                report_hook=write_shared_artifacts,
            )

            self.assertTrue(report.blocked)
            self.assertFalse(report.success)
            self.assertEqual(adapter.export_calls, 0)
            self.assertTrue(report.metadata_path)
            self.assertTrue(report.validation_report_path)
            metadata = read_json(report.metadata_path)
            validation_report = read_json(report.validation_report_path)
            self.assertEqual(validate_metadata(metadata), [])
            self.assertEqual(validate_report(validation_report), [])
            self.assertTrue(Path(report.metadata_path).name.startswith("SM_OverBudget_and_2_objects"))
            self.assertTrue(Path(report.validation_report_path).name.startswith("SM_OverBudget_and_2_objects"))
            self.assertFalse(validation_report["passed"])
            self.assertIn(
                "mesh.triangles.exceeded",
                {issue["rule_id"] for issue in validation_report["issues"]},
            )
            self.assertTrue(Path(report.validation_report_csv_path).is_file())


if __name__ == "__main__":
    unittest.main()
