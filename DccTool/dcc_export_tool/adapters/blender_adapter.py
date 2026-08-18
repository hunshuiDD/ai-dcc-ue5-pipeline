# -*- coding: utf-8 -*-
"""Blender 适配器：用 bpy 实现 DCCAdapter（面向 Blender 4.x）。

本模块仅在 Blender 环境中被 factory 导入，故可在顶部直接 import bpy。
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Set

import bpy  # type: ignore

from .base import (
    DCCAdapter, SceneObject, UnsupportedFormatError,
    FORMAT_FBX, FORMAT_OBJ, FORMAT_GLTF, FORMAT_USD,
)


# 归一化 Blender 对象类型 → 工具内部类型
def _norm_type(bobj) -> str:
    t = bobj.type
    if t == "MESH":
        return "mesh"
    if t == "ARMATURE":
        return "armature"
    return "other"


class BlenderAdapter(DCCAdapter):

    def get_host_name(self) -> str:
        return "blender"

    def get_host_version(self) -> str:
        return ".".join(str(v) for v in bpy.app.version)

    # ---- 查询 ----
    def get_selected_objects(self) -> List[SceneObject]:
        return [self._wrap(o) for o in bpy.context.selected_objects]

    def get_all_objects(self) -> List[SceneObject]:
        return [self._wrap(o) for o in bpy.context.scene.objects]

    def _wrap(self, bobj) -> SceneObject:
        return SceneObject(native=bobj, name=bobj.name, obj_type=_norm_type(bobj))

    def get_object_transform(self, obj: SceneObject) -> Dict[str, Any]:
        b = obj.native
        return {
            "scale": tuple(b.scale),
            # rotation_euler 为弧度，转角度便于判断是否冻结
            "rotation": tuple(math.degrees(a) for a in b.rotation_euler),
            "position": tuple(b.location),
        }

    def get_skeleton_roots(self, objs: List[SceneObject]) -> List[SceneObject]:
        # Blender 中 Armature 对象即骨架根
        return [o for o in objs if o.obj_type == "armature"]

    def get_bones(self, root: SceneObject) -> List[SceneObject]:
        bones = []
        arm = root.native.data  # Armature 数据块
        for bone in arm.bones:
            bones.append(SceneObject(native=bone, name=bone.name, obj_type="bone"))
        return bones

    def get_materials(self, obj: SceneObject) -> List[Any]:
        b = obj.native
        data = getattr(b, "data", None)
        if data is None or not hasattr(data, "materials"):
            return []
        return [m for m in data.materials if m is not None]

    def get_texture_paths(self, material: Any) -> List[str]:
        paths = []
        if not material.use_nodes or material.node_tree is None:
            return paths
        for node in material.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image is not None:
                raw = node.image.filepath
                if raw:
                    # 转为绝对路径（处理 // 相对前缀）
                    paths.append(bpy.path.abspath(raw))
        return paths

    def get_scene_unit_scale(self) -> float:
        return float(bpy.context.scene.unit_settings.scale_length)

    def get_scene_file_path(self) -> Optional[str]:
        return bpy.data.filepath or None

    # ---- 导出 ----
    def select_objects(self, objs: List[SceneObject]) -> None:
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            try:
                o.native.select_set(True)
            except Exception:
                pass
        if objs:
            bpy.context.view_layer.objects.active = objs[0].native

    def capabilities(self) -> Set[str]:
        caps: Set[str] = set()
        # 探测各导出算子是否存在（对应内置导出插件是否启用）
        if hasattr(bpy.ops.export_scene, "fbx"):
            caps.add(FORMAT_FBX)
        if hasattr(bpy.ops.export_scene, "gltf"):
            caps.add(FORMAT_GLTF)
        if hasattr(bpy.ops.wm, "obj_export"):
            caps.add(FORMAT_OBJ)
        if hasattr(bpy.ops.wm, "usd_export"):
            caps.add(FORMAT_USD)
        return caps

    def export(self, fmt: str, filepath: str, options: Dict[str, Any]) -> bool:
        sel_only = bool(options.get("selected_only", True))

        if fmt == FORMAT_FBX:
            bpy.ops.export_scene.fbx(
                filepath=filepath,
                use_selection=sel_only,
                add_leaf_bones=False,
                bake_space_transform=True,
            )
            return True

        if fmt == FORMAT_OBJ:
            # Blender 4.x 使用新的 wm.obj_export 算子
            if not hasattr(bpy.ops.wm, "obj_export"):
                raise UnsupportedFormatError("当前 Blender 缺少 OBJ 导出算子。")
            bpy.ops.wm.obj_export(
                filepath=filepath,
                export_selected_objects=sel_only,
            )
            return True

        if fmt == FORMAT_GLTF:
            binary = bool(options.get("binary", True))
            bpy.ops.export_scene.gltf(
                filepath=filepath,
                use_selection=sel_only,
                export_format="GLB" if binary else "GLTF_SEPARATE",
            )
            return True

        if fmt == FORMAT_USD:
            if not hasattr(bpy.ops.wm, "usd_export"):
                raise UnsupportedFormatError("当前 Blender 缺少 USD 导出算子。")
            bpy.ops.wm.usd_export(
                filepath=filepath,
                selected_objects_only=sel_only,
            )
            return True

        raise UnsupportedFormatError("未知导出格式：{}".format(fmt))
