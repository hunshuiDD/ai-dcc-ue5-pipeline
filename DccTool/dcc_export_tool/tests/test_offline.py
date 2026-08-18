# -*- coding: utf-8 -*-
"""离线单测：用 MockAdapter 在纯 Python 环境验证 core 层逻辑。

无需 3ds Max / Blender，直接运行：
    python tests/test_offline.py
覆盖：命名错误/贴图缺失/缩放非 1 触发 error 并阻断导出；干净场景成功导出并生成日志。
"""

import os
import sys
import tempfile
from typing import Any, Dict, List, Set

# 让脚本可独立运行：把包父目录加入 sys.path
_THIS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_THIS))

from dcc_export_tool.adapters.base import (  # noqa: E402
    DCCAdapter, SceneObject,
    FORMAT_FBX, FORMAT_OBJ, FORMAT_GLTF, FORMAT_USD,
)
from dcc_export_tool.core import load_default_config, pipeline  # noqa: E402


class MockAdapter(DCCAdapter):
    """内存假适配器：native 用 dict 携带变换/材质/贴图信息。"""

    def __init__(self, objects: List[SceneObject]):
        self._objects = objects

    def get_host_name(self): return "mock"
    def get_host_version(self): return "1.0"
    def get_selected_objects(self): return list(self._objects)
    def get_all_objects(self): return list(self._objects)

    def get_object_transform(self, obj):
        n = obj.native
        return {
            "scale": n.get("scale", (1.0, 1.0, 1.0)),
            "rotation": n.get("rotation", (0.0, 0.0, 0.0)),
            "position": (0.0, 0.0, 0.0),
        }

    def get_skeleton_roots(self, objs):
        return [o for o in objs if o.obj_type == "armature"]

    def get_bones(self, root):
        return root.native.get("bones", [])

    def get_materials(self, obj):
        return obj.native.get("materials", [])

    def get_texture_paths(self, material):
        return material.get("textures", [])

    def get_scene_unit_scale(self): return 1.0
    def get_scene_file_path(self): return "C:/scenes/mock.scene"

    def select_objects(self, objs): pass

    def capabilities(self) -> Set[str]:
        return {FORMAT_FBX, FORMAT_OBJ, FORMAT_GLTF, FORMAT_USD}

    def export(self, fmt: str, filepath: str, options: Dict[str, Any]) -> bool:
        # 假导出：写一个占位文件，便于断言输出目录与文件名
        with open(filepath, "w", encoding="utf-8") as f:
            f.write("mock-export {}".format(fmt))
        return True


def _mesh(name, scale=(1.0, 1.0, 1.0), textures=None):
    native = {"scale": scale, "materials": [{"textures": textures or []}]}
    return SceneObject(native=native, name=name, obj_type="mesh")


def _armature(name, scale=(1.0, 1.0, 1.0), bones=None):
    native = {"scale": scale, "bones": bones or []}
    return SceneObject(native=native, name=name, obj_type="armature")


def test_blocked_by_errors(tmp):
    """命名非法字符 + 贴图缺失 + 根骨骼缩放非 1 → 应被阻断。"""
    config = load_default_config()
    config["output"]["root"] = tmp

    missing_tex = os.path.join(tmp, "not_exist.png")
    objs = [
        _mesh("bad name!", textures=[missing_tex]),     # 非法字符(空格/!) + 缺失贴图
        _armature("Root", scale=(2.0, 2.0, 2.0)),        # 根骨骼缩放非 1
    ]
    adapter = MockAdapter(objs)
    report = pipeline.run_export(adapter, config, "Hero", [FORMAT_FBX])

    assert report.blocked is True, "应因 error 被阻断"
    assert report.success is False
    codes = {c.code for c in report.errors}
    assert "naming.illegal_char" in codes, codes
    assert "texture.missing" in codes, codes
    assert "skeleton.non_unit_scale" in codes, codes
    # 阻断时不应产生导出文件
    assert not report.export_items
    # 但应写出日志
    log_dir = os.path.join(tmp, "Hero", "_logs")
    assert os.path.isdir(log_dir) and os.listdir(log_dir), "应生成日志"
    print("[OK] test_blocked_by_errors")


def test_clean_export(tmp):
    """干净场景：命名规范、贴图存在、缩放为 1 → 多格式成功导出。"""
    config = load_default_config()
    config["output"]["root"] = tmp
    # 放宽前缀为警告即可（默认已是 warning），关闭 2 的幂等无关项不影响

    tex = os.path.join(tmp, "Hero_diffuse.png")
    with open(tex, "w", encoding="utf-8") as f:
        f.write("fake")

    objs = [
        _mesh("SM_Hero", textures=[tex]),
        _armature("RIG_Hero", bones=[
            SceneObject(native={}, name="bone_root", obj_type="bone"),
        ]),
    ]
    adapter = MockAdapter(objs)
    fmts = [FORMAT_FBX, FORMAT_OBJ, FORMAT_GLTF, FORMAT_USD]
    report = pipeline.run_export(adapter, config, "Hero", fmts)

    assert report.blocked is False, [c.message for c in report.errors]
    assert report.success is True
    assert len(report.export_items) == 4
    # 校验各格式文件确实落盘且目录结构正确
    expected_stem = "SM_Hero_and_2_objects"
    expected_extensions = {
        FORMAT_FBX: ".fbx",
        FORMAT_OBJ: ".obj",
        FORMAT_GLTF: ".glb",
        FORMAT_USD: ".usd",
    }
    for item in report.export_items:
        assert os.path.isfile(item.filepath), item.filepath
        assert os.sep + "Hero" + os.sep in item.filepath
        assert item.filepath.endswith(expected_stem + expected_extensions[item.fmt]), item.filepath
    # glTF 默认 binary → .glb
    glb = [i for i in report.export_items if i.fmt == FORMAT_GLTF][0]
    assert glb.filepath.endswith(".glb"), glb.filepath
    print("[OK] test_clean_export")


def test_empty_selection_is_blocked(tmp):
    """Empty selections must fail before any adapter exporter is called."""
    config = load_default_config()
    config["output"]["root"] = tmp
    report = pipeline.run_export(MockAdapter([]), config, "Empty", [FORMAT_FBX])

    assert report.blocked is True
    assert report.success is False
    assert {c.code for c in report.errors} == {"selection.empty"}
    assert not report.export_items
    print("[OK] test_empty_selection_is_blocked")


def main():
    with tempfile.TemporaryDirectory() as tmp1:
        test_blocked_by_errors(tmp1)
    with tempfile.TemporaryDirectory() as tmp2:
        test_clean_export(tmp2)
    with tempfile.TemporaryDirectory() as tmp3:
        test_empty_selection_is_blocked(tmp3)
    print("\nAll offline tests passed")


if __name__ == "__main__":
    main()
