# -*- coding: utf-8 -*-
"""宿主无关的适配器抽象接口。

所有 core 层逻辑只依赖本文件定义的 DCCAdapter 抽象类，
具体宿主（3ds Max / Blender）各自实现一份子类，从而做到「一套核心、双宿主复用」。
"""

from __future__ import annotations

import abc
from typing import Any, Dict, List, Optional, Set


# 支持的导出格式常量（core 与 UI 统一引用，避免散落的字符串字面量）
FORMAT_FBX = "fbx"
FORMAT_OBJ = "obj"
FORMAT_GLTF = "gltf"  # 含 glTF / GLB，由导出选项 binary 区分
FORMAT_USD = "usd"
ALL_FORMATS = (FORMAT_FBX, FORMAT_OBJ, FORMAT_GLTF, FORMAT_USD)


class UnsupportedFormatError(Exception):
    """当前宿主不支持/缺少对应导出插件时抛出，由 pipeline 转为 error 报告。"""


class SceneObject:
    """对宿主原生对象的轻量包装。

    core 层不直接接触 pymxs / bpy 的原生对象，只通过本包装读取必要信息，
    native 字段保留原生引用供适配器内部导出时使用。
    """

    def __init__(self, native: Any, name: str, obj_type: str):
        self.native = native            # 原生对象引用（pymxs node / bpy object）
        self.name = name                # 对象名
        self.obj_type = obj_type        # 归一化类型：mesh / armature / bone / other


class DCCAdapter(abc.ABC):
    """宿主适配器抽象基类。子类需实现全部抽象方法。"""

    # ---- 宿主信息 ----
    @abc.abstractmethod
    def get_host_name(self) -> str:
        """返回宿主标识：'max' 或 'blender'。"""

    @abc.abstractmethod
    def get_host_version(self) -> str:
        """返回宿主版本字符串，用于日志记录。"""

    # ---- 场景/对象查询 ----
    @abc.abstractmethod
    def get_selected_objects(self) -> List[SceneObject]:
        """返回当前选中的对象列表。"""

    @abc.abstractmethod
    def get_all_objects(self) -> List[SceneObject]:
        """返回场景全部对象列表（用于重名检测等全局检查）。"""

    @abc.abstractmethod
    def get_object_transform(self, obj: SceneObject) -> Dict[str, Any]:
        """返回对象的变换信息字典，至少包含：
        - scale: (x, y, z) 缩放
        - rotation: (x, y, z) 旋转（度）
        - position: (x, y, z) 位置
        供骨骼/网格的「缩放是否为 1、变换是否冻结」检查使用。
        """

    @abc.abstractmethod
    def get_skeleton_roots(self, objs: List[SceneObject]) -> List[SceneObject]:
        """从给定对象集合中提取根骨骼/骨架根节点。"""

    @abc.abstractmethod
    def get_bones(self, root: SceneObject) -> List[SceneObject]:
        """返回某根骨骼下的全部骨骼（含层级）。"""

    @abc.abstractmethod
    def get_materials(self, obj: SceneObject) -> List[Any]:
        """返回对象引用的材质列表（原生材质对象）。"""

    @abc.abstractmethod
    def get_texture_paths(self, material: Any) -> List[str]:
        """返回材质引用的贴图文件路径列表（尽量为绝对路径，找不到则原始路径）。"""

    @abc.abstractmethod
    def get_scene_unit_scale(self) -> float:
        """返回场景单位缩放（米），用于单位一致性提示。"""

    @abc.abstractmethod
    def get_scene_file_path(self) -> Optional[str]:
        """返回当前场景文件路径，未保存返回 None。"""

    def get_current_user(self) -> str:
        """返回当前操作系统用户名，默认实现读环境变量。"""
        import getpass
        try:
            return getpass.getuser()
        except Exception:
            return "unknown"

    # ---- 导出 ----
    @abc.abstractmethod
    def select_objects(self, objs: List[SceneObject]) -> None:
        """在宿主中选中指定对象（导出 selectedOnly 前置）。"""

    @abc.abstractmethod
    def capabilities(self) -> Set[str]:
        """返回当前宿主实际可用的导出格式集合（探测插件后的结果），供 UI 灰显。"""

    @abc.abstractmethod
    def export(self, fmt: str, filepath: str, options: Dict[str, Any]) -> bool:
        """按格式 fmt 导出到 filepath。

        - 成功返回 True；
        - 不支持/插件缺失时抛 UnsupportedFormatError；
        - 其他失败抛普通异常，由上层捕获记入日志。
        """
