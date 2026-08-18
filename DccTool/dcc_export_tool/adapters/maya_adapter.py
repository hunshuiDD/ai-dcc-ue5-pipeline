# -*- coding: utf-8 -*-
"""Maya 适配器：用 maya.cmds + maya.api.OpenMaya 实现 DCCAdapter（面向 Maya 2022+）。

本模块仅在 Maya 环境中被 factory 导入，故可在顶部直接 import maya.cmds。
导出通过 maya.cmds.file（FBX/OBJ）和 maya.cmds.mayaUSDExport（USD）实现。
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Set

import maya.cmds as cmds  # type: ignore

from .base import (
    DCCAdapter, SceneObject, UnsupportedFormatError,
    FORMAT_FBX, FORMAT_OBJ, FORMAT_USD,
)


class MayaAdapter(DCCAdapter):

    def get_host_name(self) -> str:
        return "maya"

    def get_host_version(self) -> str:
        try:
            return "Maya {}".format(cmds.about(version=True))
        except Exception:
            return "Maya"

    # ---- 类型判定 ----
    def _norm_type(self, node: str) -> str:
        """判断 Maya 节点类型，归一化为 bone/mesh/other。"""
        try:
            ntype = cmds.nodeType(node)
        except Exception:
            return "other"
        if ntype == "joint":
            return "bone"
        # 检查是否为 mesh 的 transform（Maya 中 mesh 作为 transform 的 shape 存在）
        shapes = cmds.listRelatives(node, shapes=True, type="mesh", noIntermediate=True) or []
        if shapes:
            return "mesh"
        return "other"

    def _wrap(self, node: str) -> SceneObject:
        return SceneObject(native=node, name=str(node), obj_type=self._norm_type(node))

    # ---- 查询 ----
    def get_selected_objects(self) -> List[SceneObject]:
        return [self._wrap(n) for n in (cmds.ls(selection=True, long=True) or [])]

    def get_all_objects(self) -> List[SceneObject]:
        # 获取所有顶层 transform，再展开所有层级
        transforms = cmds.ls(type="transform", long=True) or []
        return [self._wrap(t) for t in transforms]

    def get_object_transform(self, obj: SceneObject) -> Dict[str, Any]:
        node = obj.native
        scale = cmds.xform(node, query=True, scale=True, worldSpace=True)
        rotation = cmds.xform(node, query=True, rotation=True, worldSpace=True)
        position = cmds.xform(node, query=True, translation=True, worldSpace=True)
        return {
            "scale": tuple(float(s) for s in scale),
            "rotation": tuple(float(r) for r in rotation),
            "position": tuple(float(p) for p in position),
        }

    def get_skeleton_roots(self, objs: List[SceneObject]) -> List[SceneObject]:
        """找出骨骼根节点：类型为 joint 且父节点不存在或父节点不是 joint。"""
        roots = []
        for o in objs:
            if o.obj_type != "bone":
                continue
            parent = cmds.listRelatives(o.native, parent=True, fullPath=True)
            if not parent:
                roots.append(o)
                continue
            # 父节点存在，检查是否是 joint
            try:
                if cmds.nodeType(parent[0]) != "joint":
                    roots.append(o)
            except Exception:
                roots.append(o)
        return roots

    def get_bones(self, root: SceneObject) -> List[SceneObject]:
        """递归收集根骨骼下的所有骨骼（包含根自身）。"""
        acc: List[SceneObject] = [root]
        self._gather_bones(root.native, acc)
        return acc

    def _gather_bones(self, node: str, acc: List[SceneObject]) -> None:
        children = cmds.listRelatives(node, children=True, fullPath=True, type="joint") or []
        for child in children:
            acc.append(self._wrap(child))
            self._gather_bones(child, acc)

    def get_materials(self, obj: SceneObject) -> List[Any]:
        """返回物体关联的材质（shadingEngine 中上游连接的材质节点）。"""
        materials = []
        # 获取 shape → shadingEngine 连接
        shapes = cmds.listRelatives(obj.native, shapes=True, noIntermediate=True) or []
        for shape in shapes:
            sgs = cmds.listConnections(shape, type="shadingEngine") or []
            for sg in set(sgs):  # 去重
                # shadingEngine.surfaceShader → 材质节点
                mats = cmds.listConnections(
                    sg + ".surfaceShader", source=True, destination=False) or []
                for m in mats:
                    if m not in materials:
                        materials.append(m)
        return materials

    def get_texture_paths(self, material: Any) -> List[str]:
        """返回材质引用的贴图文件路径列表。"""
        paths: List[str] = []
        # 从材质递归查找所有 file 节点
        file_nodes = cmds.listConnections(material, type="file") or []
        # 同时查找中间节点（如 place2dTexture 等）
        all_related = cmds.listHistory(material, type="file") or []
        for fn in set(file_nodes + all_related):
            try:
                ft = cmds.getAttr(fn + ".fileTextureName")
                if ft:
                    # 转为绝对路径
                    resolved = ft
                    ws_node = cmds.workspace(fileRuleEntry="Images")
                    if ws_node:
                        workspace_dir = cmds.workspace(query=True, rootDirectory=True)
                        resolved = os.path.join(
                            workspace_dir, ws_node, os.path.basename(ft))
                    paths.append(resolved if os.path.isfile(resolved) else ft)
            except Exception:
                pass
        return paths

    def get_scene_unit_scale(self) -> float:
        """返回场景单位缩放系数（以米为参考）。

        Maya 中 1 线性单位 = 1cm（默认），即 0.01m；
        返回当前单位对应的米数。
        """
        unit = cmds.currentUnit(query=True, linear=True)  # 如 "cm", "m", "ft"
        try:
            # 用 maya.api.OpenMaya 做精确换算
            import maya.api.OpenMaya as om  # type: ignore
            target_unit = _linear_to_mdistance_unit(unit)
            return float(om.MDistance(1.0, target_unit).asMeters())
        except Exception:
            pass
        # 降级：硬编码常见单位换算
        known = {"mm": 0.001, "cm": 0.01, "m": 1.0, "km": 1000.0,
                 "in": 0.0254, "ft": 0.3048, "yd": 0.9144}
        return known.get(unit, 0.01)

    def get_scene_file_path(self) -> Optional[str]:
        path = cmds.file(query=True, sceneName=True)
        return str(path) if path else None

    # ---- 导出 ----
    def select_objects(self, objs: List[SceneObject]) -> None:
        cmds.select([o.native for o in objs], replace=True)

    def capabilities(self) -> Set[str]:
        caps: Set[str] = {FORMAT_FBX, FORMAT_OBJ}
        # 检查 USD 插件是否已加载
        if cmds.pluginInfo("mayaUSDExport", query=True, loaded=True):
            caps.add(FORMAT_USD)
        return caps

    def export(self, fmt: str, filepath: str, options: Dict[str, Any]) -> bool:
        sel_only = bool(options.get("selected_only", True))

        if fmt == FORMAT_FBX:
            return self._export_fbx(filepath, sel_only)

        if fmt == FORMAT_OBJ:
            return self._export_obj(filepath, sel_only)

        if fmt == FORMAT_USD:
            return self._export_usd(filepath, sel_only)

        raise UnsupportedFormatError("未知导出格式：{}".format(fmt))

    def _export_fbx(self, filepath: str, sel_only: bool) -> bool:
        """通过 file 命令导出 FBX（Maya 内置 FBX 导出器）。"""
        try:
            # 构建导出参数字符串（FBX 导出器通过 MEL/options 字符串控制）
            opts = [
                'FileVersion="FBX202000"',
            ]
            cmds.file(filepath, force=True, options=";".join(opts),
                      type="FBX export", exportSelected=sel_only,
                      preserveReferences=True)
            return True
        except Exception as e:
            raise UnsupportedFormatError("FBX 导出失败：{}".format(e))

    def _export_obj(self, filepath: str, sel_only: bool) -> bool:
        """通过 file 命令导出 OBJ。"""
        try:
            if sel_only:
                cmds.file(filepath, force=True, type="OBJexport",
                          exportSelected=True, options="groups=1;ptgroups=1;materials=1;smoothing=1;normals=1")
            else:
                cmds.file(filepath, force=True, type="OBJexport",
                          exportSelected=False, options="groups=1;ptgroups=1;materials=1;smoothing=1;normals=1")
            return True
        except Exception as e:
            raise UnsupportedFormatError("OBJ 导出失败：{}".format(e))

    def _export_usd(self, filepath: str, sel_only: bool) -> bool:
        """通过 mayaUSDExport 命令导出 USD。"""
        if not cmds.pluginInfo("mayaUSDExport", query=True, loaded=True):
            raise UnsupportedFormatError("未加载 mayaUSDExport 插件，无法导出 USD。")
        try:
            kwargs: Dict[str, Any] = {
                "file": filepath,
                "defaultUSDFormat": "usdc",
                "exportDisplayColor": True,
                "exportMaterials": True,
            }
            if sel_only:
                kwargs["selection"] = True
            cmds.mayaUSDExport(**kwargs)
            return True
        except Exception as e:
            raise UnsupportedFormatError("USD 导出失败：{}".format(e))


def _linear_to_mdistance_unit(unit_str: str) -> Any:
    """将 Maya 线性单位字符串转为 OpenMaya MDistance 单位枚举。"""
    import maya.api.OpenMaya as om  # type: ignore
    mapping = {
        "mm": om.MDistance.Unit.kMillimeter,
        "cm": om.MDistance.Unit.kCentimeter,
        "m": om.MDistance.Unit.kMeter,
        "km": om.MDistance.Unit.kKilometer,
        "in": om.MDistance.Unit.kInch,
        "ft": om.MDistance.Unit.kFoot,
        "yd": om.MDistance.Unit.kYard,
    }
    return mapping.get(unit_str, om.MDistance.Unit.kCentimeter)
