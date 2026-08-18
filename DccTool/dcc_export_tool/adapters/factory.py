# -*- coding: utf-8 -*-
"""宿主探测工厂：根据当前运行环境返回对应的适配器实例。

通过尝试导入 bpy / pymxs 判定宿主，避免在非目标宿主中导入失败。
"""

from __future__ import annotations

from typing import Optional

from .base import DCCAdapter


def detect_host() -> Optional[str]:
    """探测当前宿主，返回 'blender' / 'max' / 'maya' / None。"""
    # Blender：存在 bpy 模块
    try:
        import bpy  # noqa: F401
        return "blender"
    except Exception:
        pass
    # 3ds Max：存在 pymxs 模块
    try:
        import pymxs  # noqa: F401
        return "max"
    except Exception:
        pass
    # Maya：存在 maya.cmds 模块
    try:
        import maya.cmds  # noqa: F401
        return "maya"
    except Exception:
        pass
    return None


def create_adapter() -> DCCAdapter:
    """创建并返回当前宿主对应的适配器；非目标宿主抛 RuntimeError。"""
    host = detect_host()
    if host == "blender":
        from .blender_adapter import BlenderAdapter
        return BlenderAdapter()
    if host == "max":
        from .max_adapter import MaxAdapter
        return MaxAdapter()
    if host == "maya":
        from .maya_adapter import MayaAdapter
        return MayaAdapter()
    raise RuntimeError(
        "未检测到受支持的宿主（需要在 3ds Max、Blender 或 Maya 的 Python 环境中运行）。"
    )
