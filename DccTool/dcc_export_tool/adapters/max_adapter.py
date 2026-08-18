# -*- coding: utf-8 -*-
"""3ds Max 适配器：用 pymxs 实现 DCCAdapter（面向 3ds Max 2024-2026）。

本模块仅在 3ds Max 环境中被 factory 导入，故可在顶部直接 import pymxs。
导出统一用 exportFile + noPrompt，由文件扩展名自动匹配导出器；
USD 走 Autodesk USD for 3ds Max 插件提供的 USDExporter（缺失则提示）。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

from pymxs import runtime as rt  # type: ignore

from .base import (
    DCCAdapter, SceneObject, UnsupportedFormatError,
    FORMAT_FBX, FORMAT_OBJ, FORMAT_GLTF, FORMAT_USD,
)


class MaxAdapter(DCCAdapter):

    def get_host_name(self) -> str:
        return "max"

    def get_host_version(self) -> str:
        try:
            # maxVersion() 返回数组，首元素为内部版本号
            return "3ds Max build {}".format(rt.maxVersion()[0])
        except Exception:
            return "3ds Max"

    # ---- 类型判定 ----
    def _is_bone(self, node) -> bool:
        """判断节点是否为骨骼（普通骨骼或 Biped）。"""
        try:
            if rt.isKindOf(node, rt.BoneGeometry):
                return True
            cls = str(rt.classOf(node))
            return "Biped" in cls or "Bone" in cls
        except Exception:
            return False

    def _norm_type(self, node) -> str:
        if self._is_bone(node):
            return "bone"
        try:
            if rt.superClassOf(node) == rt.GeometryClass:
                return "mesh"
        except Exception:
            pass
        return "other"

    def _wrap(self, node) -> SceneObject:
        return SceneObject(native=node, name=str(node.name), obj_type=self._norm_type(node))

    # ---- 查询 ----
    def get_selected_objects(self) -> List[SceneObject]:
        return [self._wrap(n) for n in rt.selection]

    def get_all_objects(self) -> List[SceneObject]:
        return [self._wrap(n) for n in rt.objects]

    def get_object_transform(self, obj: SceneObject) -> Dict[str, Any]:
        node = obj.native
        scale = node.scale          # Point3
        euler = rt.quatToEuler(node.rotation)  # 角度
        pos = node.position
        return {
            "scale": (float(scale.x), float(scale.y), float(scale.z)),
            "rotation": (float(euler.x), float(euler.y), float(euler.z)),
            "position": (float(pos.x), float(pos.y), float(pos.z)),
        }

    def get_skeleton_roots(self, objs: List[SceneObject]) -> List[SceneObject]:
        roots = []
        for o in objs:
            if not self._is_bone(o.native):
                continue
            parent = o.native.parent
            # 父节点不存在或父节点不是骨骼 → 视为根骨骼
            if parent is None or not self._valid(parent) or not self._is_bone(parent):
                roots.append(o)
        return roots

    def _valid(self, node) -> bool:
        try:
            return bool(rt.isValidNode(node))
        except Exception:
            return node is not None

    def get_bones(self, root: SceneObject) -> List[SceneObject]:
        acc: List[SceneObject] = [root]  # 含根骨骼自身
        self._gather_bones(root.native, acc)
        return acc

    def _gather_bones(self, node, acc: List[SceneObject]) -> None:
        for child in node.children:
            if self._is_bone(child):
                acc.append(self._wrap(child))
            self._gather_bones(child, acc)

    def get_materials(self, obj: SceneObject) -> List[Any]:
        mtl = obj.native.material
        # multi/sub-object 等复合材质交由 getClassInstances(target=) 递归查找贴图
        return [mtl] if self._valid_mtl(mtl) else []

    def _valid_mtl(self, mtl) -> bool:
        try:
            return mtl is not None and mtl != rt.undefined
        except Exception:
            return mtl is not None

    def get_texture_paths(self, material: Any) -> List[str]:
        paths: List[str] = []
        try:
            # target= 限定只查该材质（含子材质/子贴图）所引用的位图
            bmps = rt.getClassInstances(rt.Bitmaptexture, target=material)
            for b in bmps:
                fn = b.filename
                if fn:
                    paths.append(str(fn))
        except Exception:
            pass
        return paths

    def get_scene_unit_scale(self) -> float:
        try:
            spm = rt.units.decodeValue("1.0m")  # 1 米等于多少系统单位
            return 1.0 / spm if spm else 1.0
        except Exception:
            return 1.0

    def get_scene_file_path(self) -> Optional[str]:
        name = str(rt.maxFileName) if rt.maxFileName else ""
        if not name:
            return None
        return str(rt.maxFilePath) + name

    # ---- 导出 ----
    def select_objects(self, objs: List[SceneObject]) -> None:
        rt.clearSelection()
        arr = rt.Array()
        for o in objs:
            rt.append(arr, o.native)
        rt.select(arr)

    def capabilities(self) -> Set[str]:
        # FBX / OBJ / glTF 在 Max 2024-2026 为内置导出器
        caps: Set[str] = {FORMAT_FBX, FORMAT_OBJ, FORMAT_GLTF}
        # USD 需 Autodesk USD for 3ds Max 插件，存在 USDExporter 即可用
        if hasattr(rt, "USDExporter"):
            caps.add(FORMAT_USD)
        return caps

    def export(self, fmt: str, filepath: str, options: Dict[str, Any]) -> bool:
        sel_only = bool(options.get("selected_only", True))

        if fmt == FORMAT_USD:
            return self._export_usd(filepath, sel_only)

        if fmt == FORMAT_FBX:
            self._apply_fbx_params(options)

        # FBX / OBJ / glTF：用 noPrompt + 扩展名匹配导出器
        ok = rt.exportFile(filepath, rt.Name("noPrompt"), selectedOnly=sel_only)
        # exportFile 失败返回 False/undefined（常见于缺少对应导出插件）
        if not ok:
            raise UnsupportedFormatError(
                "导出 {} 失败，可能缺少对应导出器：{}".format(fmt.upper(), filepath))
        return True

    def _apply_fbx_params(self, options: Dict[str, Any]) -> None:
        """设置常用 FBX 导出参数（容错，单项失败不影响整体）。"""
        def _set(name, value):
            try:
                rt.FBXExporterSetParam(rt.Name(name), value)
            except Exception:
                pass
        _set("SmoothingGroups", bool(options.get("smoothing_groups", True)))
        _set("TangentSpaceExport", bool(options.get("tangents", True)))
        _set("EmbedTextures", bool(options.get("embed_textures", False)))
        up = options.get("up_axis", "Y")
        _set("AxisConversionMethod", "None")
        try:
            rt.FBXExporterSetParam(rt.Name("UpAxis"), up)
        except Exception:
            pass

    def _export_usd(self, filepath: str, sel_only: bool) -> bool:
        if not hasattr(rt, "USDExporter"):
            raise UnsupportedFormatError("未安装 Autodesk USD for 3ds Max 插件，无法导出 USD。")
        try:
            content = rt.Name("selected") if sel_only else rt.Name("all")
            rt.USDExporter.ExportFile(filepath, contentSource=content)
            return True
        except Exception as e:
            raise UnsupportedFormatError("USD 导出失败：{}".format(e))
