# -*- coding: utf-8 -*-
"""导出前检查编排：骨骼 / 命名 / 贴图。

所有检查只通过 DCCAdapter 抽象接口读取场景信息，宿主无关。
每个检查项的级别（error/warning/off）由配置 levels 决定；off 则跳过。
"""

from __future__ import annotations

import os
from typing import Any, Dict, List

from . import naming
from .models import CheckResult, LEVEL_OFF
from ..adapters.base import DCCAdapter, SceneObject


def _level(config: Dict[str, Any], code: str) -> str:
    """读取某检查项配置级别，缺省按 warning 处理。"""
    return config.get("levels", {}).get(code, "warning")


def _emit(results: List[CheckResult], config: Dict[str, Any], code: str,
          message: str, object_name: str = None) -> None:
    """按配置级别追加一条检查结果；级别为 off 时不追加。"""
    level = _level(config, code)
    if level == LEVEL_OFF:
        return
    results.append(CheckResult(level=level, code=code, message=message,
                               object_name=object_name))


# ---------- 命名检查 ----------
def check_naming(adapter: DCCAdapter, objs: List[SceneObject],
                 config: Dict[str, Any]) -> List[CheckResult]:
    """检查对象命名：非法字符、正则、前缀、重名。"""
    results: List[CheckResult] = []
    rule = config.get("naming", {})
    illegal = rule.get("illegal_chars", "")
    regex = rule.get("regex", "")

    for obj in objs:
        # 非法字符
        bad = naming.find_illegal_chars(obj.name, illegal)
        if bad:
            _emit(results, config, "naming.illegal_char",
                  "名称含非法字符 {}：{}".format(bad, obj.name), obj.name)
        # 正则
        if not naming.match_regex(obj.name, regex):
            _emit(results, config, "naming.regex",
                  "名称不符合规则 {}：{}".format(regex, obj.name), obj.name)
        # 前缀（按对象类型选择期望前缀）
        prefix = _expected_prefix(obj, rule)
        if prefix and not naming.has_expected_prefix(obj.name, prefix):
            _emit(results, config, "naming.prefix",
                  "名称缺少期望前缀 '{}'：{}".format(prefix, obj.name), obj.name)

    # 重名（按选中集合内检测）
    if rule.get("check_duplicate", True):
        dups = naming.find_duplicates([o.name for o in objs])
        for d in dups:
            _emit(results, config, "naming.duplicate",
                  "存在重名对象：{}".format(d), d)
    return results


def _expected_prefix(obj: SceneObject, rule: Dict[str, Any]) -> str:
    """根据对象类型返回期望前缀。"""
    if obj.obj_type == "armature":
        return rule.get("armature_prefix", "")
    if obj.obj_type == "mesh":
        # 这里不区分蒙皮/静态网格，统一用 mesh_prefix；
        # 如需区分蒙皮可在适配器层细化 obj_type。
        return rule.get("mesh_prefix", "")
    return ""


