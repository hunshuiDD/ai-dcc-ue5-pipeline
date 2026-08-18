# -*- coding: utf-8 -*-
"""导出日志生成：同时写人类可读 .log 与机器可读 .json。"""

from __future__ import annotations

import json
import os
from typing import Tuple

from .models import ExportReport, LEVEL_ERROR


def write_logs(report: ExportReport, log_dir: str, base_name: str) -> Tuple[str, str]:
    """把报告写入 log_dir，返回 (log_path, json_path)。

    base_name 通常形如 'export_20260611_153000'，由 pipeline 用时间戳生成。
    """
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, base_name + ".log")
    json_path = os.path.join(log_dir, base_name + ".json")

    # 机器可读 JSON
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report.to_dict(), f, ensure_ascii=False, indent=2)

    # 人类可读文本
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(_render_text(report))

    return log_path, json_path


def _render_text(report: ExportReport) -> str:
    """把报告渲染为中文可读文本。"""
    lines = []
    lines.append("=" * 60)
    lines.append("DCC 导出日志")
    lines.append("=" * 60)
    lines.append("时间      : {}".format(report.timestamp))
    lines.append("宿主      : {} {}".format(report.host, report.host_version))
    lines.append("操作者    : {}".format(report.user))
    lines.append("场景文件  : {}".format(report.scene_file or "（未保存）"))
    lines.append("资源名    : {}".format(report.asset_name))
    lines.append("整体结果  : {}".format(
        "成功" if report.success else ("被阻断" if report.blocked else "失败")))
    lines.append("")

    lines.append("导出对象 ({}):".format(len(report.exported_object_names)))
    for n in report.exported_object_names:
        lines.append("  - {}".format(n))
    lines.append("")

    errs = report.errors
    warns = report.warnings
    lines.append("检查结果: {} 错误 / {} 警告".format(len(errs), len(warns)))
    for c in errs:
        lines.append("  [错误] [{}] {}".format(c.code, c.message))
    for c in warns:
        lines.append("  [警告] [{}] {}".format(c.code, c.message))
    lines.append("")

    lines.append("导出文件:")
    if not report.export_items:
        lines.append("  （无）")
    for item in report.export_items:
        status = "OK" if item.success else "失败: {}".format(item.error)
        lines.append("  - [{}] {} -> {}".format(item.fmt.upper(), status, item.filepath))
    if report.metadata_path:
        lines.append("  - [METADATA] {}".format(report.metadata_path))
    if report.validation_report_path:
        lines.append("  - [REPORT] {}".format(report.validation_report_path))
    if report.validation_report_csv_path:
        lines.append("  - [CSV] {}".format(report.validation_report_csv_path))
    lines.append("")
    lines.append("=" * 60)
    return "\n".join(lines)
