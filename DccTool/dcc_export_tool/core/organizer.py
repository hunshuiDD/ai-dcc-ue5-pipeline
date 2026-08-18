# -*- coding: utf-8 -*-
"""输出目录整理：按配置模板计算并创建导出路径。"""

from __future__ import annotations

import os
from typing import Any, Dict, Iterable


def _safe(name: str) -> str:
    """清理用于路径的字符串，替换常见非法路径字符。"""
    bad = '<>:"/\\|?*'
    return "".join("_" if c in bad else c for c in (name or "")).strip() or "asset"


def object_file_stem(object_names: Iterable[str]) -> str:
    """Return a deterministic file stem from original object names."""

    names = []
    for object_name in object_names:
        candidate = str(object_name or "").strip()
        if not candidate or candidate in {".", ".."}:
            continue
        names.append(_safe(candidate))
    if not names:
        return "export"
    if len(names) == 1:
        return names[0]
    return "{}_and_{}_objects".format(names[0], len(names))


def resolve_output_dir(config: Dict[str, Any], asset_name: str, fmt: str,
                       date: str = "", user: str = "") -> str:
    """按 dir_template 计算某格式的输出目录（绝对路径），并确保目录存在。

    模板支持字段：{asset_name} {format} {date} {user}
    """
    out = config.get("output", {})
    root = out.get("root", "") or os.getcwd()  # root 为空时退回当前工作目录
    template = out.get("dir_template", "{asset_name}/{format}")
    rel = template.format(
        asset_name=_safe(asset_name),
        format=fmt,
        date=date,
        user=_safe(user),
    )
    rel = rel.replace("/", os.sep).replace("\\", os.sep)
    full = os.path.join(root, rel)
    os.makedirs(full, exist_ok=True)
    return full


def resolve_log_dir(config: Dict[str, Any], asset_name: str,
                    date: str = "", user: str = "") -> str:
    """计算日志目录（资源目录下的 _logs 子目录），并确保存在。"""
    out = config.get("output", {})
    root = out.get("root", "") or os.getcwd()
    log_subdir = out.get("log_subdir", "_logs")
    full = os.path.join(root, _safe(asset_name), log_subdir)
    os.makedirs(full, exist_ok=True)
    return full


def resolve_filepath(config: Dict[str, Any], asset_name: str, fmt: str,
                     date: str = "", user: str = "", object_name: str = "") -> str:
    """计算某格式最终输出文件全路径（含扩展名）。"""
    out = config.get("output", {})
    fname_template = out.get("filename_template", "{object_name}")
    base = fname_template.format(
        asset_name=_safe(asset_name),
        object_name=_safe(object_name) if object_name else "export",
        format=fmt,
        date=date,
        user=_safe(user),
    )
    ext = _ext_for_format(config, fmt)
    out_dir = resolve_output_dir(config, asset_name, fmt, date, user)
    return os.path.join(out_dir, base + ext)


def _ext_for_format(config: Dict[str, Any], fmt: str) -> str:
    """返回格式对应文件扩展名；glTF 依据 binary 预设决定 .glb/.gltf。"""
    if fmt == "fbx":
        return ".fbx"
    if fmt == "obj":
        return ".obj"
    if fmt == "usd":
        return ".usd"
    if fmt == "gltf":
        binary = config.get("export_presets", {}).get("gltf", {}).get("binary", True)
        return ".glb" if binary else ".gltf"
    return "." + fmt
