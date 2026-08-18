# -*- coding: utf-8 -*-
"""Blender 端 UI：N 面板 + Operator（导出与检查）。

面板位于 3D 视图右侧栏（N 键）「DCC Export」分类。
所有业务逻辑都委托 core.pipeline，UI 只负责收集参数与展示结果。
"""

from __future__ import annotations

import bpy  # type: ignore

from ..core import load_config, pipeline
from ..adapters import create_adapter
from ..adapters.base import FORMAT_FBX, FORMAT_OBJ, FORMAT_GLTF, FORMAT_USD


def _merged_hooks():
    """Return repository bridge hooks when the full merged checkout is present."""
    try:
        from blender_addon.art_pipeline_toolkit.integration.legacy import (
            preflight_issues,
            write_shared_artifacts,
        )
    except (ImportError, ModuleNotFoundError):
        return {}
    return {
        "preflight_hook": preflight_issues,
        "report_hook": write_shared_artifacts,
    }


# ---- 面板参数（挂在 Scene 上）----
class DCCExportSettings(bpy.types.PropertyGroup):
    output_root: bpy.props.StringProperty(
        name="输出根目录", subtype="DIR_PATH", default="")
    asset_name: bpy.props.StringProperty(name="资源名", default="Character")
    fmt_fbx: bpy.props.BoolProperty(name="FBX", default=True)
    fmt_obj: bpy.props.BoolProperty(name="OBJ", default=False)
    fmt_gltf: bpy.props.BoolProperty(name="glTF/GLB", default=False)
    fmt_usd: bpy.props.BoolProperty(name="USD", default=False)
    user_config: bpy.props.StringProperty(
        name="工程配置", subtype="FILE_PATH", default="")
    last_summary: bpy.props.StringProperty(name="结果", default="")


def _build_config(settings) -> dict:
    """根据面板参数构造运行配置（默认配置 + 用户配置 + 覆盖输出根目录）。"""
    config = load_config(bpy.path.abspath(settings.user_config) if settings.user_config else None)
    if settings.output_root:
        config.setdefault("output", {})["root"] = bpy.path.abspath(settings.output_root)
    return config


def _selected_formats(settings):
    fmts = []
    if settings.fmt_fbx:
        fmts.append(FORMAT_FBX)
    if settings.fmt_obj:
        fmts.append(FORMAT_OBJ)
    if settings.fmt_gltf:
        fmts.append(FORMAT_GLTF)
    if settings.fmt_usd:
        fmts.append(FORMAT_USD)
    return fmts


def _summary(report) -> str:
    """把报告压成简短多行文本用于面板展示。"""
    lines = ["错误 {} / 警告 {}".format(len(report.errors), len(report.warnings))]
    for c in report.errors[:6]:
        lines.append("✖ {}".format(c.message))
    for c in report.warnings[:6]:
        lines.append("△ {}".format(c.message))
    for item in report.export_items:
        lines.append("{} {}".format("✔" if item.success else "✖", item.filepath))
    if report.metadata_path:
        lines.append("metadata: {}".format(report.metadata_path))
    if report.validation_report_path:
        lines.append("report: {}".format(report.validation_report_path))
    if report.validation_report_csv_path:
        lines.append("csv: {}".format(report.validation_report_csv_path))
    return "\n".join(lines)


# ---- Operator：仅检查 ----
class DCC_OT_check(bpy.types.Operator):
    bl_idname = "dcc.export_check"
    bl_label = "检查"
    bl_description = "运行导出前检查（骨骼/命名/贴图），不导出"

    def execute(self, context):
        settings = context.scene.dcc_export
        adapter = create_adapter()
        config = _build_config(settings)
        report = pipeline.run_checks_only(
            adapter, config, settings.asset_name, **_merged_hooks())
        settings.last_summary = _summary(report)
        if report.errors:
            self.report({"ERROR"}, "检查未通过：{} 个错误".format(len(report.errors)))
        elif report.warnings:
            self.report({"WARNING"}, "检查通过，但有 {} 个警告".format(len(report.warnings)))
        else:
            self.report({"INFO"}, "检查全部通过")
        return {"FINISHED"}


# ---- Operator：一键导出 ----
class DCC_OT_export(bpy.types.Operator):
    bl_idname = "dcc.export_run"
    bl_label = "一键导出"
    bl_description = "检查通过后导出选中角色资源并生成日志"

    def execute(self, context):
        settings = context.scene.dcc_export
        fmts = _selected_formats(settings)
        if not fmts:
            self.report({"ERROR"}, "请至少勾选一种导出格式")
            return {"CANCELLED"}

        adapter = create_adapter()
        config = _build_config(settings)
        report = pipeline.run_export(
            adapter, config, settings.asset_name, fmts, **_merged_hooks())
        settings.last_summary = _summary(report)

        if report.blocked:
            self.report({"ERROR"}, "存在错误，已阻断导出（详见结果面板/日志）")
            return {"CANCELLED"}
        if report.success:
            self.report({"INFO"}, "导出完成")
        else:
            self.report({"WARNING"}, "导出部分失败，详见日志")
        return {"FINISHED"}


# ---- 面板 ----
class DCC_PT_panel(bpy.types.Panel):
    bl_label = "DCC 导出工具"
    bl_idname = "DCC_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "DCC Export"

    def draw(self, context):
        layout = self.layout
        s = context.scene.dcc_export

        layout.prop(s, "asset_name")
        layout.prop(s, "output_root")
        layout.prop(s, "user_config")

        box = layout.box()
        box.label(text="导出格式")
        row = box.row(align=True)
        row.prop(s, "fmt_fbx", toggle=True)
        row.prop(s, "fmt_obj", toggle=True)
        row = box.row(align=True)
        row.prop(s, "fmt_gltf", toggle=True)
        row.prop(s, "fmt_usd", toggle=True)

        row = layout.row(align=True)
        row.operator("dcc.export_check", icon="CHECKMARK")
        row.operator("dcc.export_run", icon="EXPORT")

        if s.last_summary:
            rbox = layout.box()
            rbox.label(text="结果:")
            for line in s.last_summary.split("\n"):
                rbox.label(text=line)


_classes = (
    DCCExportSettings,
    DCC_OT_check,
    DCC_OT_export,
    DCC_PT_panel,
)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)
    # 把参数组挂到 Scene
    bpy.types.Scene.dcc_export = bpy.props.PointerProperty(type=DCCExportSettings)


def unregister():
    del bpy.types.Scene.dcc_export
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