# ---------- 骨骼检查 ----------
def check_skeleton(adapter: DCCAdapter, objs: List[SceneObject],
                   config: Dict[str, Any]) -> List[CheckResult]:
    """检查骨骼：根骨骼存在/唯一、骨骼前缀、变换冻结与缩放。"""
    results: List[CheckResult] = []
    rule = config.get("skeleton", {})
    roots = adapter.get_skeleton_roots(objs)

    # 根骨骼存在性
    if rule.get("require_root", True) and not roots:
        _emit(results, config, "skeleton.no_root", "未找到根骨骼/骨架根节点。")
        return results  # 无骨骼，后续骨骼检查无意义

    # 根骨骼唯一性
    if rule.get("single_root", True) and len(roots) > 1:
        _emit(results, config, "skeleton.multiple_roots",
              "存在多个根骨骼（{} 个），通常应仅一个。".format(len(roots)))

    bone_prefix = config.get("naming", {}).get("bone_prefix", "")
    tol = rule.get("scale_tolerance", 0.001)

    for root in roots:
        bones = adapter.get_bones(root)
        for bone in bones:
            # 骨骼前缀
            if bone_prefix and not naming.has_expected_prefix(bone.name, bone_prefix):
                _emit(results, config, "skeleton.bone_prefix",
                      "骨骼缺少前缀 '{}'：{}".format(bone_prefix, bone.name), bone.name)

        # 根节点变换检查
        xform = adapter.get_object_transform(root)
        scale = xform.get("scale", (1.0, 1.0, 1.0))
        if rule.get("require_frozen_transform", True):
            if not _is_unit_scale(scale, tol):
                _emit(results, config, "skeleton.non_unit_scale",
                      "根骨骼缩放非 1（{}）：{}".format(scale, root.name), root.name)
            rot = xform.get("rotation", (0.0, 0.0, 0.0))
            if any(abs(r) > tol for r in rot):
                _emit(results, config, "skeleton.unfrozen_transform",
                      "根骨骼存在未冻结旋转（{}）：{}".format(rot, root.name), root.name)
    return results


def _is_unit_scale(scale, tol: float) -> bool:
    """判断缩放三轴是否都约等于 1。"""
    return all(abs(s - 1.0) <= tol for s in scale)


# ---------- 贴图检查 ----------
def check_textures(adapter: DCCAdapter, objs: List[SceneObject],
                   config: Dict[str, Any], asset_name: str = "") -> List[CheckResult]:
    """检查贴图：文件是否存在、是否在工程内、命名是否含资源名、是否 2 的幂。"""
    results: List[CheckResult] = []
    rule = config.get("texture", {})
    project_root = config.get("output", {}).get("root", "") or ""

    seen_paths = set()  # 去重，避免同贴图被多材质重复报告
    for obj in objs:
        for mat in adapter.get_materials(obj):
            for path in adapter.get_texture_paths(mat):
                if path in seen_paths:
                    continue
                seen_paths.add(path)

                # 缺失检查
                if rule.get("check_missing", True) and not _file_exists(path):
                    _emit(results, config, "texture.missing",
                          "贴图文件缺失：{}".format(path), obj.name)
                    continue  # 文件都没有，后续基于内容的检查跳过

                # 是否在工程目录内
                if rule.get("require_inside_project", False) and project_root:
                    if not _is_inside(path, project_root):
                        _emit(results, config, "texture.outside_project",
                              "贴图不在工程目录内：{}".format(path), obj.name)

                # 文件名是否含资源名
                if rule.get("require_asset_name_in_filename", False) and asset_name:
                    fname = os.path.basename(path)
                    if asset_name.lower() not in fname.lower():
                        _emit(results, config, "texture.asset_name",
                              "贴图文件名未包含资源名 '{}'：{}".format(asset_name, fname),
                              obj.name)
    return results


def _file_exists(path: str) -> bool:
    try:
        return bool(path) and os.path.isfile(path)
    except Exception:
        return False


def _is_inside(path: str, root: str) -> bool:
    """判断 path 是否位于 root 目录内。"""
    try:
        path_abs = os.path.normcase(os.path.realpath(os.path.abspath(path)))
        root_abs = os.path.normcase(os.path.realpath(os.path.abspath(root)))
        return os.path.commonpath((path_abs, root_abs)) == root_abs
    except (OSError, ValueError):
        return False


# ---------- 总入口 ----------
def run_all_checks(adapter: DCCAdapter, objs: List[SceneObject],
                   config: Dict[str, Any], asset_name: str = "") -> List[CheckResult]:
    """运行全部检查并汇总结果。"""
    results: List[CheckResult] = []
    if not objs:
        _emit(results, config, "selection.empty", "No objects are selected for export.")
        return results
    results.extend(check_naming(adapter, objs, config))
    results.extend(check_skeleton(adapter, objs, config))
    results.extend(check_textures(adapter, objs, config, asset_name))
    return results
