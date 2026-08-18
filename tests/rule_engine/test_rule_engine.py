from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from blender_addon.art_pipeline_toolkit.core.rule_engine import run_rules  # noqa: E402


class RuleEngineTests(unittest.TestCase):
    def test_invalid_mesh_is_reported(self) -> None:
        metadata = {
            "schema_version": 1,
            "asset_name": "SM_Test",
            "asset_type": "static_mesh",
            "source_file": "test.blend",
            "export_file": "test.fbx",
            "objects": [
                {
                    "name": "SM_Test",
                    "type": "MESH",
                    "triangles": 60000,
                    "material_slots": 8,
                }
            ],
            "validation": {},
        }
        config = json.loads(
            (ROOT / "blender_addon/art_pipeline_toolkit/config/default_rules.json").read_text(
                encoding="utf-8"
            )
        )
        report = run_rules(metadata, config)
        rule_ids = {issue["rule_id"] for issue in report["issues"]}
        self.assertIn("mesh.triangles.exceeded", rule_ids)
        self.assertFalse(report["passed"])


if __name__ == "__main__":
    unittest.main()
