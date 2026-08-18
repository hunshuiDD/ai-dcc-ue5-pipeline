# -*- coding: utf-8 -*-
"""流程编排：收集 → 检查 → （阻断判定）→ 导出 → 整理 → 日志。

UI 层（Blender 面板 / Max 对话框）只调用本模块，保证两宿主行为一致。
"""

from __future__ import annotations

import datetime
from typing import Any, Callable, Dict, List, Optional

from . import checks, organizer, logger
from .models import ExportReport, ExportItem
from ..adapters.base import DCCAdapter, SceneObject, UnsupportedFormatError


PreflightHook = Callable[[DCCAdapter, List[SceneObject], str, Dict[str, Any]], List[Any]]
ReportHook = Callable[[DCCAdapter, List[SceneObject], ExportReport, Dict[str, Any]], Any]


def collect_objects(adapter: DCCAdapter,
                    objs: Optional[List[SceneObject]] = None) -> List[SceneObject]:
    """确定要导出的对象：显式传入优先，否则取当前选中。"""
    if objs is not None:
        return objs
    return adapter.get_selected_objects()


def run_checks_only(adapter: DCCAdapter, config: Dict[str, Any], asset_name: str,
                    objs: Optional[List[SceneObject]] = None,
                    preflight_hook: Optional[PreflightHook] = None,
                    report_hook: Optional[ReportHook] = None) -> ExportReport:
    """仅运行检查（供 UI「检查」按钮调用），不导出。"""
    items = collect_objects(adapter, objs)
    report = _new_report(adapter, config, asset_name, items)
    report.check_results = checks.run_all_checks(adapter, items, config, asset_name)
    if preflight_hook is not None:
        report.check_results.extend(preflight_hook(adapter, items, asset_name, config))
    report.blocked = len(report.errors) > 0
    report.success = False  # 仅检查不代表导出成功
    if report_hook is not None:
        report_hook(adapter, items, report, config)
    return report


def run_export(adapter: DCCAdapter, config: Dict[str, Any], asset_name: str,
               formats: List[str], objs: Optional[List[SceneObject]] = None,
               write_log: bool = True,
               preflight_hook: Optional[PreflightHook] = None,
               report_hook: Optional[ReportHook] = None) -> ExportReport:
    """完整导出流程，返回 ExportReport。

    若检查存在 error，则阻断导出（blocked=True），仍写日志便于追溯。
    """
    items = collect_objects(adapter, objs)
    report = _new_report(adapter, config, asset_name, items)

    # 1) 检查
    report.check_results = checks.run_all_checks(adapter, items, config, asset_name)
    if preflight_hook is not None:
        report.check_results.extend(preflight_hook(adapter, items, asset_name, config))
    if report.errors:
        report.blocked = True
        report.success = False
        if report_hook is not None:
            report_hook(adapter, items, report, config)
        if write_log:
            _write_report_log(config, report)
        return report

    # 2) 选中对象（导出 selected_only 前置）
    if not items:
        # 没有可导出对象，视为失败但不阻断
        report.success = False
        if report_hook is not None:
            report_hook(adapter, items, report, config)
        if write_log:
            _write_report_log(config, report)
        return report
    adapter.select_objects(items)

    # 3) 逐格式导出
    caps = adapter.capabilities()
    all_ok = True
    file_stem = organizer.object_file_stem([o.name for o in items])
    for fmt in formats:
        filepath = organizer.resolve_filepath(
            config,
            asset_name,
            fmt,
            date=report._date_str,
            user=report.user,
            object_name=file_stem,
        )
        options = config.get("export_presets", {}).get(fmt, {})
        try:
            if fmt not in caps:
                raise UnsupportedFormatError(
                    "当前宿主不支持或缺少 {} 导出插件。".format(fmt.upper()))
            ok = adapter.export(fmt, filepath, options)
            report.export_items.append(ExportItem(fmt=fmt, filepath=filepath, success=bool(ok)))
            all_ok = all_ok and bool(ok)
        except UnsupportedFormatError as e:
            report.export_items.append(
                ExportItem(fmt=fmt, filepath=filepath, success=False, error=str(e)))
            all_ok = False
        except Exception as e:  # 单格式失败不影响其他格式
            report.export_items.append(
                ExportItem(fmt=fmt, filepath=filepath, success=False, error=repr(e)))
            all_ok = False

    report.success = all_ok and bool(report.export_items)

    # 4) 生成跨模块共享产物，再写旧版日志
    if report_hook is not None:
        report_hook(adapter, items, report, config)
    if write_log:
        _write_report_log(config, report)
    return report


# ---------- 内部辅助 ----------
def _new_report(adapter: DCCAdapter, config: Dict[str, Any], asset_name: str,
                items: List[SceneObject]) -> ExportReport:
    """构造报告头部信息。"""
    now = datetime.datetime.now()
    report = ExportReport(
        host=adapter.get_host_name(),
        host_version=adapter.get_host_version(),
        user=adapter.get_current_user(),
        scene_file=adapter.get_scene_file_path(),
        asset_name=asset_name,
        timestamp=now.strftime("%Y-%m-%d %H:%M:%S"),
        exported_object_names=[o.name for o in items],
    )
    # 缓存日期串供目录/文件名模板与日志文件名使用（不进入序列化）
    report._date_str = now.strftime("%Y%m%d")
    report._stamp = now.strftime("%Y%m%d_%H%M%S")
    return report


def _write_report_log(config: Dict[str, Any], report: ExportReport) -> None:
    """把报告写入资源日志目录。"""
    log_dir = organizer.resolve_log_dir(
        config, report.asset_name, date=report._date_str, user=report.user)
    base_name = "export_{}".format(getattr(report, "_stamp", "log"))
    logger.write_logs(report, log_dir, base_name)
