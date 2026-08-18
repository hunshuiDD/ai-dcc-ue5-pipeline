# -*- coding: utf-8 -*-
"""适配器子包：宿主探测与各宿主实现（3ds Max / Blender / Maya）。"""

from .base import (
    DCCAdapter,
    SceneObject,
    UnsupportedFormatError,
    FORMAT_FBX,
    FORMAT_OBJ,
    FORMAT_GLTF,
    FORMAT_USD,
    ALL_FORMATS,
)
from .factory import create_adapter, detect_host

__all__ = [
    "DCCAdapter",
    "SceneObject",
    "UnsupportedFormatError",
    "FORMAT_FBX",
    "FORMAT_OBJ",
    "FORMAT_GLTF",
    "FORMAT_USD",
    "ALL_FORMATS",
    "create_adapter",
    "detect_host",
]
